"""Background worker that drains the AI queue (PLAN.md section 11).

The queue itself is the database: shown open jobs whose ai_state is "pending", newest first. The cycle calls
AIQueue.notify() when it adds one. The worker runs as its own asyncio task, so a slow or failing AI provider
never delays a fetch cycle.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from jobportal.classify.ai import AIChain, AIOutcome, EntryState
from jobportal.classify.facts import FACT_FIELDS, Facts
from jobportal.config import AppConfig
from jobportal.pipeline.company_check import effective_baseline
from jobportal.pipeline.decision import decide
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.store import ChainEntryState, JobRow, Repository, utcnow

log = logging.getLogger(__name__)

IDLE_POLL_S = 60.0          # how often an idle worker looks at the queue even without a wake-up
OUTAGE_PAUSE_S = 600.0      # every chain entry down with no scheduled recovery
DEFAULT_RETRY_S = 120.0     # unavailable without a stated retry time but some entry still healthy
MIN_RETRY_S = 5.0
MAX_RETRY_S = 3600.0
STRIKES_BEFORE_FAILED = 3   # rounds of unusable answers (2 per round) for one job before it is given up on
STRIKE_DEFER_S = 300.0      # a job with unusable answers waits this long before its next round
ROBOTS_RETRY_S = 600.0      # robots.txt is erroring: look at the job again after this
BATCH = 20

STATE_DONE = "done"
STATE_FAILED = "failed"
STATE_OPTOUT = "skipped_optout"
STATE_NOT_NEEDED = "not_needed"


class AIQueue:
    """Wake-up handle shared by the cycle (producer) and the worker (consumer).

    `enabled` is False when no chain entry has its API key: the cycle then never marks jobs "pending",
    so nothing waits for an AI that cannot answer."""

    def __init__(self, enabled: bool = False) -> None:
        self.enabled = enabled
        self._wake = asyncio.Event()

    def notify(self) -> None:
        self._wake.set()

    def clear(self) -> None:
        self._wake.clear()

    async def wait(self, timeout: float) -> None:
        try:
            await asyncio.wait_for(self._wake.wait(), timeout)
        except asyncio.TimeoutError:
            pass


# --------------------------------------------------------------------------- persistence bridge for the chain

class RepoChainStore:
    """Adapts the chain's StateStore protocol (EntryState, unix times) to Repository's ai_chain_state rows."""

    def __init__(self, repo: Repository) -> None:
        self.repo = repo
        self._usage: dict[str, tuple[str, int, int]] = {}   # entry key -> (day, calls, tokens) already stored

    def get_all(self) -> list[EntryState]:
        out = []
        for key, s in self.repo.get_chain_states().items():
            self._usage[key] = (s.day, s.calls_today, s.tokens_today)
            if not s.healthy:
                state, until = "unhealthy", s.unhealthy_until
            elif s.cooldown_until is not None:
                state, until = "cooling", s.cooldown_until
            else:
                state, until = "healthy", None
            out.append(EntryState(
                key=key, state=state, cooldown_until=until.timestamp() if until else None,
                reason=s.reason or None, calls_today=s.calls_today, tokens_today=s.tokens_today, day=s.day,
                last_error=None, consecutive_5xx=s.fail_streak))
        return out

    def put(self, entry: EntryState) -> None:
        now = utcnow()
        until = datetime.fromtimestamp(entry.cooldown_until, tz=timezone.utc) if entry.cooldown_until else None
        unhealthy = entry.state == "unhealthy"
        self.repo.save_chain_state(ChainEntryState(
            entry_key=entry.key, healthy=not unhealthy, reason=entry.reason or "",
            unhealthy_until=until if unhealthy else None, cooldown_until=until if entry.state == "cooling" else None,
            fail_streak=entry.consecutive_5xx), now)
        self._store_usage(entry, now)

    def _store_usage(self, entry: EntryState, now: datetime) -> None:
        day, calls, tokens = self._usage.get(entry.key, ("", 0, 0))
        if entry.day == day:
            d_calls, d_tokens = entry.calls_today - calls, entry.tokens_today - tokens
        else:
            d_calls, d_tokens = entry.calls_today, entry.tokens_today
        if d_calls > 0 or d_tokens > 0 or entry.day != day:
            self.repo.add_chain_usage(entry.key, entry.day, max(d_calls, 0), max(d_tokens, 0), now)
        self._usage[entry.key] = (entry.day, entry.calls_today, entry.tokens_today)


def chain_has_keys(path: Path, environ: Mapping[str, str]) -> bool:
    """True when the chain file lists at least one entry whose key variable is set."""
    try:
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig")) or {}
    except (OSError, yaml.YAMLError):
        return False
    entries = data.get("chain") or []
    return any(isinstance(e, dict) and environ.get(str(e.get("key_env", ""))) for e in entries)


def build_ai(config: AppConfig, repo: Repository, fetcher: Any) -> tuple[AIQueue, AIWorker | None]:
    """Create the queue handle and, when a key is configured and the chain file is valid, the worker.
    Problems are logged and leave AI disabled (rules-only reading); the app still runs."""
    if not chain_has_keys(config.ai_chain_path, config.env):
        log.warning("AI chain disabled: no API key set for any entry in %s (rules-only reading)", config.ai_chain_path.name)
        return AIQueue(False), None
    try:
        chain = AIChain.from_config(config.ai_chain_path, config.env, RepoChainStore(repo))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        log.error("AI chain disabled, cannot load %s: %s", config.ai_chain_path.name, exc)
        return AIQueue(False), None
    queue = AIQueue(True)
    return queue, AIWorker(repo, fetcher, chain, queue)


# --------------------------------------------------------------------------- worker

@dataclass
class _Pause:
    seconds: float


class AIWorker:
    def __init__(self, repo: Repository, fetcher: Any, chain: AIChain, queue: AIQueue, *,
                 batch: int = BATCH) -> None:
        self.repo, self.fetcher, self.chain, self.queue, self.batch = repo, fetcher, chain, queue, batch
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._strikes: dict[int, int] = {}
        self._deferred: dict[int, float] = {}     # jobs.id -> time.monotonic() before which it is not tried again

    # -- lifecycle

    def start(self) -> asyncio.Task[None]:
        self._task = asyncio.create_task(self.run(), name="ai-worker")
        return self._task

    async def stop(self) -> None:
        self._stop.set()
        self.queue.notify()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self.chain.aclose()

    async def run(self) -> None:
        try:
            await self.chain.startup_check()
        except Exception:
            log.exception("AI chain startup check failed")
        while not self._stop.is_set():
            try:
                pause = await self.drain_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("AI worker iteration failed")
                pause = 60.0
            if pause is None:
                await self.queue.wait(IDLE_POLL_S)
            elif pause > 0:
                await self.queue.wait(pause)      # a newly queued job wakes it; a cooling chain just answers "unavailable" again

    # -- one pass over the queue

    async def drain_once(self) -> float | None:
        """Process up to one batch of jobs that are not deferred. Returns seconds to wait before the next pass,
        0 to go again at once, or None when nothing is waiting (wait for a wake-up).

        A job that stays pending without a chain-wide pause (robots.txt erroring, unusable answers) is deferred
        for a while so it neither spins the loop nor blocks the jobs behind it."""
        self.queue.clear()
        now = time.monotonic()
        self._deferred = {pk: until for pk, until in self._deferred.items() if until > now}
        jobs = [j for j in self.repo.ai_queue(limit=self.batch + len(self._deferred)) if j.id not in self._deferred]
        jobs = jobs[: self.batch]
        if not jobs:
            if self._deferred:
                return max(min(self._deferred.values()) - now, MIN_RETRY_S)
            return None
        for job in jobs:
            if self._stop.is_set():
                return 0.0
            # Read per job so a Settings save during the drain applies to the very next decision.
            pause = await self._process(job, self.repo.get_filter_settings())
            if pause is not None:
                return pause.seconds
            await asyncio.sleep(0)
        return 0.0

    def _defer(self, job: JobRow, seconds: float) -> None:
        self._deferred[job.id] = time.monotonic() + seconds

    async def _ai_gate(self, url: str) -> str:
        """"allowed", "optout" (the host's robots.txt refuses AI input: rules only, for good) or "retry"
        (robots.txt could not be read right now: ask again later, never a permanent opt-out).

        PoliteFetcher.ai_use_allowed() says False for both an opt-out and a robots.txt outage, so the cached
        rules are asked directly (a cache lookup, no extra request). Fetchers without them (test doubles) fall
        back to ai_use_allowed, where False means opt-out."""
        rules_for = getattr(self.fetcher, "_rules_for", None)
        try:
            if rules_for is not None:
                rules = await rules_for(url)
                if rules is None:
                    return "retry"
                return "allowed" if rules.ai_input_allowed else "optout"
            check = getattr(self.fetcher, "ai_use_allowed", None)
            if check is None:
                return "allowed"
            return "allowed" if await check(url) else "optout"
        except Exception:
            log.exception("robots content-signal check failed for %s", url)
            return "retry"

    async def _process(self, job: JobRow, settings: FilterSettings) -> _Pause | None:
        from jobportal.classify.ai_prompt import PROMPT_VERSION, requested_fields
        from jobportal.classify.excerpt import build_excerpt, excerpt_hash

        facts = job.facts or Facts()
        unsure = [f for f in facts.unsure if f in FACT_FIELDS]
        fields = requested_fields(unsure)
        if not fields:
            self._finish(job, facts, STATE_NOT_NEEDED, None, settings)
            return None
        text = (job.description or "").strip()
        # This exact string is what the chain sends and what the evidence quotes are checked against.
        excerpt = build_excerpt(text, fields) if text else ""
        if not excerpt.strip():
            self._finish(job, facts, STATE_FAILED, None, settings)    # nothing to send: the text has no trigger sentence
            return None
        gate = await self._ai_gate(job.url)
        if gate == "optout":
            self._finish(job, facts, STATE_OPTOUT, None, settings)
            return None
        if gate == "retry":
            self._defer(job, ROBOTS_RETRY_S)
            return None

        # The requested field list is part of the key: the same text asked for other fields is another question.
        key = excerpt_hash(excerpt + "\n" + ",".join(fields), PROMPT_VERSION)
        cached = self.repo.get_ai_cache(key, PROMPT_VERSION)
        if cached is not None:
            self._merge_and_finish(job, facts, cached.get("values") or {}, cached.get("model"), settings)
            return None

        try:
            outcome = await self.chain.classify(excerpt, fields)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("AI chain raised for job %s", job.id)
            return _Pause(DEFAULT_RETRY_S)
        return self._handle_outcome(job, facts, outcome, key, PROMPT_VERSION, settings)

    def _handle_outcome(self, job: JobRow, facts: Facts, outcome: AIOutcome, key: str, version: str,
                        settings: FilterSettings) -> _Pause | None:
        if outcome.status == "ok":
            self._strikes.pop(job.id, None)
            self.repo.put_ai_cache(key, version, {"values": outcome.values, "model": outcome.model}, utcnow(),
                                   outcome.model or "")
            self._merge_and_finish(job, facts, outcome.values, outcome.model, settings)
            return None
        if outcome.invalid_answers >= 2:
            # Two entries answered and both answers were unusable: a real failure for this job, not an outage.
            strikes = self._strikes.get(job.id, 0) + 1
            if strikes >= STRIKES_BEFORE_FAILED:
                self._strikes.pop(job.id, None)
                self._finish(job, facts, STATE_FAILED, None, settings)
            else:
                self._strikes[job.id] = strikes
                self._defer(job, STRIKE_DEFER_S)
            return None
        # Unavailable (cooling, pacing, unhealthy, server errors): never a failure of the job. It stays pending.
        if outcome.retry_after_s is not None:
            return _Pause(min(max(outcome.retry_after_s, MIN_RETRY_S), MAX_RETRY_S))   # earliest cool-down end
        if not self._any_entry_healthy():
            log.warning("AI chain: every entry is unavailable with no scheduled recovery; pausing")
            return _Pause(OUTAGE_PAUSE_S)
        return _Pause(DEFAULT_RETRY_S)

    def _any_entry_healthy(self) -> bool:
        try:
            return any(row.get("state") == "healthy" for row in self.chain.status())
        except Exception:
            return True

    # -- merging

    def _merge_and_finish(self, job: JobRow, facts: Facts, values: Mapping[str, Any], model: str | None,
                          settings: FilterSettings) -> None:
        merge_ai_values(facts, values)
        self._finish(job, facts, STATE_DONE, model, settings)

    def _finish(self, job: JobRow, facts: Facts, ai_state: str, model: str | None, settings: FilterSettings) -> None:
        """Store the merged facts, re-run the decision, and leave the queue."""
        facts.ai_state = ai_state
        now = utcnow()
        # Same exemptions as every other place that decides (see company_check.effective_baseline).
        baseline = effective_baseline(job.company_baseline_at, job.posted_at, self.repo.show_posted_since,
                                      self.repo.first_look_window)
        decision = decide(job.to_listing(), facts, settings, baseline)
        with self.repo.transaction():
            self.repo.set_job_facts(job.id, facts, now, ai_state=ai_state, ai_model=model)
            self.repo.set_job_decision(job.id, decision, now)


def merge_ai_values(facts: Facts, values: Mapping[str, Any]) -> list[str]:
    """Let AI answers fill fields the rules were unsure about. A field the rules settled is never touched.
    Returns the fields that were filled."""
    fill = {name: values[name] for name in FACT_FIELDS
            if name in facts.unsure and isinstance(values.get(name), Mapping) and values[name].get("value") is not None}
    if facts.years_preferred and "min_years" in fill:
        facts.max_years, facts.years_preferred = None, False      # the required figure replaces the preferred one
        facts.evidence.pop("max_years", None)
        facts.source.pop("max_years", None)
    low = fill["min_years"]["value"] if "min_years" in fill else facts.min_years
    high = fill["max_years"]["value"] if "max_years" in fill else facts.max_years
    if low is not None and high is not None and low > high:
        # An AI figure contradicts a sure rule figure: keep the rules' reading and stay unsure.
        fill.pop("min_years", None)
        fill.pop("max_years", None)
    for name, item in fill.items():
        setattr(facts, name, item["value"])
        facts.evidence[name] = str(item.get("evidence", ""))
        facts.source[name] = "ai"
    facts.unsure = [f for f in facts.unsure if f not in fill]
    return list(fill)
