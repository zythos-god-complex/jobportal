"""One company, one check: list the jobs, find the new ones, screen them, store what survives.

This is the "new only" logic of PLAN.md section 9 plus the status mapping of section 12. Order of work for a
live company: list -> surge guard -> screen new jobs (title, location, then details and rules) -> record the
listing as seen -> closure -> bookkeeping. New jobs are screened BEFORE they are recorded as seen, so a
cancelled or crashed check re-screens them next time instead of losing them.
"""
from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import NamedTuple, Protocol

from jobportal.adapters import get_adapter
from jobportal.adapters.base import Adapter
from jobportal.classify.facts import Facts
from jobportal.errors import (
    BlockedError,
    FetchError,
    NetworkError,
    ParseError,
    RateLimitedError,
    RobotsDisallowedError,
    ServerError,
)
from jobportal.fetch.types import Fetcher
from jobportal.models import (
    STATUS_BLOCKED,
    STATUS_NEEDS_REVIEW,
    STATUS_UNSUPPORTED,
    ConditionalState,
    JobListing,
    ListResult,
    Source,
)
from jobportal.pipeline.decision import Decision, decide
from jobportal.pipeline.grouping import group_key
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.store import CompanyRow, JobUpsert, Repository

log = logging.getLogger(__name__)

SURGE_MIN = 25               # PLAN.md section 9: more than max(25, 40% of known open jobs) undated new jobs
SURGE_SHARE = 0.40
MAX_INLINE_DETAILS = 40      # detail requests per company per check; the rest are finished by the background step
MAX_TEXT_CHARS = 120_000
RESCREEN_KEY = "rescreen_pending"


class AIQueueLike(Protocol):
    enabled: bool

    def notify(self) -> None: ...


@dataclass
class CheckOutcome:
    company_id: int
    status: str            # ok | not_modified | held | blocked | needs_review | unsupported | failed
    error: str = ""
    listed: int = 0
    new_jobs: int = 0      # new postings that were screened
    matches: int = 0       # of those, how many ended up shown
    complete: bool = False

    @property
    def ok(self) -> bool:
        return self.status in ("ok", "not_modified", "held")


# --------------------------------------------------------------------------- shared helpers

def adapter_for(family: str, cache: dict[str, Adapter | None] | None = None) -> Adapter | None:
    """The adapter instance for an ATS family, or None when no adapter is registered for it."""
    if cache is not None and family in cache:
        return cache[family]
    try:
        adapter: Adapter | None = get_adapter(family)
    except KeyError:
        adapter = None
    if cache is not None:
        cache[family] = adapter
    return adapter


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _has_text(value: str | None) -> bool:
    return bool(value and value.strip())


class FetchedText(NamedTuple):
    listing: JobListing        # the listing refined by the details (extra merged); unchanged when there were none
    text: str | None           # the description, or None when none could be had
    transient: bool            # rate limit, server or network trouble, robots.txt down: stop asking this source for now
    gone: bool                 # the source says the posting no longer exists (404/410)


def robots_unavailable(exc: BaseException) -> bool:
    """robots.txt could not be fetched (5xx, 429, network): PoliteFetcher raises RobotsDisallowedError with a
    reason starting "robots.txt unavailable". That is a transient outage, not a refusal."""
    return isinstance(exc, RobotsDisallowedError) and "unavailable" in exc.reason


async def fetch_text(adapter: Adapter, fetcher: Fetcher, source: Source, listing: JobListing) -> FetchedText:
    """The job's description text and the listing refined by the details.

    The description comes from the listing when the list call already had it; get_details is called only
    otherwise. Text is cut to MAX_TEXT_CHARS here, once, so the rules, the stored description and the AI
    excerpt all work on the same string."""
    if _has_text(listing.description):
        text = listing.description.strip()[:MAX_TEXT_CHARS]  # type: ignore[union-attr]
        return FetchedText(listing, text, False, False)
    try:
        details = await adapter.get_details(fetcher, source, listing)
    except (RateLimitedError, ServerError, NetworkError) as exc:
        log.info("%s: details for %s postponed: %s", source.company, listing.job_id, exc.reason)
        return FetchedText(listing, None, True, False)
    except FetchError as exc:
        if robots_unavailable(exc):
            log.info("%s: details for %s postponed: %s", source.company, listing.job_id, exc.reason)
            return FetchedText(listing, None, True, False)
        log.info("%s: no details for %s: %s", source.company, listing.job_id, exc.reason)
        gone = exc.status in (404, 410) and not isinstance(exc, BlockedError)
        return FetchedText(listing, None, False, gone)
    except (ParseError, NotImplementedError) as exc:
        log.info("%s: no details for %s: %s", source.company, listing.job_id, getattr(exc, "reason", exc))
        return FetchedText(listing, None, False, False)
    text = (details.description or "").strip()[:MAX_TEXT_CHARS]
    refined = replace(
        listing,
        description=text or None,
        posted_at=details.posted_at or listing.posted_at,
        locations=list(details.locations) if details.locations else listing.locations,
        countries=list(details.countries) if details.countries else listing.countries,
        employment_type=details.employment_type or listing.employment_type,
        workplace=details.workplace or listing.workplace,
        extra={**details.extra, **listing.extra},
    )
    return FetchedText(refined, text or None, False, False)


