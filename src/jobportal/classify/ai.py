"""AI fallback chain for reading job descriptions (OpenAI-compatible providers, Groq implemented first).

Behaviour follows PLAN.md section 11: entries are tried in order; an entry that is rate limited, unhealthy
or nearly out of quota is skipped; a bad answer gets one more try on the next entry; if nothing works the
outcome is "unavailable" with the time the earliest cool-down ends.

This module talks to the AI provider only. It has its own httpx client and is NOT the polite career-site
fetcher. API keys are read from environment variables per call and never stored, logged or shown in repr.
"""
from __future__ import annotations

import json
import logging
import math
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

import httpx
import yaml

from jobportal.classify.ai_prompt import (
    MAX_OUTPUT_TOKENS,
    TEMPERATURE,
    build_messages,
    build_response_format,
    requested_fields,
)
from jobportal.classify.ai_validate import validate_answer

log = logging.getLogger(__name__)

USER_AGENT = "JobPortalLocal/1.0 (personal single-user job reader; AI classification client)"

DEFAULT_TPM = 8000          # Groq free tier, tokens per minute per model
DEFAULT_RPM = 30            # Groq free tier, requests per minute per model
PACE_MARGIN = 0.9           # use at most this share of the local per-minute budget
HEADER_TOKEN_MARGIN = 0.10  # switch away when remaining tokens fall below this share of the limit
HEADER_REQUEST_MARGIN = 0.02  # ... or remaining daily requests fall below this share of the limit
EXPECTED_OUTPUT_TOKENS = 500  # reserved in the local pacer on top of the estimated input
CHARS_PER_TOKEN = 3
SERVER_FAILURES_TO_TRIP = 3
NETWORK_PAUSE_SECONDS = 45.0
UNHEALTHY_5XX_SECONDS = 30 * 60
DEFAULT_COOLDOWN_SECONDS = 60.0
REDACTED = "[REDACTED]"

STATE_HEALTHY = "healthy"
STATE_COOLING = "cooling"
STATE_UNHEALTHY = "unhealthy"

_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL", re.IGNORECASE)
_BEARER = re.compile(r"(\bbearer\s+)[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE)
_GROQ_KEY = re.compile(r"\bgsk_[A-Za-z0-9]{8,}")
_DURATION_PART = re.compile(r"(\d+(?:\.\d+)?)(ms|d|h|m|s)")
_UNIT_SECONDS = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0, "d": 86400.0}


def redact_secrets(text: str, environ: Mapping[str, str]) -> str:
    """Remove secret values from `text`: values of environment variables whose name looks secret,
    bearer tokens, and Groq-style keys. Use it on every log line and stored error string."""
    for name, value in environ.items():
        if value and len(value) >= 8 and _SECRET_NAME.search(name):
            text = text.replace(value, REDACTED)
    text = _BEARER.sub(lambda m: m.group(1) + REDACTED, text)
    return _GROQ_KEY.sub(REDACTED, text)


def parse_duration(text: str | None) -> float | None:
    """Parse Groq reset values such as '7.66s', '2m59.56s', '1h2m3s', '500ms'; plain numbers are seconds."""
    if not text:
        return None
    text = text.strip()
    parts = _DURATION_PART.findall(text)
    if parts:
        return sum(float(n) * _UNIT_SECONDS[u] for n, u in parts)
    try:
        return float(text)
    except ValueError:
        return None


def _to_int(text: str | None) -> int | None:
    try:
        return int(float(text)) if text is not None else None
    except ValueError:
        return None


@dataclass(frozen=True)
class ChainEntry:
    provider: str
    model: str
    key_env: str
    base_url: str
    tpm: int = DEFAULT_TPM
    rpm: int = DEFAULT_RPM

    @property
    def key(self) -> str:
        return f"{self.provider}/{self.model}"


@dataclass
class EntryState:
    """Persisted per-entry state (maps 1:1 to the ai_chain_state table). Times are unix seconds (UTC)."""
    key: str
    state: str = STATE_HEALTHY            # healthy | cooling | unhealthy
    cooldown_until: float | None = None   # cooling: usable again then; unhealthy with a value: re-test then
    reason: str | None = None
    calls_today: int = 0
    tokens_today: int = 0
    day: str = ""                         # UTC date the counters belong to, YYYY-MM-DD
    last_error: str | None = None
    consecutive_5xx: int = 0


