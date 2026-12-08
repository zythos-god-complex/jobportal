"""Work done with the time a cycle has left (PLAN.md sections 8 and 9), in this order:

1. finish detail fetches that did not complete when a job was found,
2. continue silent baselines of paged sources,
3. closure sweeps of paged sources (a full listing about once a day per company),
4. liveness checks of jobs in the feed from paged sources (about every 6 hours; the optional adapter hook
   check_open, else a details request: 404/410 means gone),
5. the once-daily quiet re-probe of blocked companies,
6. the retention purge of long-closed jobs.

Every step stops starting new work as soon as ctx.can_start() turns False.
"""
from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Generic, TypeVar

from jobportal.adapters.base import Adapter
from jobportal.errors import BlockedError, FetchError, NetworkError, ParseError, RateLimitedError, ServerError
from jobportal.fetch.types import Fetcher
from jobportal.models import STATUS_NEEDS_REVIEW, STATUS_WORKING, JobListing, Source
from jobportal.pipeline.company_check import (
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
LIVENESS_BATCH = 500
DETAILS_BATCH = 500
MAX_DETAIL_FAILURES = 3
PURGE_EVERY = timedelta(hours=20)
PURGE_KEY = "last_purge_at"

_DETAIL_FAILURES: dict[int, int] = {}   # jobs.id -> failed background detail fetches (this process only)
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
        ("baselines", continue_baselines),
        ("sweeps", run_sweeps),
        ("liveness", check_liveness),
        ("reprobe", reprobe_blocked),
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


# --------------------------------------------------------------------------- company checks in the background

async def _check_many(ctx: BackgroundContext, rows: Sequence[CompanyRow], *, full_listing: bool) -> None:
    async def one(row: CompanyRow) -> CheckOutcome:
        return await check_company(row, ctx.adapter(row.ats_type), ctx.fetcher, ctx.repo,
                                   ctx.repo.get_filter_settings(), utcnow(), ctx.ai_queue,
                                   full_listing=full_listing)

    pool: WorkPool[CompanyRow, CheckOutcome] = WorkPool(rows, one, concurrency=ctx.concurrency, can_start=ctx.can_start)
    try:
        await pool.run()
    finally:
        ctx.stats.add(pool.results)
        ctx.stats.errors += pool.errors


def _paged(ctx: BackgroundContext, row: CompanyRow) -> bool:
    adapter = ctx.adapter(row.ats_type)
    return adapter is not None and not adapter.whole_list


async def continue_baselines(ctx: BackgroundContext) -> None:
    """Paged sources get their whole baseline listing here, not in the main pass (it can be dozens of pages).
    A baseline that did not finish (deadline, page cap, error) is started again from page one: no adapter
    supports a resume offset in Source.params, so none is passed. A source whose listing is larger than its
    adapter's page cap therefore stays in baselining; the Health page shows it as "baselining"."""
    now = utcnow()
    rows = [r for r in ctx.repo.baselining_companies()
            if _paged(ctx, r) and (r.cooloff_until is None or r.cooloff_until <= now)]
    await _check_many(ctx, rows[:BASELINES_PER_CYCLE], full_listing=True)


async def run_sweeps(ctx: BackgroundContext) -> None:
    """Full listing of paged sources about once a day, spread over the cycles of the day."""
    now = utcnow()
    due = [r for r in ctx.repo.companies_due_sweep(now)
           if _paged(ctx, r) and (r.cooloff_until is None or r.cooloff_until <= now)]
    await _check_many(ctx, due[:SWEEPS_PER_CYCLE], full_listing=True)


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
    rows = ctx.repo.reprobe_candidates(now)[:REPROBES_PER_CYCLE]
    for row in rows:
        ctx.repo.mark_probed(row.id, now)
    await _check_many(ctx, rows, full_listing=False)


# --------------------------------------------------------------------------- jobs

def _fail(job: JobRow) -> None:
    _DETAIL_FAILURES[job.id] = _DETAIL_FAILURES.get(job.id, 0) + 1


async def process_details_backlog(ctx: BackgroundContext) -> None:
    """Fetch descriptions for shown jobs that have none yet, read them, and decide again."""
    by_company: dict[int, list[JobRow]] = {}
    abandoned = [pk for pk, n in _DETAIL_FAILURES.items() if n >= MAX_DETAIL_FAILURES]
    for job in ctx.repo.jobs_awaiting_details(limit=DETAILS_BATCH, exclude_ids=abandoned):
        if _DETAIL_FAILURES.get(job.id, 0) < MAX_DETAIL_FAILURES:
            by_company.setdefault(job.company_id, []).append(job)

    async def one(company_id: int) -> int:
        return await _details_for_company(ctx, company_id, by_company[company_id])

    pool: WorkPool[int, int] = WorkPool(list(by_company), one, concurrency=ctx.concurrency, can_start=ctx.can_start)
    try:
        await pool.run()
    finally:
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
                _DETAIL_FAILURES[job.id] = MAX_DETAIL_FAILURES
                continue
            _GONE_ONCE.add(job.id)
            ctx.stats.closed += ctx.repo.close_jobs(company_id, [job.job_id], utcnow())
            continue
        if fetched.text is None:
            _fail(job)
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
    due = ctx.repo.jobs_due_liveness(now, limit=LIVENESS_BATCH)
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

    pool: WorkPool[int, int] = WorkPool(list(by_company), one, concurrency=ctx.concurrency, can_start=ctx.can_start)
    try:
        await pool.run()
    finally:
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
