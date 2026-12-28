"""One company, one check: list the jobs, find the new ones, screen them, store what survives.

This is the "new only" logic of PLAN.md section 9 plus the status mapping of section 12. Order of work for a
live company: list -> surge guard -> screen new jobs (title, location, then details and rules) -> record the
listing as seen -> closure -> bookkeeping. New jobs are screened BEFORE they are recorded as seen, so a
cancelled or crashed check re-screens them next time instead of losing them.
"""
from __future__ import annotations

import copy
import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple, Protocol

from jobportal.adapters import get_adapter
from jobportal.adapters.base import Adapter
from jobportal.classify.facts import Facts
from jobportal.config import ShowSince, posted_on_or_after
from jobportal.errors import (
    BlockedError,
    FetchError,
    NetworkError,
    ParseError,
    RateLimitedError,
    RobotsDisallowedError,
    ServerError,
)
from jobportal.fetch.limiter import BUSY_TEXT, HostBusyError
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
from jobportal.pipeline.locations import judge_location
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.pipeline.titles import ai_candidate, match_role
from jobportal.store import CompanyRow, JobUpsert, Repository
from jobportal.store.db import parse_ts, ts

log = logging.getLogger(__name__)

SURGE_MIN = 25               # PLAN.md section 9: more than max(25, 40% of known open jobs) undated new jobs
FIRST_LOOK_SLACK = 10        # a repeat first-look pass may turn up this many unseen postings (new ones) and still end it
SURGE_SHARE = 0.40
MAX_INLINE_DETAILS = 40      # detail requests per company per check; the rest are finished by the background step
MAX_TEXT_CHARS = 120_000
# Hiring systems that count a visitor's requests across all their customers: every company of theirs shares one slow
# lane (fetch.limiter.SHARED_LANES). They are checked in turns, one long listing at a time, with short first looks.
PATIENT_FAMILIES = frozenset({"workday"})
# Systems whose list is newest first with dates, and whose boards can be too large to read in full: a first look
# reads only the recent postings (_reading_hints).
DATED_LOOK_FAMILIES = PATIENT_FAMILIES | {"oracle", "phenom", "eightfold", "icims", "amazon"}
RESCREEN_DAYS = 14           # on such a system: how far back rescreen requests are looked for
RESCREEN_KEY = "rescreen_pending"
# Jobs whose title the AI has just sorted into a role. Soft requests: screened when the next listing happens to
# contain them (new jobs sit at the top of newest-first listings), never a reason for a full listing.
TITLE_RESCREEN_KEY = "title_rescreen"
TITLE_LOOK_PAGES = 5         # ... but a paged list is read this many pages further to find them; then they are let go
BACKFILL_QUEUED_KEY = "backfill_queued"      # {company_id: {job_id: queued_at}} of rescreen_pending ids put there by the backfill
BACKFILL_GAVE_UP_KEY = "backfill_gave_up"    # {company_id: {job_id: when}} backfill ids a listing never reached; not queued again
# A backfill request still pending after this is given up. Every company is read within a few hours (directory
# boards take turns), and a paged source lists in full while a request is pending, so this must not be long.
BACKFILL_MAX_AGE = timedelta(hours=6)
BACKFILL_MAX_QUEUE = 1200                    # most backfill ids pending at once
BACKFILL_PER_CYCLE = 400     # show_posted_since: title-matching seen ids queued for screening at the start of each cycle
BACKFILL_SCAN_PAGE = 2000    # rows read per candidate query (keyset pages)
BACKFILL_SCAN_MAX = 20_000   # most candidates examined (title-screened) per cycle; the rest resumes next cycle
BACKFILL_PER_COMPANY = 200   # ... and the most a baselining company screens from its own seen ids per check


class AIQueueLike(Protocol):
    enabled: bool

    def notify(self) -> None: ...


@dataclass
class CheckOutcome:
    company_id: int
    status: str            # ok | not_modified | held | blocked | needs_review | unsupported | failed | postponed
    error: str = ""
    listed: int = 0
    new_jobs: int = 0      # new postings that were screened
    matches: int = 0       # of those, how many ended up shown
    complete: bool = False

    @property
    def ok(self) -> bool:
        return self.status in ("ok", "not_modified", "held", "postponed")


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


def lane_paused(exc: BaseException) -> bool:
    """The request was not sent at all because its host's lane is booked out or standing still."""
    return isinstance(exc, HostBusyError) or (robots_unavailable(exc) and BUSY_TEXT in str(exc))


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
        if robots_unavailable(exc) or exc.status == 429:     # "too many requests" says nothing about this posting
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
        url=details.extra.pop("page_url", None) or listing.url,     # an adapter that found the page elsewhere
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


