"""Work done with the time a cycle has left (PLAN.md sections 8 and 9), in this order:

1. finish detail fetches that did not complete when a job was found,
2. the once-daily quiet re-probe of blocked companies,
3. continue silent baselines of paged sources,
4. closure sweeps of paged sources (a full listing about once a day per company),
5. liveness checks of jobs in the feed from paged sources (about every 6 hours; the optional adapter hook
   check_open, else a details request: 404/410 means gone),
6. the retention purge of long-closed jobs.

Every step stops starting new work as soon as ctx.can_start() turns False.
"""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Generic, TypeVar

from jobportal.adapters.base import Adapter
from jobportal.errors import BlockedError, FetchError, NetworkError, ParseError, RateLimitedError, ServerError
from jobportal.fetch.types import Fetcher
from jobportal.models import STATUS_NEEDS_REVIEW, STATUS_WORKING, JobListing, Source
from jobportal.pipeline.company_check import (
    PATIENT_FAMILIES,
    AIQueueLike,
    CheckOutcome,
    adapter_for,
    assign_ai_state,
    aware,
    check_company,
    effective_baseline,
    extract_job_facts,
    fetch_text,
    robots_unavailable,
)
from jobportal.pipeline.decision import decide
from jobportal.pipeline.grouping import group_key
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.store import CompanyRow, JobRow, JobUpsert, Repository, utcnow
from jobportal.store.db import parse_ts, ts

log = logging.getLogger(__name__)

T = TypeVar("T")
R = TypeVar("R")

BASELINES_PER_CYCLE = 40     # only a cap: ctx.can_start() ends the step at the soft deadline anyway
SWEEPS_PER_CYCLE = 10        # about 100 cycles a day: a few hundred paged companies are each swept daily
REPROBES_PER_CYCLE = 25
PATIENT_REPROBES_PER_CYCLE = 8       # ... of which on the slow lane of Workday: the steps after this one wait for them
LIVENESS_BATCH = 500
DETAILS_BATCH = 500
MAX_DETAIL_FAILURES = 3      # after this many failed reads a job's page is not asked again (jobs.detail_failures)
# Hiring systems with one slow lane for all their companies (Workday): full listings are long there, so they come
# less often and one at a time (see _pools).
PATIENT_SWEEPS_PER_CYCLE = 2
PATIENT_SWEEP_EVERY = timedelta(hours=72)
PATIENT_LIVENESS_EVERY = timedelta(hours=24)
PURGE_EVERY = timedelta(hours=20)
PURGE_KEY = "last_purge_at"
# Raise this when classify.rules finds years of experience it did not find before: the stored descriptions that show
# none are then read once more (no request to any site), a part in each cycle.
EXPERIENCE_VERSION = 2       # 2: forms ("Years of Experience:" / "5"), "YOE", more headings, preferred figures
EXPERIENCE_KEY = "experience_reread"
REREAD_PER_CYCLE = 2000
REREAD_CHUNK = 25

_GONE_ONCE: set[int] = set()            # jobs.id closed once because their own page answered "gone" (this process only)


class WorkPool(Generic[T, R]):
    """Runs fn over items with bounded concurrency. Stops taking items when can_start() is False.
    Items not started, and items interrupted by cancellation, are reported in `leftover`."""

    def __init__(self, items: Sequence[T], fn: Callable[[T], Awaitable[R]], *, concurrency: int,
                 can_start: Callable[[], bool]) -> None:
        self._queue: deque[T] = deque(items)
        self._fn, self._can_start = fn, can_start
        self._concurrency = max(1, concurrency)
        self._active: dict[int, T] = {}
        self.results: list[R] = []
        self.interrupted: list[T] = []
        self.errors = 0

    @property
    def leftover(self) -> list[T]:
        return [*self._queue, *self.interrupted]

    async def _worker(self) -> None:
        while self._queue and self._can_start():
            item = self._queue.popleft()
            self._active[id(item)] = item
            try:
                self.results.append(await self._fn(item))
            except asyncio.CancelledError:
                self.interrupted.append(item)
                raise
            except Exception:
                self.errors += 1
                log.exception("work item failed")
            finally:
                self._active.pop(id(item), None)

    async def run(self, give_up_after: float | None = None) -> None:
        """Wait for the workers; after give_up_after seconds cancel whatever is still running."""
        workers = [asyncio.create_task(self._worker()) for _ in range(min(self._concurrency, len(self._queue)))]
        if not workers:
            return
        try:
            await asyncio.wait(workers, timeout=give_up_after)
        finally:
            for task in workers:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*workers, return_exceptions=True)