class StateStore(Protocol):
    def get_all(self) -> Iterable[EntryState]: ...

    def put(self, entry: EntryState) -> None: ...


class InMemoryStateStore:
    def __init__(self) -> None:
        self._items: dict[str, EntryState] = {}

    def get_all(self) -> list[EntryState]:
        return [replace(s) for s in self._items.values()]

    def put(self, entry: EntryState) -> None:
        self._items[entry.key] = replace(entry)


@dataclass
class AIOutcome:
    status: str                                   # "ok" | "unavailable" (the chain never reports "optout": that is the robots check, done by the caller)
    values: dict[str, Any] = field(default_factory=dict)   # field -> {"value", "evidence"}; only validated, requested fields
    model: str | None = None                      # model that produced the answer
    retry_after_s: float | None = None            # unavailable: seconds until the earliest cool-down ends; None = no scheduled recovery
    tokens_used: int = 0
    invalid_answers: int = 0                      # answers received but rejected (bad JSON, failed validation, HTTP 400); 2 = gave up on this job


@dataclass
class _Attempt:
    kind: str                 # "ok" | "invalid" | "failed"
    content: str | None = None
    tokens: int = 0


class AIChain:
    def __init__(
        self,
        entries: list[ChainEntry],
        environ: Mapping[str, str],
        store: StateStore | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._entries = entries
        self._environ = environ
        self._store: StateStore = store if store is not None else InMemoryStateStore()
        self._clock = clock
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(
            timeout=httpx.Timeout(connect=10.0, read=60.0, write=30.0, pool=10.0),
            headers={"User-Agent": USER_AGENT},
        )
        self._windows: dict[str, list[list[float]]] = {e.key: [] for e in entries}   # [timestamp, tokens] last 60 s
        self._paced_until: dict[str, float] = {}      # in-memory short pauses (local pacing, per-minute token headers)
        saved = {s.key: s for s in self._store.get_all()}
        self._state: dict[str, EntryState] = {}
        now = self._clock()
        for e in entries:
            st = saved.get(e.key) or EntryState(key=e.key)
            if st.state == STATE_UNHEALTHY and st.cooldown_until is None:
                st.state, st.reason = STATE_HEALTHY, None     # 401/404/missing key: re-tested on restart
            self._state[e.key] = st
            self._roll_day(st, now)
            if self._api_key(e) is not None:
                self._save(st)

    def __repr__(self) -> str:
        return f"AIChain(entries={[e.key for e in self._entries]})"

    @classmethod
    def from_config(
        cls,
        path: Path,
        environ: Mapping[str, str],
        db_state: StateStore | None = None,
        *,
        client: httpx.AsyncClient | None = None,
        clock: Callable[[], float] = time.time,
    ) -> "AIChain":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        providers = data.get("providers") or {}
        limits = data.get("limits") or {}
        default_tpm = int(limits.get("tpm", DEFAULT_TPM))
        default_rpm = int(limits.get("rpm", DEFAULT_RPM))
        entries: list[ChainEntry] = []
        for raw in data.get("chain") or []:
            try:
                provider, model, key_env = str(raw["provider"]), str(raw["model"]), str(raw["key_env"])
            except KeyError as exc:
                raise ValueError(f"{path}: chain entry {raw!r} lacks {exc.args[0]}") from None
            base_url = raw.get("base_url") or (providers.get(provider) or {}).get("base_url")
            if not base_url:
                raise ValueError(f"{path}: no base_url for provider {provider!r} (set it under providers:)")
            entry = ChainEntry(
                provider=provider,
                model=model,
                key_env=key_env,
                base_url=str(base_url).rstrip("/"),
                tpm=int(raw.get("tpm", default_tpm)),
                rpm=int(raw.get("rpm", default_rpm)),
            )
            if any(e.key == entry.key for e in entries):
                raise ValueError(f"{path}: duplicate chain entry {entry.key}")
            entries.append(entry)
        if not entries:
            raise ValueError(f"{path}: chain is empty")
        return cls(entries, environ, db_state, client=client, clock=clock)

    async def aclose(self) -> None:
        if self._owns_client:
            await self._client.aclose()

    # ------------------------------------------------------------------ public API

    async def classify(self, excerpt: str, unsure: list[str]) -> AIOutcome:
        fields = requested_fields(unsure)
        if not fields:
            return AIOutcome(status="ok")
        messages = build_messages(excerpt, fields)
        estimate = len(json.dumps(messages, ensure_ascii=False)) // CHARS_PER_TOKEN + EXPECTED_OUTPUT_TOKENS
        base_body: dict[str, Any] = {
            "messages": messages,
            "temperature": TEMPERATURE,
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "response_format": build_response_format(fields),
        }
        tokens_used = 0
        invalid_answers = 0
        for entry in self._entries:
            now = self._clock()
            api_key = self._api_key(entry)
            if api_key is None or not self._usable(entry, now):
                continue
            item = self._reserve(entry, estimate, now)
            if item is None:
                continue
            attempt = await self._call(entry, api_key, {**base_body, "model": entry.model}, item)
            tokens_used += attempt.tokens
            if attempt.kind == "failed":
                continue
            if attempt.kind == "ok" and attempt.content is not None:
                result = validate_answer(attempt.content, excerpt, fields)
                if result.usable:
                    return AIOutcome("ok", result.values, entry.model, None, tokens_used, invalid_answers)
                self._log(logging.WARNING, f"{entry.key}: answer rejected: {'; '.join(result.problems)}")
            invalid_answers += 1
            if invalid_answers >= 2:   # one retry on the next entry, then give up on this job
                return AIOutcome("unavailable", tokens_used=tokens_used, invalid_answers=invalid_answers)
        return AIOutcome("unavailable", retry_after_s=self._earliest_retry(self._clock()), tokens_used=tokens_used,
                         invalid_answers=invalid_answers)

    async def complete(self, messages: list[dict[str, str]], response_format: dict[str, Any], *, max_tokens: int,
                       accept: Callable[[str], Any], reasoning_effort: str | None = None,
                       ) -> tuple[str, Any, str | None, float | None, int]:
        """One free-form JSON request down the chain (used for sorting job titles). accept(content) returns the
        parsed value, or None when the answer is unusable. Same fallback rules as classify(): cooling, unhealthy
        and unpaced entries are skipped, an unusable answer gets one more try on the next entry.
        Returns (status "ok" | "unavailable", value, model, retry_after_s, tokens_used)."""
        estimate = len(json.dumps(messages, ensure_ascii=False)) // CHARS_PER_TOKEN + max_tokens // 2
        base_body: dict[str, Any] = {
            "messages": messages, "temperature": TEMPERATURE, "max_completion_tokens": max_tokens,
            "response_format": response_format,
        }
        tokens_used = 0
        invalid_answers = 0
        for entry in self._entries:
            now = self._clock()
            api_key = self._api_key(entry)
            if api_key is None or not self._usable(entry, now):
                continue
            item = self._reserve(entry, estimate, now)
            if item is None:
                continue
            body = {**base_body, "model": entry.model}
            # Groq documents reasoning_effort "low" for these model families only; others get no such field.
            if reasoning_effort and any(tag in entry.model for tag in ("gpt-oss", "qwen")):
                body["reasoning_effort"] = reasoning_effort
            attempt = await self._call(entry, api_key, body, item)
            tokens_used += attempt.tokens
            if attempt.kind == "failed":
                continue
            if attempt.kind == "ok" and attempt.content is not None:
                value = accept(attempt.content)
                if value is not None:
                    return "ok", value, entry.model, None, tokens_used
                self._log(logging.WARNING, f"{entry.key}: title answer rejected")
            invalid_answers += 1
            if invalid_answers >= 2:
                return "unavailable", None, None, None, tokens_used
        return "unavailable", None, None, self._earliest_retry(self._clock()), tokens_used

    async def startup_check(self) -> None:
        """Ask each provider for its model list and mark chain entries whose model is gone."""
        groups: dict[tuple[str, str], list[ChainEntry]] = {}
        for e in self._entries:
            groups.setdefault((e.base_url, e.key_env), []).append(e)
        for group in groups.values():
            await self._check_models(group)

    def status(self) -> list[dict[str, Any]]:
        now = self._clock()
        rows = []
        for e in self._entries:
            st = self._state[e.key]
            self._roll_day(st, now)
            state, until, reason = st.state, st.cooldown_until, st.reason
            if state == STATE_COOLING and (until is None or until <= now):
                state, until, reason = STATE_HEALTHY, None, None
            paced = self._paced_until.get(e.key)
            if state == STATE_HEALTHY and paced is not None and paced > now:
                state, until, reason = STATE_COOLING, paced, "pacing to stay under the provider's per-minute limits"
            rows.append({
                "entry_key": e.key,      # what the Health page sends back to retest()
                "entry": e.key,
                "provider": e.provider,
                "model": e.model,
                "state": state,
                "cooldown_until": datetime.fromtimestamp(until, tz=timezone.utc).isoformat() if until else None,
                "reason": reason,
                "calls_today": st.calls_today,
                "tokens_today": st.tokens_today,
                "last_error": st.last_error,
            })
        return rows

    async def retest(self, entry_key: str) -> dict[str, Any]:
        """Re-test one entry (Health page button): asks the provider's model list with this entry's key."""
        entry = next((e for e in self._entries if e.key == entry_key), None)
        if entry is None:
            raise KeyError(f"no chain entry {entry_key!r}")
        st = self._state[entry.key]
        if st.state == STATE_UNHEALTHY:
            st.state, st.cooldown_until, st.reason, st.consecutive_5xx = STATE_HEALTHY, None, None, 0
            self._save(st)
        if self._api_key(entry) is not None:
            await self._check_models([entry])
        return next(row for row in self.status() if row["entry"] == entry_key)

    # ------------------------------------------------------------------ one provider call

    async def _call(self, entry: ChainEntry, api_key: str, body: dict[str, Any], item: list[float]) -> _Attempt:
        st = self._state[entry.key]
        self._roll_day(st, self._clock())
        st.calls_today += 1
        try:
            resp = await self._client.post(
                f"{entry.base_url}/chat/completions", json=body, headers={"Authorization": f"Bearer {api_key}"}
            )
        except httpx.HTTPError as exc:
            self._release(entry, item)
            # Transport trouble (offline, DNS, timeout) says nothing about the provider: pause briefly, do not
            # count it towards the "three 5xx in a row" trip.
            self._paced_until[entry.key] = max(self._paced_until.get(entry.key, 0.0), self._clock() + NETWORK_PAUSE_SECONDS)
            st.last_error = self._redact(f"network error: {type(exc).__name__}: {exc}")[:300]
            self._save(st)
            return _Attempt("failed")
        now = self._clock()
        status = resp.status_code
        if status < 500:
            st.consecutive_5xx = 0      # "in a row": any non-5xx answer breaks the streak
        if status == 429:
            self._release(entry, item)
            wait = parse_duration(resp.headers.get("retry-after"))
            if wait is None:
                wait = parse_duration(resp.headers.get("x-ratelimit-reset-tokens")) or DEFAULT_COOLDOWN_SECONDS
            self._set_cooling(entry, now + max(wait, 1.0), "rate limited (429)", self._error_text(resp))
            return _Attempt("failed")
        if status in (401, 403, 404):
            self._release(entry, item)
            reason = {401: "401 invalid or missing API key", 403: "403 access forbidden", 404: "404 model or endpoint not found"}[status]
            self._set_unhealthy(entry, reason, None, self._error_text(resp))
            return _Attempt("failed")
        if status >= 500:
            self._release(entry, item)
            self._record_server_failure(entry, f"HTTP {status}: {self._error_text(resp)}")
            return _Attempt("failed")
        if status != 200:
            # 400 (e.g. best-effort JSON failure, unsupported schema), 413, 422: the answer for this job is unusable
            self._release(entry, item)
            st.last_error = f"HTTP {status}: {self._error_text(resp)}"
            self._save(st)
            return _Attempt("invalid")

        self._record_success(entry)
        try:
            payload = resp.json()
            choice = payload["choices"][0]
            content = choice["message"]["content"]
            tokens = int((payload.get("usage") or {}).get("total_tokens") or 0)
            finish = choice.get("finish_reason")
        except (ValueError, KeyError, IndexError, TypeError):
            st.last_error = "HTTP 200 with an unexpected response body"
            self._save(st)
            return _Attempt("invalid")
        if tokens:
            item[1] = tokens
        st.tokens_today += tokens or int(item[1])
        self._save(st)
        self._apply_rate_headers(entry, resp.headers, tokens or int(item[1]), now)
        if finish == "length" or not isinstance(content, str):
            st.last_error = "answer cut off (finish_reason=length) or empty"
            self._save(st)
            return _Attempt("invalid", tokens=tokens)
        return _Attempt("ok", content, tokens)

    # ------------------------------------------------------------------ health and pacing

    def _usable(self, entry: ChainEntry, now: float) -> bool:
        st = self._state[entry.key]
        if st.state == STATE_UNHEALTHY and st.cooldown_until is None:
            return False
        if st.cooldown_until is not None and now < st.cooldown_until:
            return False
        paced = self._paced_until.get(entry.key)
        return paced is None or now >= paced

    def _api_key(self, entry: ChainEntry) -> str | None:
        """The key for this call, or None (and the entry marked unhealthy) when the variable is not set."""
        value = (self._environ.get(entry.key_env) or "").strip()
        if value:
            return value
        st = self._state[entry.key]
        reason = f"env var {entry.key_env} not set"
        if st.state != STATE_UNHEALTHY or st.reason != reason:
            self._set_unhealthy(entry, reason, None, None)
        return None

    def _reserve(self, entry: ChainEntry, estimate: int, now: float) -> list[float] | None:
        """Local per-minute pacing. Returns the window item for this call, or None (entry paused until the window frees)."""
        window = self._windows[entry.key]
        window[:] = [w for w in window if now - w[0] < 60.0]
        max_tokens = int(entry.tpm * PACE_MARGIN)
        max_requests = max(1, int(entry.rpm * PACE_MARGIN))
        if window:
            tokens = sum(w[1] for w in window)
            requests = len(window)
            if requests >= max_requests or tokens + estimate > max_tokens:
                free_at = window[-1][0] + 60.0
                for ts, used in window:
                    tokens -= used
                    requests -= 1
                    if requests < max_requests and tokens + estimate <= max_tokens:
                        free_at = ts + 60.0
                        break
                self._paced_until[entry.key] = free_at
                return None
        item = [now, float(estimate)]
        window.append(item)
        return item

    def _apply_rate_headers(self, entry: ChainEntry, headers: httpx.Headers, last_tokens: int, now: float) -> None:
        """Switch away early when the provider says a limit is nearly reached."""
        remaining_tokens = _to_int(headers.get("x-ratelimit-remaining-tokens"))
        limit_tokens = _to_int(headers.get("x-ratelimit-limit-tokens"))
        if remaining_tokens is not None and limit_tokens and remaining_tokens < max(limit_tokens * HEADER_TOKEN_MARGIN, last_tokens):
            wait = parse_duration(headers.get("x-ratelimit-reset-tokens")) or DEFAULT_COOLDOWN_SECONDS
            self._paced_until[entry.key] = now + wait
        remaining_requests = _to_int(headers.get("x-ratelimit-remaining-requests"))
        limit_requests = _to_int(headers.get("x-ratelimit-limit-requests"))
        if remaining_requests is not None and limit_requests and remaining_requests <= max(1, math.ceil(limit_requests * HEADER_REQUEST_MARGIN)):
            wait = parse_duration(headers.get("x-ratelimit-reset-requests")) or DEFAULT_COOLDOWN_SECONDS
            self._set_cooling(entry, now + wait, "daily request limit nearly reached", None)

    def _earliest_retry(self, now: float) -> float | None:
        times = []
        for e in self._entries:
            st = self._state[e.key]
            for t in (st.cooldown_until, self._paced_until.get(e.key)):
                if t is not None and t > now:
                    times.append(t)
        return max(min(times) - now, 0.0) if times else None

    def _record_success(self, entry: ChainEntry) -> None:
        st = self._state[entry.key]
        st.state, st.cooldown_until, st.reason, st.consecutive_5xx = STATE_HEALTHY, None, None, 0

    def _record_server_failure(self, entry: ChainEntry, error: str) -> None:
        st = self._state[entry.key]
        st.consecutive_5xx += 1
        if st.consecutive_5xx >= SERVER_FAILURES_TO_TRIP:
            self._set_unhealthy(entry, f"{st.consecutive_5xx} server errors in a row", self._clock() + UNHEALTHY_5XX_SECONDS, error)
        else:
            st.last_error = self._redact(error)[:300]
            self._save(st)

    def _set_cooling(self, entry: ChainEntry, until: float, reason: str, error: str | None) -> None:
        st = self._state[entry.key]
        st.state, st.cooldown_until, st.reason = STATE_COOLING, until, reason
        if error is not None:
            st.last_error = self._redact(f"{reason}: {error}")[:300]
        self._save(st)
        self._log(logging.INFO, f"{entry.key}: cooling until {until:.0f} ({reason})")

    def _set_unhealthy(self, entry: ChainEntry, reason: str, retest_at: float | None, error: str | None) -> None:
        st = self._state[entry.key]
        st.state, st.cooldown_until, st.reason = STATE_UNHEALTHY, retest_at, reason
        st.last_error = self._redact(f"{reason}: {error}" if error else reason)[:300]
        self._save(st)
        self._log(logging.WARNING, f"{entry.key}: unhealthy: {reason}")

    # ------------------------------------------------------------------ model list

    async def _check_models(self, entries: list[ChainEntry]) -> None:
        first = entries[0]
        api_key = self._api_key(first)
        if api_key is None:
            return
        try:
            resp = await self._client.get(f"{first.base_url}/models", headers={"Authorization": f"Bearer {api_key}"})
        except httpx.HTTPError as exc:
            self._log(logging.WARNING, f"model list from {first.base_url} failed: {type(exc).__name__}: {exc}")
            return
        if resp.status_code in (401, 403):
            for e in entries:
                self._set_unhealthy(e, f"{resp.status_code} model list refused: API key rejected", None, self._error_text(resp))
            return
        if resp.status_code != 200:
            self._log(logging.WARNING, f"model list from {first.base_url} returned HTTP {resp.status_code}; entries left as they were")
            return
        try:
            listed = {m["id"] for m in resp.json()["data"]}
        except (ValueError, KeyError, TypeError):
            self._log(logging.WARNING, f"model list from {first.base_url} has an unexpected shape; entries left as they were")
            return
        for e in entries:
            if e.model not in listed:
                self._set_unhealthy(e, f"model {e.model} is no longer offered by {e.provider}", None, None)

    # ------------------------------------------------------------------ small helpers

    def _roll_day(self, st: EntryState, now: float) -> None:
        today = time.strftime("%Y-%m-%d", time.gmtime(now))
        if st.day != today:
            st.day, st.calls_today, st.tokens_today = today, 0, 0

    def _release(self, entry: ChainEntry, item: list[float]) -> None:
        """Drop a reservation for a call that did not consume quota (it may already have aged out of the window)."""
        window = self._windows[entry.key]
        for i, w in enumerate(window):
            if w is item:
                del window[i]
                return

    def _save(self, st: EntryState) -> None:
        self._store.put(replace(st))

    def _redact(self, text: str) -> str:
        text = redact_secrets(text, self._environ)
        for e in self._entries:
            value = (self._environ.get(e.key_env) or "").strip()
            if value:
                text = text.replace(value, REDACTED)
        return text

    def _error_text(self, resp: httpx.Response) -> str:
        try:
            message = str(resp.json()["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = resp.text
        return self._redact(message[:200])

    def _log(self, level: int, message: str) -> None:
        log.log(level, self._redact(message))