def recent_at_first_look(posted_at: datetime | None, baseline_at: datetime | None,
                         window: timedelta | None) -> bool:
    """True when the posting's OWN date is no more than `window` older than its company's first look
    (baseline_at), or later. Such a posting counts as new although it already existed when the app first read
    the company (app.yaml: first_look_days). False without a date, a baseline or a window.

    Same convention as posted_on_or_after: a date at exactly 00:00:00 UTC is a day-only date and is compared
    by calendar day, so its whole day counts. Naive values are taken as UTC."""
    if posted_at is None or baseline_at is None or not window or window <= timedelta(0):
        return False
    cutoff = (aware(baseline_at) - window).astimezone(timezone.utc)
    posted = aware(posted_at).astimezone(timezone.utc)
    if (posted.hour, posted.minute, posted.second, posted.microsecond) == (0, 0, 0, 0):
        return posted.date() >= cutoff.date()
    return posted >= cutoff


def exemption_start(baseline_at: datetime | None, window: timedelta | None,
                    since: ShowSince | None) -> tuple[datetime, date] | None:
    """From when on a company's postings are exempt from the "found at the first look = old" rule: the earlier
    of the show_posted_since cutoff and the start of the first-look window, as (moment in UTC, calendar day for
    day-only dates). None when neither rule applies."""
    starts: list[tuple[datetime, date]] = []
    if since is not None:
        starts.append((since.start_utc, since.day))
    if baseline_at is not None and window and window > timedelta(0):
        cutoff = (aware(baseline_at) - window).astimezone(timezone.utc)
        starts.append((cutoff, cutoff.date()))
    if not starts:
        return None
    return min(s[0] for s in starts), min(s[1] for s in starts)


def effective_baseline(baseline_at: datetime | None, posted_at: datetime | None,
                       since: ShowSince | None, window: timedelta | None = None) -> datetime | None:
    """The baseline to give decide(). A posting is exempt from the "posted before the company's baseline = old"
    rule (None = no baseline) when its own date is on or after the show_posted_since cutoff, or no more than
    the first-look window older than the baseline. Everything else keeps the company's baseline. With no
    cutoff and no window this returns baseline_at unchanged."""
    if posted_on_or_after(posted_at, since) or recent_at_first_look(posted_at, baseline_at, window):
        return None
    return baseline_at


# --------------------------------------------------------------------------- rescreen requests

def get_rescreen(repo: Repository, company_id: int, key: str = RESCREEN_KEY) -> set[str]:
    data = repo.get_setting(key, {}) or {}
    return {str(j) for j in data.get(str(company_id), [])}


def add_rescreen(repo: Repository, additions: Mapping[int, Iterable[str]], now: datetime,
                 key: str = RESCREEN_KEY) -> int:
    """Ask for jobs that only exist as a seen id and a title (seen_jobs) to be screened again from a fresh
    listing, which supplies their URL, locations and extra. Persisted in the settings table, so the request
    survives a restart. Returns how many ids were added."""
    added = 0
    with repo.transaction():
        data = dict(repo.get_setting(key, {}) or {})
        for company_id, ids in additions.items():
            merged = dict.fromkeys(data.get(str(company_id), []))
            before = len(merged)
            merged.update(dict.fromkeys(ids))
            added += len(merged) - before
            if merged:
                data[str(company_id)] = list(merged)
        if added:
            repo.set_setting(key, data, now)
    return added


def clear_rescreen(repo: Repository, company_id: int, job_ids: Iterable[str], now: datetime,
                   key: str = RESCREEN_KEY) -> None:
    done = set(job_ids)
    if not done:
        return
    with repo.transaction():
        data = dict(repo.get_setting(key, {}) or {})
        if str(company_id) not in data:
            return
        left = [j for j in data.get(str(company_id), []) if j not in done]
        if left:
            data[str(company_id)] = left
        else:
            data.pop(str(company_id), None)
        repo.set_setting(key, data, now)


def _backfill_state(repo: Repository, key: str) -> dict[str, dict[str, str]]:
    data = repo.get_setting(key, {}) or {}
    return {str(c): {str(j): str(t) for j, t in ids.items()} for c, ids in data.items() if isinstance(ids, dict)}