def _pools(ctx: BackgroundContext, items: Sequence[T], fn: Callable[[T], Awaitable[R]],
           patient: Callable[[T], bool]) -> list[WorkPool[T, R]]:
    """Two pools to run side by side: the usual one, and one with a single worker for companies that all share one
    slow lane. In one pool those would soon hold every worker, each waiting for the same lane."""
    slow = [item for item in items if patient(item)]
    quick = [item for item in items if not patient(item)]
    return [WorkPool(quick, fn, concurrency=ctx.concurrency, can_start=ctx.can_start),
            WorkPool(slow, fn, concurrency=1, can_start=ctx.can_start)]


async def _run_pools(pools: Sequence[WorkPool[T, R]]) -> None:
    await asyncio.gather(*(pool.run() for pool in pools))


@dataclass
class BackgroundStats:
    companies_checked: int = 0
    new_jobs: int = 0
    matches: int = 0
    errors: int = 0
    details_done: int = 0
    liveness_checked: int = 0
    closed: int = 0
    purged: dict[str, int] = field(default_factory=dict)
    steps: list[str] = field(default_factory=list)

    def add(self, outcomes: Sequence[CheckOutcome]) -> None:
        outcomes = [o for o in outcomes if o.status != "postponed"]      # nothing was asked
        self.companies_checked += len(outcomes)
        self.new_jobs += sum(o.new_jobs for o in outcomes)
        self.matches += sum(o.matches for o in outcomes)
        self.errors += sum(1 for o in outcomes if not o.ok)


@dataclass
class BackgroundContext:
    repo: Repository
    fetcher: Fetcher
    settings: FilterSettings
    ai_queue: AIQueueLike | None
    retention_days: int
    can_start: Callable[[], bool]
    adapters: dict[str, Adapter | None] = field(default_factory=dict)
    concurrency: int = 8
    stats: BackgroundStats = field(default_factory=BackgroundStats)

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_queue is not None and self.ai_queue.enabled)

    def adapter(self, family: str) -> Adapter | None:
        return adapter_for(family, self.adapters)


async def run_background(ctx: BackgroundContext) -> BackgroundStats:
    steps: tuple[tuple[str, Callable[[BackgroundContext], Awaitable[None]]], ...] = (
        ("detect", detect_missing_ats),
        ("details", process_details_backlog),
        ("reprobe", reprobe_blocked),        # early: as the last step it was not reached for days after a break
        ("baselines", continue_baselines),
        ("sweeps", run_sweeps),
        ("liveness", check_liveness),
    )
    for name, step in steps:
        if not ctx.can_start():
            break
        try:
            await step(ctx)
            ctx.stats.steps.append(name)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("background step %s failed", name)
    if ctx.can_start():
        try:
            purge_closed(ctx)
        except Exception:
            log.exception("retention purge failed")
    return ctx.stats


# --------------------------------------------------------------------------- experience, after an update

async def reread_experience(repo: Repository, ai_queue: AIQueueLike | None, can_start: Callable[[], bool]) -> None:
    """Once per EXPERIENCE_VERSION: jobs in the feed that show no experience are read again from their stored
    description, newest first. Called at the start of a cycle (local work, no request). Where it stopped is kept in
    the settings table, so a restart goes on from there."""
    state = repo.get_setting(EXPERIENCE_KEY, {}) or {}
    if state.get("version") != EXPERIENCE_VERSION:
        state = {"version": EXPERIENCE_VERSION, "before": None, "finished": False}
    if state.get("finished"):
        return
    ai_enabled = bool(ai_queue is not None and ai_queue.enabled)
    settings = repo.get_filter_settings()
    read = found = asked = hidden = 0
    while can_start() and read < REREAD_PER_CYCLE:
        jobs = repo.jobs_without_years(REREAD_CHUNK, state["before"])
        now = utcnow()
        with repo.transaction():
            for job in jobs:
                try:
                    result = _reread_job(repo, job, settings, ai_enabled, now)
                except Exception:       # one odd description must not stop the others, now or in the next cycle
                    log.exception("reading the experience of job %s again failed", job.id)
                    continue
                found += result in ("found", "hidden")
                asked += result == "asked"
                hidden += result == "hidden"
            state = {**state, "before": jobs[-1].id if jobs else state["before"], "finished": not jobs}
            repo.set_setting(EXPERIENCE_KEY, state, now)
        if not jobs:
            break
        read += len(jobs)
        await asyncio.sleep(0)          # the dashboard and the workers get their turn
    if read:
        log.info("experience: %d stored descriptions read again, %d now have a figure (%d of them outside the "
                 "wanted range), %d left to the AI", read, found, hidden, asked)
    if asked and ai_queue is not None:
        ai_queue.notify()