def extract_job_facts(listing: JobListing, text: str) -> Facts:
    # Imported here so the module order never matters while the classifier is being built.
    from jobportal.classify.rules import extract_facts

    hints = {k: v for k, v in (("employment_type", listing.employment_type), ("workplace", listing.workplace)) if v}
    return extract_facts(text, title=listing.title, hints=hints or None)


def assign_ai_state(facts: Facts, decision: Decision, ai_enabled: bool) -> bool:
    """A shown job with unsure fields waits for AI (the "checking" badge). Returns True when it does."""
    wants = bool(ai_enabled and decision.show and facts.unsure)
    facts.ai_state = "pending" if wants else "not_needed"
    return wants


# --------------------------------------------------------------------------- rescreen requests

def get_rescreen(repo: Repository, company_id: int) -> set[str]:
    data = repo.get_setting(RESCREEN_KEY, {}) or {}
    return {str(j) for j in data.get(str(company_id), [])}


def add_rescreen(repo: Repository, additions: Mapping[int, Iterable[str]], now: datetime) -> int:
    """Ask for jobs that only exist as a seen id and a title (seen_jobs) to be screened again from a fresh
    listing, which supplies their URL, locations and extra. Persisted in the settings table, so the request
    survives a restart. Returns how many ids were added."""
    added = 0
    with repo.transaction():
        data = dict(repo.get_setting(RESCREEN_KEY, {}) or {})
        for company_id, ids in additions.items():
            merged = dict.fromkeys(data.get(str(company_id), []))
            before = len(merged)
            merged.update(dict.fromkeys(ids))
            added += len(merged) - before
            if merged:
                data[str(company_id)] = list(merged)
        if added:
            repo.set_setting(RESCREEN_KEY, data, now)
    return added


def clear_rescreen(repo: Repository, company_id: int, job_ids: Iterable[str], now: datetime) -> None:
    done = set(job_ids)
    if not done:
        return
    with repo.transaction():
        data = dict(repo.get_setting(RESCREEN_KEY, {}) or {})
        left = [j for j in data.get(str(company_id), []) if j not in done]
        if left:
            data[str(company_id)] = left
        else:
            data.pop(str(company_id), None)
        repo.set_setting(RESCREEN_KEY, data, now)


# --------------------------------------------------------------------------- the check

async def check_company(
    company: CompanyRow,
    adapter: Adapter | None,
    fetcher: Fetcher,
    repo: Repository,
    settings: FilterSettings,
    now: datetime,
    ai_queue: AIQueueLike | None = None,
    *,
    full_listing: bool = False,
) -> CheckOutcome:
    """Check one company and store the result. Never raises for source problems: they become status.

    full_listing=True asks for the whole list instead of stopping at already-seen jobs (closure sweeps and
    baselines of paged sources)."""
    if adapter is None:
        reason = f"no adapter for ATS family {company.ats_type!r}"
        repo.set_company_status(company.id, STATUS_UNSUPPORTED, reason, now)
        return CheckOutcome(company.id, "unsupported", error=reason)
    return await _CompanyCheck(company, adapter, fetcher, repo, settings, now, ai_queue, full_listing).run()