def queue_backfill(repo: Repository, now: datetime, limit: int = BACKFILL_PER_CYCLE) -> int:
    with repo.transaction():     # read-modify-write of the settings rows must not interleave with clear_rescreen
        return _queue_backfill(repo, now, limit)   # see its docstring


def _queue_backfill(repo: Repository, now: datetime, limit: int) -> int:
    """show_posted_since, retroactive part. Run once per cycle start: find open seen jobs of live companies
    whose own posted date is on or after the cutoff and that were never screened (they were recorded silently by
    an earlier baseline). They are read in keyset pages (newest first, at most BACKFILL_SCAN_MAX examined per
    cycle) and title-screened locally with match_role under the current filter settings BEFORE any cap: titles
    matching no role are marked screened at once (title_matched 0, stage "title"; no network), and at most `limit`
    title-matching ones not queued yet are queued as rescreen requests. The
    company's next check then lists it afresh (no 304 shortcut while requests are pending) and screens the
    ids it still lists through the normal path; the ids it no longer lists are dropped (closed) there.

    Bounded: every queued id remembers when it was queued (BACKFILL_QUEUED_KEY). One that is still pending after
    BACKFILL_MAX_AGE (a paged source whose listing never reaches it) is given up (BACKFILL_GAVE_UP_KEY, never
    queued again) so it cannot force wide, validator-free listings forever; the queue never holds more than
    BACKFILL_MAX_QUEUE ids. With no active cutoff all backfill requests are removed again.

    Idempotent and resumable: a screened id gets title_matched set, so the query never returns it again; ids
    already queued are skipped, so each cycle moves on to the next batch. Returns how many ids were queued."""
    since = repo.show_posted_since
    rescreen = {str(c): list(ids) for c, ids in (repo.get_setting(RESCREEN_KEY, {}) or {}).items()}
    tracked = _backfill_state(repo, BACKFILL_QUEUED_KEY)
    gave_up = _backfill_state(repo, BACKFILL_GAVE_UP_KEY)
    # A deep copy: the three structures are changed in place below, and comparing them with themselves would
    # always say "nothing changed", so the queued requests would never be saved.
    old_state = copy.deepcopy((rescreen, tracked, gave_up))

    # Forget tracked ids that are no longer pending (screened, or gone from the source).
    for cid in list(tracked):
        pending = set(rescreen.get(cid, ()))
        tracked[cid] = {j: t for j, t in tracked[cid].items() if j in pending}
        if not tracked[cid]:
            del tracked[cid]
    # Drop backfill requests that are expired, or all of them once the cutoff is off.
    cutoff = now - BACKFILL_MAX_AGE
    for cid in list(tracked):
        drop = {j for j, t in tracked[cid].items() if since is None or (parse_ts(t) or now) <= cutoff}
        if not drop:
            continue
        if since is not None:
            gave_up.setdefault(cid, {}).update({j: ts(now) for j in drop})
            log.info("backfill: gave up on %d pending ids of company %s (not reached in %s)", len(drop), cid,
                     BACKFILL_MAX_AGE)
        left = [j for j in rescreen.get(cid, []) if j not in drop]
        if left:
            rescreen[cid] = left
        else:
            rescreen.pop(cid, None)
        tracked[cid] = {j: t for j, t in tracked[cid].items() if j not in drop}
        if not tracked[cid]:
            del tracked[cid]
    if since is None:
        gave_up = {}

    count = examined = filtered = 0
    if since is not None:
        queued = {(int(cid), j) for cid, ids in rescreen.items() for j in ids}
        skip = queued | {(int(cid), j) for cid, ids in gave_up.items() for j in ids}
        room = min(limit, BACKFILL_MAX_QUEUE - sum(len(v) for v in tracked.values()))
        settings = repo.get_filter_settings()      # read now: role lists may have been edited since the last cycle
        non_matching: dict[int, list[tuple[str, bool, str]]] = {}
        for_ai: list[tuple[str, int, str, str]] = []
        after: tuple[str, int, str] | None = None
        read_cap = BACKFILL_SCAN_MAX + len(skip)   # skipped (already queued / given up) rows do not use the budget
        read = 0
        while examined < BACKFILL_SCAN_MAX and read < read_cap:
            page = repo.backfill_scan(since, min(BACKFILL_SCAN_PAGE, read_cap - read), after)
            if not page:
                break
            read += len(page)
            after = (page[-1][3], page[-1][0], page[-1][1])
            for company_id, job_id, title, _posted in page:
                if (company_id, job_id) in skip:
                    continue
                examined += 1
                if match_role(title, settings) is None:
                    # No role in the title: screened right here (no network, no details). Never selected again;
                    # a later role-keyword change re-screens it like any other unmatched title.
                    non_matching.setdefault(company_id, []).append((job_id, False, "title"))
                    filtered += 1
                    core = ai_candidate(title, settings) if repo.title_ai else None
                    if core:      # the AI sorts it; if it turns out to be a role the job is screened again
                        for_ai.append((core, company_id, job_id, title))
                elif count < room:
                    rescreen.setdefault(str(company_id), []).append(job_id)
                    tracked.setdefault(str(company_id), {})[job_id] = ts(now)
                    count += 1
            if len(page) < BACKFILL_SCAN_PAGE:
                break
        for company_id, rows in non_matching.items():
            repo.mark_screened(company_id, rows)
        if for_ai:
            repo.queue_titles(for_ai, now)
        log.info("backfill: %d candidates examined, %d filtered out by title, %d queued for screening (posted since %s)",
                 examined, filtered, count, since.day)

    if (rescreen, tracked, gave_up) != old_state:
        repo.set_setting(RESCREEN_KEY, rescreen, now)
        repo.set_setting(BACKFILL_QUEUED_KEY, tracked, now)
        repo.set_setting(BACKFILL_GAVE_UP_KEY, gave_up, now)
    return count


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
        self.dated_look = False      # first look that reads only the recent postings (_reading_hints)
        self.short_rescreen = False  # rescreen requests answered from the recent postings only (_reading_hints)
        self.baseline_at: datetime | None = None
        self.details_left = MAX_INLINE_DETAILS
        self.details_ok = True
        # Screened in this check although they predate the baseline (show_posted_since or the first-look window).
        self.backfill_ids: set[str] = set()
        self.title_look = False               # this check reads a paged list further to find the title_ids
        self.title_ids: set[str] = set()      # seen jobs whose title the AI sorted into a role (screen again)
        self.for_ai: list[tuple[str, int, str, str]] = []   # (core, company_id, job_id, title) to queue for the AI

    # -- flow

    async def run(self) -> CheckOutcome:
        c = self.company
        if c.state == "new":
            self.repo.start_baselining(c.id, self.now)
            c = self.company = replace(c, state="baselining", baseline_at=c.baseline_at or self.now)
        self.baselining = c.state != "live"
        self.baseline_at = c.baseline_at
        pending = set() if self.baselining else get_rescreen(self.repo, c.id)
        # Jobs whose title the AI has sorted into a role since they were first seen (soft: never force a full listing).
        self.title_ids = get_rescreen(self.repo, c.id, TITLE_RESCREEN_KEY)
        # A baselining company does not read rescreen requests: it screens its own never-screened seen ids that
        # are exempt from the baseline rule (left by an earlier, silent baseline pass) straight from the listing.
        start = exemption_start(self.baseline_at, self.repo.first_look_window, self.repo.show_posted_since) \
            if self.baselining else None
        if start is not None:
            pending = self.repo.unscreened_seen_from(c.id, start[0], start[1], BACKFILL_PER_COMPANY)
        # Baselines, sweeps and rescreens need the whole list; plain live checks may stop at seen jobs.
        wide = self.full_listing or self.baselining or (bool(pending) and not self.adapter.whole_list)
        # A 304 would skip closure, so never send validators while an open job already has a miss to confirm.
        use_validators = not (self.full_listing or self.baselining or pending or self.title_ids
                              or self.repo.has_missed_open(c.id))
        pending = pending | self.title_ids
        seen = self.repo.get_seen_ids(c.id)
        self._reading_hints(start, wide)
        is_seen = (lambda _id: False) if wide else seen.__contains__
        if self.title_ids and not wide and not self.adapter.whole_list:
            self.title_look, is_seen = True, _read_further(seen)
        try:
            res = await self.adapter.list_jobs(
                self.fetcher, self.source,
                is_seen=is_seen,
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

    def _reading_hints(self, start: tuple[datetime, date] | None, wide: bool) -> None:
        """What to tell the adapter through Source.params, for DATED_LOOK_FAMILIES. A first look reads the
        newest postings back to a day before the oldest one that could count as new: whatever lies deeper is
        dated before the first look and therefore old, whenever it is met. Rescreen requests (after a change of
        settings) are answered from the postings of the last RESCREEN_DAYS days; older ones are let go. A plain
        check reads the newest postings only and never slices a large board by country. The last two only on a
        system with one slow lane (PATIENT_FAMILIES)."""
        family = self.company.ats_type
        if self.baselining and family in DATED_LOOK_FAMILIES and self.baseline_at is not None:
            oldest = start[1] if start is not None else aware(self.baseline_at).astimezone(timezone.utc).date()
            self.source.params["stop_before"] = (oldest - timedelta(days=1)).isoformat()
            self.dated_look = True
        elif family not in PATIENT_FAMILIES:
            return
        elif wide and not self.full_listing:
            self.source.params["stop_before"] = (self.now.astimezone(timezone.utc).date()
                                                 - timedelta(days=RESCREEN_DAYS)).isoformat()
            self.short_rescreen = True
        elif not wide:
            self.source.params["newest_only"] = True

    async def _handle_listing(self, res: ListResult, seen: set[str], pending: set[str]) -> CheckOutcome:
        c, repo, now = self.company, self.repo, self.now
        listings = list({item.job_id: item for item in res.jobs}.values())
        unseen = [item for item in listings if item.job_id not in seen]
        held, base = False, 0
        candidates: list[JobListing] = []
        # Unseen jobs that are exempt from the baseline rule (posted since the show_posted_since cutoff, or
        # shortly before the company's first look): screened like new jobs even when they predate the baseline
        # or the company is still baselining.
        eligible_unseen = [item for item in unseen if self._exempt(item)]
        if not self.baselining:
            fresh = [item for item in unseen if not self._is_old(item)]
            base = repo.count_open_seen(c.id)
            undated = sum(1 for item in fresh if item.posted_at is None)
            if undated > max(SURGE_MIN, SURGE_SHARE * base):
                held = True
                log.warning("%s: surge held, %d undated new jobs against %d known open", c.name, undated, base)
            else:
                candidates = fresh + [item for item in listings if item.job_id in pending and item.job_id in seen]
                # Marked as shown under an exemption (never hidden later as "old"): what predates the baseline
                # and is exempt, plus rescreen requests posted since the show_posted_since cutoff (the backfill
                # also queues ids a long baseline recorded after it had started).
                since = self.repo.show_posted_since
                self.backfill_ids = {
                    item.job_id for item in candidates
                    if (self._is_old_by_baseline(item) and self._exempt(item))
                    or (item.job_id in pending and posted_on_or_after(item.posted_at, since))}
        else:
            # Baselining: nothing is shown except the exempt jobs (new ids, plus the company's own
            # never-screened seen ids from an earlier silent baseline pass, held in `pending` above).
            candidates = eligible_unseen + [item for item in listings if item.job_id in pending and item.job_id in seen]
            self.backfill_ids = {item.job_id for item in candidates}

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
            if (not (listing.job_id in pending and listing.job_id in seen) or listing.job_id in self.backfill_ids
                    or listing.job_id in self.title_ids):
                new_jobs += 1      # backfilled and AI-sorted jobs count as new: they appear in the feed like one
                matches += int(shown)

        group_keys = {i.job_id: group_key(c.name, i) for i in (candidates if self.baselining else unseen)}
        to_record = [item for item in listings if item.job_id not in failed_ids]
        not_old = {item.job_id for item in candidates if item.job_id in self.backfill_ids and item.job_id not in seen}
        repo.record_seen(c.id, to_record, now, baseline=self.baselining or held, group_keys=group_keys,
                         not_old_ids=not_old)
        if not c.is_delayed_source and any(item.extra.get("delayed_source") for item in listings):
            repo.set_delayed_source(c.id, True, now)
        repo.mark_screened(c.id, screened)
        if self.for_ai:
            repo.queue_titles([row for row in self.for_ai if row[2] not in failed_ids], now)
        listed_ids = {item.job_id for item in listings}
        if res.complete or self.short_rescreen:
            rescreened |= {j for j in pending if j not in listed_ids}   # gone from the source: nothing to screen
        elif self.title_look:
            rescreened |= {j for j in self.title_ids if j not in listed_ids}   # gone, or too far down by now
        if rescreened:
            clear_rescreen(repo, c.id, rescreened, now)
            clear_rescreen(repo, c.id, rescreened, now, TITLE_RESCREEN_KEY)

        if res.complete:
            repo.apply_closure(c.id, listed_ids, now, complete=True)
            repo.mark_swept(c.id, now)
            # An empty answer from a source that reports jobs is a glitch: do not go live on it.
            if self.baselining and (listings or not res.total_reported):
                repo.complete_baseline(c.id, now)
        elif self.full_listing and listings:
            # The whole list was asked for and the source stopped short of it: its reader's page cap (a board of
            # 18,000 postings), or a count that never adds up. The next attempt would end the same way, so this
            # counts as the day's sweep (nothing is closed on it), and a first look ends once such a pass turns
            # up next to nothing unseen: the reader has reached as far as it can. Without this the company stays
            # in its first look forever and its whole list is read again in every cycle.
            repo.mark_swept(c.id, now)
            if self.baselining and (self.dated_look or len(unseen) <= max(FIRST_LOOK_SLACK, len(listings) // 50)):
                log.info("%s: first look ends on a partial list (%d postings read, %s reported, %d unseen)",
                         c.name, len(listings), res.total_reported, len(unseen))
                repo.complete_baseline(c.id, now)
        open_seen = res.total_reported if res.total_reported is not None else (len(listings) if res.complete else None)
        validators = _validators(res) if (res.complete or not (self.baselining or self.full_listing)) else None
        if held:
            reason = f"held surge: {len(unseen)} new jobs against {base} known open; recorded without showing"
            repo.set_company_status(c.id, STATUS_NEEDS_REVIEW, reason, now)
        repo.record_attempt_success(c.id, now, open_jobs_seen=open_seen, state=validators, keep_status=held)
        return CheckOutcome(c.id, "held" if held else "ok", listed=len(listings), new_jobs=new_jobs,
                            matches=matches, complete=res.complete)

    def _is_old_by_baseline(self, listing: JobListing) -> bool:
        return bool(listing.posted_at and self.baseline_at and aware(listing.posted_at) < aware(self.baseline_at))

    def _exempt(self, listing: JobListing) -> bool:
        """Counts as new although it was already there at the company's first look: posted on or after the
        show_posted_since day, or no more than the first-look window before that first look."""
        return (posted_on_or_after(listing.posted_at, self.repo.show_posted_since)
                or recent_at_first_look(listing.posted_at, self.baseline_at, self.repo.first_look_window))

    def _is_old(self, listing: JobListing) -> bool:
        """Posted before the company's baseline = old, unless one of the two exemptions applies."""
        return self._is_old_by_baseline(listing) and not self._exempt(listing)

    def _baseline_for(self, listing: JobListing) -> datetime | None:
        return effective_baseline(self.baseline_at, listing.posted_at, self.repo.show_posted_since,
                                  self.repo.first_look_window)

    # -- one new job

    async def _screen(self, listing: JobListing) -> tuple[bool, str, bool]:
        """Title, location, then details and rules. Returns (title matched, last stage, shown).
        Jobs that fail the title or are all outside the US are not stored; every other one is stored so a
        settings change can bring it back without another fetch."""
        c = self.company
        first = decide(listing, None, self.settings, self._baseline_for(listing))
        if not first.show and first.stage == "title":
            core = ai_candidate(listing.title, self.settings) if self.repo.title_ai else None
            if core and judge_location(listing.locations, listing.countries, listing.workplace,
                                       self.settings).status == "non_us":
                core = None    # outside the US: hidden whatever the title turns out to be, so not worth asking
            if core:       # no phrase matched and no stored answer: the AI sorts this title (once)
                self.for_ai.append((core, c.id, listing.job_id, listing.title))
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
        decision = decide(refined, facts, self.settings, self._baseline_for(refined))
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
        job.backfilled = listing.job_id in self.backfill_ids
        self.repo.insert_or_update_job(job, self.now)

    # -- failures

    def _failed(self, exc: Exception, *, internal: bool = False) -> CheckOutcome:
        c, repo, now = self.company, self.repo, self.now
        if c.ats_type in PATIENT_FAMILIES and lane_paused(exc):
            # Nothing was asked: the shared lane stands still because another company drew "too many requests".
            # Not this company's failure, so nothing is counted; it is simply more overdue at the next check.
            return CheckOutcome(c.id, "postponed", error=str(exc))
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


def _read_further(seen: set[str]) -> Callable[[str], bool]:
    """An is_seen for a paged list that does not stop at the first page of known jobs: an adapter stops at a page
    whose ids are all known, and asks for them in turn until one is not, so each False is one page more."""
    pages_left = TITLE_LOOK_PAGES

    def is_seen(job_id: str) -> bool:
        nonlocal pages_left
        if pages_left > 0:
            pages_left -= 1
            return False
        return job_id in seen

    return is_seen


def _validators(res: ListResult) -> ConditionalState | None:
    """The HTTP validators to store, or None to keep the stored ones."""
    state = res.state
    return state if (state.etag or state.last_modified) else None