def _reread_job(repo: Repository, job: JobRow, settings: FilterSettings, ai_enabled: bool, now: datetime) -> str:
    """"found", "hidden" (found, and outside the wanted range), "asked" (waits for the AI) or "" (nothing new)."""
    from jobportal.classify.rules import read_years, take_years

    facts = job.facts
    if facts is None or not job.description:
        return ""
    years = read_years(job.description)
    unsure = "min_years" in years.unsure
    if years.min_years is None and (not unsure or "min_years" in facts.unsure):
        return ""                       # still nothing, or the AI was asked about it before
    take_years(facts, years)
    baseline = effective_baseline(job.company_baseline_at, job.posted_at, repo.show_posted_since,
                                  repo.first_look_window)
    decision = decide(job.to_listing(), facts, settings, baseline)
    waits = False
    if unsure:
        waits = assign_ai_state(facts, decision, ai_enabled)
    else:
        facts.ai_state = job.ai_state
    repo.set_job_facts(job.id, facts, now, ai_state=facts.ai_state)
    repo.set_job_decision(job.id, decision, now)
    if years.min_years is None:
        return "asked" if waits else ""
    return "found" if decision.show else "hidden"


# --------------------------------------------------------------------------- company checks in the background

async def _check_many(ctx: BackgroundContext, rows: Sequence[CompanyRow], *, full_listing: bool) -> list[CheckOutcome]:
    async def one(row: CompanyRow) -> CheckOutcome:
        return await check_company(row, ctx.adapter(row.ats_type), ctx.fetcher, ctx.repo,
                                   ctx.repo.get_filter_settings(), utcnow(), ctx.ai_queue,
                                   full_listing=full_listing)

    pools = _pools(ctx, rows, one, lambda row: row.ats_type in PATIENT_FAMILIES)
    try:
        await _run_pools(pools)
    finally:
        for pool in pools:
            ctx.stats.add(pool.results)
            ctx.stats.errors += pool.errors
    return [outcome for pool in pools for outcome in pool.results]


def _paged(ctx: BackgroundContext, row: CompanyRow) -> bool:
    adapter = ctx.adapter(row.ats_type)
    return adapter is not None and not adapter.whole_list


async def continue_baselines(ctx: BackgroundContext) -> None:
    """Paged sources get their whole baseline listing here, not in the main pass (it can be dozens of pages).
    A baseline that did not finish (deadline, page cap, error) is started again from page one: no adapter
    supports a resume offset in Source.params, so none is passed. A source whose listing is larger than its
    adapter's page cap therefore stays in baselining; the Health page shows it as "baselining".
    Workday companies are not among these: the cycle does their (short) first looks itself."""
    now = utcnow()
    rows = [r for r in ctx.repo.baselining_companies()
            if r.ats_type not in PATIENT_FAMILIES and _paged(ctx, r) and (r.cooloff_until is None or r.cooloff_until <= now)]
    await _check_many(ctx, rows[:BASELINES_PER_CYCLE], full_listing=True)


async def run_sweeps(ctx: BackgroundContext) -> None:
    """Full listing of paged sources about once a day, spread over the cycles of the day; Workday boards, which take
    longer than the rest together, every third day. A board too large to be listed in full (Adapter.list_cap) is
    left out: its sweep could close nothing. A sweep is recorded before it starts, so one that is cut off or
    refused is not started again in the very next cycle."""
    now = utcnow()

    def listable(row: CompanyRow) -> bool:
        adapter = ctx.adapter(row.ats_type)
        cap = adapter.list_cap if adapter is not None else None
        return cap is None or (row.open_jobs_seen or 0) < cap

    due = [r for r in ctx.repo.companies_due_sweep(now)
           if _paged(ctx, r) and listable(r) and (r.cooloff_until is None or r.cooloff_until <= now)]
    rows = [r for r in due if r.ats_type not in PATIENT_FAMILIES][:SWEEPS_PER_CYCLE]
    patient = [r for r in due if r.ats_type in PATIENT_FAMILIES
               and (r.last_sweep_at is None or r.last_sweep_at <= now - PATIENT_SWEEP_EVERY)][:PATIENT_SWEEPS_PER_CYCLE]
    for row in [*rows, *patient]:
        ctx.repo.mark_swept(row.id, now)
    await _check_many(ctx, [*rows, *patient], full_listing=True)


DETECTIONS_PER_CYCLE = 50