class _CompanyCheck:
    def __init__(self, company: CompanyRow, adapter: Adapter, fetcher: Fetcher, repo: Repository,
                 settings: FilterSettings, now: datetime, ai_queue: AIQueueLike | None, full_listing: bool) -> None:
        self.company, self.adapter, self.fetcher, self.repo = company, adapter, fetcher, repo
        self.settings, self.now, self.ai_queue = settings, now, ai_queue
        self.full_listing = full_listing
        self.ai_enabled = bool(ai_queue is not None and ai_queue.enabled)
        self.source = company.to_source()
        self.baselining = False
        self.baseline_at: datetime | None = None
        self.details_left = MAX_INLINE_DETAILS
        self.details_ok = True

    # -- flow

    async def run(self) -> CheckOutcome:
        c = self.company
        if c.state == "new":
            self.repo.start_baselining(c.id, self.now)
            c = self.company = replace(c, state="baselining", baseline_at=c.baseline_at or self.now)
        self.baselining = c.state != "live"
        self.baseline_at = c.baseline_at
        pending = set() if self.baselining else get_rescreen(self.repo, c.id)
        # Baselines, sweeps and rescreens need the whole list; plain live checks may stop at seen jobs.
        wide = self.full_listing or self.baselining or (bool(pending) and not self.adapter.whole_list)
        # A 304 would skip closure, so never send validators while an open job already has a miss to confirm.
        use_validators = not (self.full_listing or self.baselining or pending or self.repo.has_missed_open(c.id))
        seen = self.repo.get_seen_ids(c.id)
        try:
            res = await self.adapter.list_jobs(
                self.fetcher, self.source,
                is_seen=(lambda _id: False) if wide else seen.__contains__,
                state=c.conditional_state() if use_validators else None)
        except Exception as exc:
            return self._failed(exc)
        if res.not_modified:
            self.repo.record_attempt_success(c.id, self.now, state=_validators(res))
            return CheckOutcome(c.id, "not_modified")
        try:
            return await self._handle_listing(res, seen, pending)
        except Exception as exc:
            log.exception("%s: processing the listing failed", c.name)
            return self._failed(exc, internal=True)

    async def _handle_listing(self, res: ListResult, seen: set[str], pending: set[str]) -> CheckOutcome:
        c, repo, now = self.company, self.repo, self.now
        listings = list({item.job_id: item for item in res.jobs}.values())
        unseen = [item for item in listings if item.job_id not in seen]
        held, base = False, 0
        candidates: list[JobListing] = []
        if not self.baselining:
            fresh = [item for item in unseen if not self._is_old(item)]
            base = repo.count_open_seen(c.id)
            undated = sum(1 for item in fresh if item.posted_at is None)
            if undated > max(SURGE_MIN, SURGE_SHARE * base):
                held = True
                log.warning("%s: surge held, %d undated new jobs against %d known open", c.name, undated, base)
            else:
                candidates = fresh + [item for item in listings if item.job_id in pending and item.job_id in seen]

        screened, new_jobs, matches, rescreened = [], 0, 0, set()
        failed_ids: set[str] = set()
        for listing in candidates:
            try:
                matched, stage, shown = await self._screen(listing)
            except Exception:
                # Not recorded as seen below, so the job is screened again next time instead of being lost.
                log.exception("%s: screening job %s failed", c.name, listing.job_id)
                failed_ids.add(listing.job_id)
                continue
            screened.append((listing.job_id, matched, stage))
            if listing.job_id in pending and listing.job_id in seen:
                rescreened.add(listing.job_id)
            else:
                new_jobs += 1
                matches += int(shown)

        group_keys = None if self.baselining else {i.job_id: group_key(c.name, i) for i in unseen}
        to_record = [item for item in listings if item.job_id not in failed_ids]
        repo.record_seen(c.id, to_record, now, baseline=self.baselining or held, group_keys=group_keys)
        if not c.is_delayed_source and any(item.extra.get("delayed_source") for item in listings):
            repo.set_delayed_source(c.id, True, now)
        repo.mark_screened(c.id, screened)
        listed_ids = {item.job_id for item in listings}
        if res.complete:
            rescreened |= {j for j in pending if j not in listed_ids}   # gone from the source: nothing to screen
        if rescreened:
            clear_rescreen(repo, c.id, rescreened, now)

        if res.complete:
            repo.apply_closure(c.id, listed_ids, now, complete=True)
            repo.mark_swept(c.id, now)
            # An empty answer from a source that reports jobs is a glitch: do not go live on it.
            if self.baselining and (listings or not res.total_reported):
                repo.complete_baseline(c.id, now)
        open_seen = res.total_reported if res.total_reported is not None else (len(listings) if res.complete else None)
        validators = _validators(res) if (res.complete or not (self.baselining or self.full_listing)) else None
        if held:
            reason = f"held surge: {len(unseen)} new jobs against {base} known open; recorded without showing"
            repo.set_company_status(c.id, STATUS_NEEDS_REVIEW, reason, now)
        repo.record_attempt_success(c.id, now, open_jobs_seen=open_seen, state=validators, keep_status=held)
        return CheckOutcome(c.id, "held" if held else "ok", listed=len(listings), new_jobs=new_jobs,
                            matches=matches, complete=res.complete)

    def _is_old(self, listing: JobListing) -> bool:
        return bool(listing.posted_at and self.baseline_at and aware(listing.posted_at) < aware(self.baseline_at))

    # -- one new job

    async def _screen(self, listing: JobListing) -> tuple[bool, str, bool]:
        """Title, location, then details and rules. Returns (title matched, last stage, shown).
        Jobs that fail the title or are all outside the US are not stored; every other one is stored so a
        settings change can bring it back without another fetch."""
        c = self.company
        first = decide(listing, None, self.settings, self.baseline_at)
        if not first.show and first.stage == "title":
            return False, "title", False
        if first.location is not None and first.location.status == "non_us":
            return True, "location", False
        if not first.show:
            self._store(listing, first, None, None)
            return True, "location", False
        needs_fetch = not _has_text(listing.description)
        if needs_fetch and (not self.details_ok or self.details_left <= 0):
            return self._provisional(listing, first)
        if needs_fetch:
            self.details_left -= 1
        fetched = await fetch_text(self.adapter, self.fetcher, self.source, listing)
        if fetched.transient:
            self.details_ok = False
        if fetched.text is None:
            return self._provisional(listing, first)
        refined, text = fetched.listing, fetched.text
        facts = extract_job_facts(refined, text)
        decision = decide(refined, facts, self.settings, self.baseline_at)
        if assign_ai_state(facts, decision, self.ai_enabled) and self.ai_queue is not None:
            self.ai_queue.notify()
        self._store(refined, decision, facts, text)
        return True, "details", decision.show

    def _provisional(self, listing: JobListing, decision: Decision) -> tuple[bool, str, bool]:
        """Shown without facts. The row keeps url, locations and the adapter's extra, so the background step
        can fetch the details later, even after a restart."""
        self._store(listing, decision, None, None)
        return True, "location", True

    def _store(self, listing: JobListing, decision: Decision, facts: Facts | None, text: str | None) -> None:
        keyed = replace(listing, description=text or listing.description)
        job = JobUpsert.from_pipeline(self.company.id, listing, decision, group_key(self.company.name, keyed),
                                      self.adapter.family, facts, text)
        self.repo.insert_or_update_job(job, self.now)

    # -- failures

    def _failed(self, exc: Exception, *, internal: bool = False) -> CheckOutcome:
        c, repo, now = self.company, self.repo, self.now
        if robots_unavailable(exc):         # robots.txt itself is erroring: an outage, not a refusal
            assert isinstance(exc, RobotsDisallowedError)
            repo.record_attempt_failure(c.id, now, exc.reason)
            return CheckOutcome(c.id, "failed", error=exc.reason)
        if isinstance(exc, BlockedError):   # includes robots.txt refusals
            repo.record_attempt_failure(c.id, now, exc.reason, status=STATUS_BLOCKED, status_reason=exc.reason)
            return CheckOutcome(c.id, "blocked", error=exc.reason)
        if isinstance(exc, ParseError):
            reason = f"unexpected response format: {exc.reason}"
            repo.record_attempt_failure(c.id, now, reason, status=STATUS_NEEDS_REVIEW, status_reason=reason)
            return CheckOutcome(c.id, "needs_review", error=reason)
        if isinstance(exc, FetchError) and exc.status in (404, 410):
            reason = f"source not found (HTTP {exc.status}); the identifier may have changed"
            repo.record_attempt_failure(c.id, now, reason, status=STATUS_NEEDS_REVIEW, status_reason=reason)
            return CheckOutcome(c.id, "needs_review", error=reason)
        retry_after = exc.retry_after if isinstance(exc, RateLimitedError) else None
        if isinstance(exc, FetchError):
            error = exc.reason
        else:
            error = f"{'internal error' if internal else 'unexpected error'}: {type(exc).__name__}: {exc}"
            if not internal:
                log.exception("%s: unexpected error while listing", c.name)
        repo.record_attempt_failure(c.id, now, error, retry_after_seconds=retry_after)
        return CheckOutcome(c.id, "failed", error=error)


def _validators(res: ListResult) -> ConditionalState | None:
    """The HTTP validators to store, or None to keep the stored ones."""
    state = res.state
    return state if (state.etag or state.last_modified) else None
