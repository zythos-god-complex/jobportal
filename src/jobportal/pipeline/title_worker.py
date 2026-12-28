"""Background worker that has the AI sort job titles (the title_pending queue).

New jobs whose title matches none of the owner's phrases are queued by the fetch cycle (company_check). This
worker takes the distinct title cores, sends them in batches, stores each answer for good (title_verdicts) and
asks for the waiting jobs of every title that turned out to be a role to be screened again. It shares the
description reader's AI chain (same fallback and pacing) and has its own daily token cap so titles can never
starve the description reading. Runs as its own asyncio task: a slow or failing AI never delays a fetch cycle.
"""
from __future__ import annotations

import asyncio
import logging

from jobportal.classify.ai import AIChain
from jobportal.classify.title_ai import build_title_messages, parse_title_answer, title_response_format
from jobportal.pipeline import titles
from jobportal.pipeline.company_check import TITLE_RESCREEN_KEY, add_rescreen
from jobportal.store import Repository, utcnow

log = logging.getLogger(__name__)

BATCH = 50                  # distinct titles per request (roughly 1,300 tokens in, 500 out)
MAX_OUTPUT_TOKENS = 3000    # room for the answer plus the hidden reasoning of reasoning models
IDLE_POLL_S = 20.0
BETWEEN_BATCHES_S = 4.0
DEFAULT_RETRY_S = 120.0
MAX_BACKOFF_S = 3600.0
PLAIN_JSON = {"type": "json_object"}   # fallback when a provider refuses the strict schema
OVER_BUDGET_S = 900.0
TIDY_MAX = 200_000          # most waiting titles looked at when the queue is tidied at start-up
USAGE_KEY = "title_ai_usage"        # settings: {"day": "YYYY-MM-DD", "tokens": n}
DEFAULT_DAILY_TOKENS = 150_000


class TitleWorker:
    def __init__(self, repo: Repository, chain: AIChain, *, daily_tokens: int = DEFAULT_DAILY_TOKENS,
                 batch: int = BATCH) -> None:
        self.repo, self.chain, self.daily_tokens, self.batch = repo, chain, max(int(daily_tokens), 0), batch
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._fails = 0             # unusable answers in a row: each one doubles the wait, so a broken setup
                                    # cannot eat the day's request allowance
        self._plain_json = False    # after a rejected strict request: ask for plain JSON and validate it here
        self._tidied = False        # the queue was cleared of titles that need no AI (once per start)

    def start(self) -> asyncio.Task[None]:
        self._task = asyncio.create_task(self.run(), name="title-worker")
        return self._task

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def run(self) -> None:
        while not self._stop.is_set():
            try:
                pause = await self.once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("title worker iteration failed")
                pause = 60.0
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=max(pause, 0.5))
            except asyncio.TimeoutError:
                pass

    # -- budget

    def _used_today(self) -> int:
        usage = self.repo.get_setting(USAGE_KEY, {}) or {}
        return int(usage.get("tokens", 0)) if usage.get("day") == utcnow().strftime("%Y-%m-%d") else 0

    def _add_usage(self, tokens: int) -> None:
        if tokens > 0:
            now = utcnow()
            self.repo.set_setting(USAGE_KEY, {"day": now.strftime("%Y-%m-%d"), "tokens": self._used_today() + tokens}, now)

    # -- one batch

    async def once(self) -> float:
        """Send one batch. Returns the seconds to wait before the next look at the queue."""
        if not self._tidied:
            self._tidied = True
            await asyncio.to_thread(self._tidy)
        waiting = self.repo.pending_title_cores(self.batch)
        if not waiting:
            return IDLE_POLL_S
        # A core can get its verdict while it waits (the owner set it, or an earlier batch covered it).
        known = [(core, sample) for core, sample in waiting if titles.title_verdict(core) is not None]
        if known:
            self._release([core for core, _ in known])
            waiting = [pair for pair in waiting if pair not in known]
            if not waiting:
                return 0.5
        if self.daily_tokens and self._used_today() >= self.daily_tokens:
            return OVER_BUDGET_S

        settings = self.repo.get_filter_settings()
        samples = [sample for _, sample in waiting]
        status, answers, model, retry, tokens = await self.chain.complete(
            build_title_messages(samples, settings),
            PLAIN_JSON if self._plain_json else title_response_format(settings),
            max_tokens=MAX_OUTPUT_TOKENS, reasoning_effort=None if self._plain_json else "low",
            accept=lambda content: parse_title_answer(content, len(samples), settings))
        self._add_usage(tokens)
        if status != "ok" or not answers:
            # The titles stay queued (their jobs stay unmatched meanwhile).
            if retry is not None:        # chain cooling down or paced: come back when it is ready
                return min(max(retry, 5.0), MAX_BACKOFF_S)
            # Answers were refused or unusable (or every entry is down): next time ask for plain JSON, and wait
            # longer after each failure in a row.
            self._fails += 1
            self._plain_json = True
            wait = min(DEFAULT_RETRY_S * 2 ** (self._fails - 1), MAX_BACKOFF_S)
            log.warning("titles: no usable answer (failure %d in a row); trying again in %d s", self._fails, int(wait))
            return wait
        self._fails = 0

        now = utcnow()
        rows, verdicts, missing = [], {}, []
        for index, (core, sample) in enumerate(waiting, 1):
            if index in answers:
                role, unsure = answers[index]
                rows.append((core, role, unsure, model, sample))
                verdicts[core] = (role, unsure)
            else:
                missing.append(core)
        # A title the AI keeps skipping is settled as "none" after three tries so it cannot block the queue.
        for core in self.repo.bump_title_attempts(missing):
            sample = next(s for c, s in waiting if c == core)
            rows.append((core, "", True, model, sample))
            verdicts[core] = ("", True)
        self.repo.put_title_verdicts(rows, now)
        # The owner may have set one of these meanwhile: the store kept his choice, so re-read what was stored.
        stored = self.repo.title_verdicts()
        titles.update_title_verdicts({core: stored.get(core, verdict) for core, verdict in verdicts.items()})
        matched = self._release(list(verdicts))
        roles = sum(1 for role, _ in verdicts.values() if role)
        log.info("titles: %d sorted by %s (%d are one of your roles, %d jobs to screen again), %d still waiting",
                 len(verdicts), model, roles, matched, self.repo.count_title_pending())
        return BETWEEN_BATCHES_S if len(waiting) >= self.batch or missing else 1.0

    def _tidy(self) -> None:
        """Take titles that are clearly none of the roles off the queue. New ones are no longer queued at all
        (titles.ai_candidate); this clears what earlier versions left behind, in one go."""
        settings = self.repo.get_filter_settings()
        waiting = self.repo.pending_title_cores(TIDY_MAX)
        drop = [core for core, _ in waiting
                if titles.title_verdict(core) is None and titles.clearly_no_role(core, settings)]
        if drop:
            self.repo.take_title_pending(drop)
            log.info("titles: %d waiting titles need no AI and were taken off the queue, %d left",
                     len(drop), len(waiting) - len(drop))

    def _release(self, cores: list[str]) -> int:
        """Takes the waiting jobs of sorted cores off the queue; those whose title is now a role are screened
        again at their company's next check. Returns how many jobs that is."""
        additions: dict[int, list[str]] = {}
        for core, company_id, job_id in self.repo.take_title_pending(cores):
            verdict = titles.title_verdict(core)
            if verdict and verdict[0]:
                additions.setdefault(company_id, []).append(job_id)
        return add_rescreen(self.repo, additions, utcnow(), key=TITLE_RESCREEN_KEY) if additions else 0