async def detect_missing_ats(ctx: BackgroundContext) -> None:
    """Rows added to the CSV without an ats_type: recognise the ATS from the careers or website URL (a URL
    fingerprint, no network), store it, and record the evidence. Rows that are not recognised are retried
    weekly and stay needs_review ("ATS not detected yet")."""
    from jobportal.adapters import detect_family
    now = utcnow()
    for row in ctx.repo.companies_needing_detection(now, limit=DETECTIONS_PER_CYCLE):
        ctx.repo.mark_probed(row.id, now)
        for url in (row.careers_url, row.website):
            found = detect_family(url) if url else None
            if found is None:
                continue
            family, ats_id = found
            ctx.repo.set_company_ats(row.id, family, ats_id, now, status=STATUS_WORKING, status_reason="")
            ctx.repo.add_evidence(row.id, now, page_url=url, ats_type=family, ats_id=ats_id, outcome="detected")
            break
        else:
            ctx.repo.add_evidence(row.id, now, page_url=row.careers_url or row.website, outcome="not_detected",
                                  probe_reason="no known ATS in the URL; set ats_type in companies.csv")


async def reprobe_blocked(ctx: BackgroundContext) -> None:
    """One quiet attempt per day for each blocked company. A success returns it to working."""
    now = utcnow()
    due = ctx.repo.reprobe_candidates(now)
    slow = [row for row in due if row.ats_type in PATIENT_FAMILIES][:PATIENT_REPROBES_PER_CYCLE]
    quick = [row for row in due if row.ats_type not in PATIENT_FAMILIES][:REPROBES_PER_CYCLE - len(slow)]
    rows = [*quick, *slow]
    for row in rows:
        ctx.repo.mark_probed(row.id, now)
    for outcome in await _check_many(ctx, rows, full_listing=False):
        if outcome.status == "postponed":      # the site was not asked: its attempt of the day is still open
            ctx.repo.mark_probed(outcome.company_id, now - timedelta(hours=23))


# --------------------------------------------------------------------------- jobs

async def process_details_backlog(ctx: BackgroundContext) -> None:
    """Fetch descriptions for shown jobs that have none yet, read them, and decide again."""
    by_company: dict[int, list[JobRow]] = {}
    patient: set[int] = set()
    for job in ctx.repo.jobs_awaiting_details(limit=DETAILS_BATCH, max_failures=MAX_DETAIL_FAILURES):
        by_company.setdefault(job.company_id, []).append(job)
        if job.company_ats_type in PATIENT_FAMILIES:
            patient.add(job.company_id)

    async def one(company_id: int) -> int:
        return await _details_for_company(ctx, company_id, by_company[company_id])

    pools = _pools(ctx, list(by_company), one, patient.__contains__)
    try:
        await _run_pools(pools)
    finally:
        for pool in pools:
            ctx.stats.details_done += sum(pool.results)
            ctx.stats.errors += pool.errors


async def _details_for_company(ctx: BackgroundContext, company_id: int, jobs: list[JobRow]) -> int:
    company = ctx.repo.get_company(company_id)
    adapter = ctx.adapter(company.ats_type) if company else None
    if company is None or adapter is None or company.status not in (STATUS_WORKING, STATUS_NEEDS_REVIEW):
        # Not the job's fault (blocked, unsupported, removed): skip without counting a failure.
        return 0
    source, done = company.to_source(), 0
    for job in jobs:
        if not ctx.can_start():
            break
        # The stored row carries url, locations and the adapter's extra, so this works after a restart.
        fetched = await fetch_text(adapter, ctx.fetcher, source, job.to_listing())
        if fetched.transient:
            break
        if fetched.gone:
            if job.id in _GONE_ONCE:
                # Closed for this before, and the company's list brought it straight back: the list is right and
                # the page address is not. Closing again would only reopen it at the next check, for ever.
                ctx.repo.count_detail_failure(job.id, MAX_DETAIL_FAILURES)
                continue
            _GONE_ONCE.add(job.id)
            ctx.stats.closed += ctx.repo.close_jobs(company_id, [job.job_id], utcnow())
            continue
        if fetched.text is None:
            ctx.repo.count_detail_failure(job.id)
            continue
        refined, text = fetched.listing, fetched.text
        facts = extract_job_facts(refined, text)
        baseline = effective_baseline(job.company_baseline_at, refined.posted_at, ctx.repo.show_posted_since,
                                      ctx.repo.first_look_window)
        decision = decide(refined, facts, ctx.repo.get_filter_settings(), baseline)
        wants_ai = assign_ai_state(facts, decision, ctx.ai_enabled)
        keyed = replace(refined, description=text)
        upsert = JobUpsert.from_pipeline(company_id, refined, decision, group_key(company.name, keyed),
                                         adapter.family, facts, text)
        if (baseline is None and job.company_baseline_at is not None and refined.posted_at is not None
                and aware(refined.posted_at) < aware(job.company_baseline_at)):
            # The details gave a date before the company's first look and an exemption applied (show_posted_since
            # or the first-look window): mark the job so no later re-check hides it as "old".
            upsert.backfilled = True
        now = utcnow()
        with ctx.repo.transaction():
            pk = ctx.repo.insert_or_update_job(upsert, now)
            ctx.repo.mark_jobs_checked([pk], now)
        done += 1
        if wants_ai and ctx.ai_queue is not None:
            ctx.ai_queue.notify()
    return done


async def probe_open(adapter: Adapter, fetcher: Fetcher, source: Source, listing: JobListing) -> bool | None:
    """Is the posting still there? True/False, or None when the answer is inconclusive.

    Uses the adapter's optional hook check_open(fetcher, source, listing) when it has one (no adapter does
    today). Otherwise asks for the posting's details: success means alive, HTTP 404/410 means gone, anything
    else (parse trouble, no detail support) is inconclusive and never closes a job."""
    hook = getattr(adapter, "check_open", None)
    if hook is not None:
        return await hook(fetcher, source, listing)
    try:
        await adapter.get_details(fetcher, source, replace(listing, description=None))
    except BlockedError as exc:
        if robots_unavailable(exc):
            raise ServerError(exc.reason, url=exc.url) from exc
        return None
    except FetchError as exc:
        if exc.status in (404, 410):
            return False
        raise
    except (ParseError, NotImplementedError):
        return None
    return True


async def check_liveness(ctx: BackgroundContext) -> None:
    """Re-check the own page of shown jobs from paged sources; gone means closed. Whole-list sources are
    skipped: every cycle's complete listing already closes their jobs."""
    now = utcnow()
    due = ctx.repo.jobs_due_liveness(now, slow_family="workday", slow_older_than=PATIENT_LIVENESS_EVERY,
                                     limit=LIVENESS_BATCH)
    skipped: list[int] = []
    by_company: dict[int, list[JobRow]] = {}
    companies: dict[int, CompanyRow | None] = {}
    for job in due:
        if job.company_id not in companies:
            companies[job.company_id] = ctx.repo.get_company(job.company_id)
        company = companies[job.company_id]
        adapter = ctx.adapter(company.ats_type) if company else None
        if adapter is None or adapter.whole_list or company is None or company.status == "blocked":
            skipped.append(job.id)   # recorded so these jobs do not crowd out the checkable ones next time
        else:
            by_company.setdefault(job.company_id, []).append(job)
    if skipped:
        ctx.repo.mark_jobs_checked(skipped, now)

    async def one(company_id: int) -> int:
        company = companies[company_id]
        assert company is not None
        return await _liveness_for_company(ctx, company, by_company[company_id])

    def patient(company_id: int) -> bool:
        company = companies[company_id]
        return company is not None and company.ats_type in PATIENT_FAMILIES

    pools = _pools(ctx, list(by_company), one, patient)
    try:
        await _run_pools(pools)
    finally:
        for pool in pools:
            ctx.stats.closed += sum(pool.results)
            ctx.stats.errors += pool.errors


async def _liveness_for_company(ctx: BackgroundContext, company: CompanyRow, jobs: list[JobRow]) -> int:
    adapter = ctx.adapter(company.ats_type)
    if adapter is None:
        return 0
    source, closed = company.to_source(), 0
    for job in jobs:
        if not ctx.can_start():
            break
        try:
            alive = await probe_open(adapter, ctx.fetcher, source, job.to_listing())
        except (RateLimitedError, ServerError, NetworkError):
            break
        except (FetchError, ParseError, NotImplementedError) as exc:
            log.info("%s: liveness check of %s failed: %s", company.name, job.job_id, getattr(exc, "reason", exc))
            continue
        now = utcnow()
        if alive is False:
            closed += ctx.repo.close_jobs(company.id, [job.job_id], now)
        ctx.repo.mark_jobs_checked([job.id], now)
        ctx.stats.liveness_checked += 1
    return closed


def purge_closed(ctx: BackgroundContext) -> None:
    """Delete jobs closed for longer than the retention period, at most about once a day."""
    now = utcnow()
    last = parse_ts(ctx.repo.get_setting(PURGE_KEY))
    if last is not None and now - last < PURGE_EVERY:
        return
    ctx.stats.purged = ctx.repo.purge_closed_older_than(ctx.retention_days, now)
    ctx.repo.set_setting(PURGE_KEY, ts(now), now)
    log.info("retention purge: %s", ctx.stats.purged)
