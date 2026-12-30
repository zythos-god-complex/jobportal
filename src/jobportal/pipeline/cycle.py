"""The 15-minute fetch cycle (PLAN.md section 8) and the instant re-check after a settings change (section 10).

Timeline of one cycle, measured from its start:
  * every due company of the owner's own lists is checked through a worker pool (carried-over companies
    first, then oldest success); companies that share one hosted API (Greenhouse, Ashby, Lever) are mixed
    into the queue at that host's own pace (see plan_queue);
  * when that queue is drained, the boards known only from the public directories start in a pool of their
    own. They take turns when a host has more of them than fit in a cycle, and they run alongside the next
    step instead of delaying it;
  * Workday companies have a pool of their own from the start (PATIENT_FAMILIES): all of them share one slow
    lane, so they take turns (_turn_score) and never hold up anybody else;
  * when the first queue is drained and less than the soft deadline (10 min) has passed, background work
    runs with the time that is left (pipeline.background);
  * at the hard deadline (13 min) no new company is started; companies not finished, plus those never
    started, are stored as carried_over and lead the next cycle. In-flight work gets a short grace period.

Adapters cannot resume: none of them reads a resume offset from Source.params, so a baseline or sweep that
does not finish is simply started again from page one next time (nothing is closed or promoted to live on an
incomplete listing). Background work carries over implicitly: every step selects its work from the database
(oldest first), so what was not reached leads the next cycle's background pass.
"""
from __future__ import annotations

import asyncio
import logging
import math
import time
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from jobportal.config import AppConfig, active_show_since
from jobportal.fetch.client import PoliteFetcher
from jobportal.fetch.limiter import DEFAULT_INTERVAL, DEFAULT_PROFILES, JITTER
from jobportal.fetch.types import Fetcher
from jobportal.pipeline.ai_worker import AIQueue, AIWorker, build_ai
from jobportal.pipeline.background import BackgroundContext, WorkPool, reread_experience, run_background
from jobportal.pipeline.company_check import (
    PATIENT_FAMILIES,
    TITLE_RESCREEN_KEY,
    AIQueueLike,
    CheckOutcome,
    adapter_for,
    add_rescreen,
    check_company,
    effective_baseline,
    queue_backfill,
)
from jobportal.pipeline.decision import Decision, decide
from jobportal.pipeline.finder import SourceFinder
from jobportal.pipeline.logos import LogoWorker
from jobportal.pipeline.reports import write_coverage_csv
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.pipeline.title_worker import TitleWorker
from jobportal.pipeline.titles import ai_candidate, match_role, set_title_verdicts
from jobportal.pipeline.zytheq import ZytheqWorker, inbox_from_env
from jobportal.registry.loader import RegistryLoader
from jobportal.store import CompanyRow, Database, JobRow, Repository, utcnow
from jobportal.store.db import ts

log = logging.getLogger(__name__)

LAST_FINISHED_KEY = "last_run_finished_at"   # settings key the dashboard polls (ISO UTC string)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_RUN_LOCK = asyncio.Lock()                   # process-wide: runs never overlap
_last_finished_at: datetime | None = None


def is_cycle_running() -> bool:
    return _RUN_LOCK.locked()


def last_finished_at() -> datetime | None:
    """In-memory copy of the "last_run_finished_at" marker (None until a cycle finished in this process)."""
    return _last_finished_at


class CycleApp(Protocol):
    """What run_cycle needs from the application object (AppRuntime provides it)."""
    config: AppConfig
    repo: Repository
    fetcher: Fetcher
    registry: RegistryLoader
    ai_queue: AIQueueLike | None


@dataclass
class CycleResult:
    run_id: int
    started_at: datetime
    finished_at: datetime | None = None
    duration_s: float = 0.0
    companies_checked: int = 0
    new_jobs: int = 0
    matches: int = 0
    errors: int = 0
    requests: int = 0
    not_modified: int = 0
    deadline_hit: bool = False
    carried_over: list[int] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --------------------------------------------------------------------------- application object

@dataclass
class AppRuntime:
    """The long-lived objects of the process. The web layer and the scheduler share one instance."""
    config: AppConfig
    repo: Repository
    fetcher: PoliteFetcher
    registry: RegistryLoader
    ai_queue: AIQueue
    ai_worker: AIWorker | None
    title_worker: TitleWorker | None = None
    # Sends the jobs the owner chooses to his Zytheq inbox. None while ZYTHEQ_INBOX_URL is not set in .env
    # (zytheq_problem then says what is wrong with the variable, or is empty when it is simply absent).
    zytheq: ZytheqWorker | None = None
    zytheq_problem: str = ""
    # Fetches company logos for the dashboard (pipeline.logos). None when app.yaml says company_logos: false.
    logos: LogoWorker | None = None
    # Looks for career sites the company file does not have (pipeline.finder). None when app.yaml says
    # find_sources: false.
    finder: SourceFinder | None = None

    @classmethod
    def create(cls, config: AppConfig) -> AppRuntime:
        repo = Repository(Database(config.db_path))
        repo.show_posted_since = config.show_posted_since
        repo.first_look_window = timedelta(days=config.first_look_days)
        fetcher = PoliteFetcher(config.user_agent, max_concurrency=config.max_concurrency)
        queue, worker = build_ai(config, repo, fetcher)
        # Titles the AI (or the owner) already sorted keep matching even while no AI key is set.
        set_title_verdicts(repo.title_verdicts())
        title_worker = None
        if worker is not None:
            title_worker = TitleWorker(repo, worker.chain, daily_tokens=config.title_ai_tokens_per_day)
            repo.title_ai = True
        inbox, zytheq_problem = inbox_from_env(config.env)
        if zytheq_problem:
            log.warning("zytheq is off: %s", zytheq_problem)
        zytheq = ZytheqWorker(repo, inbox, user_agent=config.user_agent) if inbox is not None else None
        logos = None
        if getattr(config, "company_logos", False):
            logos = LogoWorker(repo, config.db_path.parent / "logos", user_agent=config.user_agent,
                               logo_dev_key=str(config.env.get("LOGO_DEV_KEY") or ""))
        finder = SourceFinder(repo, fetcher) if getattr(config, "find_sources", False) else None
        return cls(config, repo, fetcher, RegistryLoader(config.companies_csv, repo), queue, worker, title_worker,
                   zytheq=zytheq, zytheq_problem=zytheq_problem, logos=logos, finder=finder)

    def startup(self) -> None:
        """Call once before the first cycle: close runs a crash left open and load companies.csv."""
        now = utcnow()
        interrupted = self.repo.mark_interrupted_runs(now)
        if interrupted:
            log.warning("%d run(s) were interrupted by the last shutdown", interrupted)
        self.registry.reload(now)
        try:
            recheck_after_update(self.repo, now)
        except Exception:        # never a reason not to start: the stored decisions simply stay as they are
            log.exception("checking the stored jobs against the new rules failed")

    def start_ai_worker(self) -> None:
        if self.ai_worker is not None:
            self.ai_worker.start()
        if self.title_worker is not None:
            self.title_worker.start()
        if self.zytheq is not None:
            self.zytheq.start()
        if self.logos is not None:
            self.logos.start()
        if self.finder is not None:
            self.finder.start()

    async def aclose(self) -> None:
        if self.finder is not None:
            await self.finder.stop()
        if self.logos is not None:
            await self.logos.stop()
        if self.zytheq is not None:
            await self.zytheq.stop()
        if self.title_worker is not None:
            await self.title_worker.stop()
        if self.ai_worker is not None:
            await self.ai_worker.stop()
        await self.fetcher.aclose()
        self.repo.db.close()


# --------------------------------------------------------------------------- the cycle

async def run_cycle(app: CycleApp) -> CycleResult | None:
    """Run one cycle. Returns None (and logs) when another run is still in progress."""
    if _RUN_LOCK.locked():
        log.warning("fetch cycle skipped: the previous run is still in progress")
        return None
    async with _RUN_LOCK:
        return await _run_locked(app)


def _fetch_counters(fetcher: Fetcher) -> tuple[int, int]:
    stats = getattr(fetcher, "stats", None)
    if stats is None:
        return 0, 0
    snap = stats()
    return int(snap.get("requests", 0)), int(snap.get("not_modified", 0))


def _previous_carry(repo: Repository) -> set[int]:
    prev = repo.last_run("cycle")
    out: set[int] = set()
    for item in (prev.carried_over if prev else []):
        try:
            out.add(int(item))
        except (TypeError, ValueError):
            continue
    return out


async def _run_locked(app: CycleApp) -> CycleResult:
    global _last_finished_at
    repo = app.repo
    started = utcnow()
    carried_prev = _previous_carry(repo)          # read before this run's own row exists
    result = CycleResult(run_id=repo.add_run("cycle", started), started_at=started)
    t0 = time.monotonic()
    req0, nm0 = _fetch_counters(app.fetcher)
    try:
        await _execute(app, result, t0, carried_prev)
    except asyncio.CancelledError:
        result.notes.append("cancelled")
        raise
    except Exception as exc:
        log.exception("fetch cycle failed")
        result.errors += 1
        result.notes.append(f"cycle error: {type(exc).__name__}: {exc}")
    finally:
        finished = utcnow()
        req1, nm1 = _fetch_counters(app.fetcher)
        result.finished_at, result.duration_s = finished, round(time.monotonic() - t0, 1)
        result.requests, result.not_modified = req1 - req0, nm1 - nm0
        repo.update_run(
            result.run_id, finished_at=finished, duration_s=result.duration_s, requests=result.requests,
            not_modified=result.not_modified, companies_checked=result.companies_checked, new_jobs=result.new_jobs,
            matches=result.matches, errors=result.errors, deadline_hit=result.deadline_hit,
            carried_over=result.carried_over, notes="; ".join(result.notes))
        repo.set_setting(LAST_FINISHED_KEY, ts(finished), finished)
        _last_finished_at = finished
        log.info("cycle %d done in %.1fs: %d companies, %d new jobs, %d shown, %d errors, %d carried over",
                 result.run_id, result.duration_s, result.companies_checked, result.new_jobs, result.matches,
                 result.errors, len(result.carried_over))
    return result


def _is_primary(row: CompanyRow, adapters: dict[str, Any]) -> bool:
    """Checked in the main pass. Paged sources still baselining are left to the background step: their
    baseline is a long listing that must not hold up the live companies."""
    adapter = adapter_for(row.ats_type, adapters)
    return row.state == "live" or adapter is None or adapter.whole_list


# --------------------------------------------------------------------------- sharing the hosted APIs

# Hosted job-board systems whose companies share one lane: one request at a time, at one pace. Every other
# company is fetched from a host of its own.
SHARED_API_HOSTS = {"greenhouse": "boards-api.greenhouse.io", "ashby": "api.ashbyhq.com", "lever": "api.lever.co",
                    "rippling": "api.rippling.com", "gem": "api.gem.com", "workable": "apply.workable.com",
                    "jazzhr": "app.jazz.co", "paylocity": "recruiting.paylocity.com",
                    "workday": "myworkdayjobs.com"}      # the lane every Workday tenant shares (fetch.limiter.SHARED_LANES)
LANE_BUDGET_S = 480.0      # the most of one cycle (15 min) that list requests may book on one shared host
EXTRA_GROUP = "community"  # boards known only from the public directories: they share what the others leave
OWN_HOST_STEP_S = 0.5      # companies on hosts of their own enter the queue two a second
# At most this much waiting (at the host's normal pace) is queued on one shared host at a time. Kept well under the
# limiter's 45 s limit: the pace doubles for an hour after a "too many requests" answer, and a slow answer (a
# first, full download) holds the host's lane while the checks behind it wait for it.
LANE_QUEUE_S = 10.0
PATIENT_PER_CYCLE = 80     # companies of the PATIENT_FAMILIES (Workday) checked per cycle: about 5 minutes of their lane
PATIENT_TASKS = 2          # ... this many at a time: enough to keep that lane busy, few enough never to be refused by it
LANE_READY_S = 30.0        # a Workday check starts only when their lane is booked no further ahead than this (the limiter's
                           # own limit is 45 s); after a "too many requests" it stands still for five minutes
_LOOK_TRIES: Counter[int] = Counter()    # companies.id -> first looks started in this process (Workday), for the order


def _pace(host: str) -> float:
    """Average seconds between two request starts on a host (the limiter's spacing plus its mean jitter)."""
    profile = DEFAULT_PROFILES.get(host)
    return (profile.min_interval if profile else DEFAULT_INTERVAL) * (1 + JITTER / 2)


def _is_extra(row: CompanyRow) -> bool:
    return list(row.groups) == [EXTRA_GROUP]


TURN_LOOKBACK = timedelta(days=21)      # matching jobs found in this time decide how soon a board's turn comes
TURN_NEW_BOARD = timedelta(days=7)      # a board known for less than this has no history yet


def _turn_score(row: CompanyRow, now: datetime, matches: Mapping[int, int]) -> float:
    """How overdue a company that takes turns is: the time since its last good check, counted up to 8 times faster
    the more jobs of the owner's roles it has posted lately (`matches`: company id -> how many in TURN_LOOKBACK).
    With 1 such job a board comes round three times as often as one that never posts any, with 12 eight times.
    The number of open jobs counts a little (up to 2): it is all there is to go by before the first match. A board
    that is new counts as if it had one."""
    if row.last_success_at is None:
        return math.inf                       # never read yet: first
    age = max((now - row.last_success_at).total_seconds(), 0.0)
    found = matches.get(row.id, 0)
    if not found and row.baseline_at is not None and now - row.baseline_at < TURN_NEW_BOARD:
        found = 1
    return age * min(8.0, 1.0 + 2.0 * math.sqrt(found) + min(1.0, (row.open_jobs_seen or 0) / 100.0))


def _with_sorted_titles(repo: Repository) -> frozenset[int]:
    """Companies with a job whose title the AI has just found to be one of the roles: it can only be shown after
    their next check, so they need not wait for their turn."""
    data = repo.get_setting(TITLE_RESCREEN_KEY, {}) or {}
    return frozenset(int(cid) for cid, ids in data.items() if ids and str(cid).isdigit())


def plan_queue(due: Sequence[CompanyRow], now: datetime, first: frozenset[int] = frozenset(),
               matches: Mapping[int, int] | None = None) -> tuple[list[CompanyRow], list[CompanyRow], dict[str, int]]:
    """Split the due companies (already in priority order) into this cycle's two queues, and count the boards
    per shared host that are left for a later cycle. Returns (main queue, directory queue, left for later).

    Main queue: every company of the owner's own lists. Directory queue: the boards known only from the public
    directories (EXTRA_GROUP), which run after the main queue is drained.

    Mixing (both queues): the n-th company of a shared host is placed at the moment that host's pace reaches
    it, and the queue is sorted by that moment. The priority order is kept inside each host, but a long run of
    boards on one host can no longer park every worker in that host's lane while the other hosts sit idle.

    Turns: list requests may book at most LANE_BUDGET_S of a cycle on one shared host. The owner's own
    companies always fit first. The directory boards fill the rest of that room, the most overdue first (see
    _turn_score), with at least a quarter of the room. A board left out is not a failure and is not carried
    over: it is simply more overdue next time, so the directory boards take turns. Companies in `first` (ids)
    do not wait for theirs."""
    matches = matches or {}
    hosts: dict[str, list[tuple[int, CompanyRow]]] = defaultdict(list)
    for pos, row in enumerate(due):
        hosts[SHARED_API_HOSTS.get(row.ats_type, "")].append((pos, row))
    main: list[tuple[float, int, CompanyRow]] = []
    directory: list[tuple[float, int, CompanyRow]] = []
    later: dict[str, int] = {}
    for host, rows in hosts.items():
        step = _pace(host) if host else OWN_HOST_STEP_S
        core = [r for r in rows if not (host and _is_extra(r[1]))]
        main.extend((n * step, pos, row) for n, (pos, row) in enumerate(core))
        if not host:
            continue
        extra = sorted((r for r in rows if _is_extra(r[1])),
                       key=lambda r: (r[1].id not in first, -_turn_score(r[1], now, matches), r[0]))
        room = int(LANE_BUDGET_S / step)
        keep = max(room - len(core), room // 4)
        if len(extra) > keep:
            later[host] = len(extra) - keep
            extra = extra[:keep]
        directory.extend((n * step, pos, row) for n, (pos, row) in enumerate(extra))
    main.sort(key=lambda t: (t[0], t[1]))
    directory.sort(key=lambda t: (t[0], t[1]))
    return [row for _, _, row in main], [row for _, _, row in directory], later


async def _execute(app: CycleApp, result: CycleResult, t0: float, carried_prev: set[int]) -> None:
    cfg, repo, fetcher = app.config, app.repo, app.fetcher
    elapsed = lambda: time.monotonic() - t0   # noqa: E731

    status = app.registry.reload_if_changed(result.started_at)
    if status is not None and status.fatal:
        result.notes.append(f"companies.csv not applied: {status.fatal}")
    settings = repo.get_filter_settings()
    adapters: dict[str, Any] = {}
    if hasattr(cfg, "show_posted_since"):
        repo.show_posted_since = active_show_since(cfg.show_posted_since)   # expires on its own, see config
    try:
        queued = queue_backfill(repo, utcnow())     # show_posted_since: next batch of silently seen jobs to screen
        if queued:
            result.notes.append(f"backfill: {queued} seen jobs queued for screening")
    except Exception:
        log.exception("backfill pass failed")
    try:
        await reread_experience(repo, app.ai_queue, lambda: elapsed() < cfg.soft_deadline_s)
    except Exception:
        log.exception("reading the experience of stored jobs again failed")

    due = [row for row in repo.due_companies(result.started_at) if _is_primary(row, adapters)]
    first = _with_sorted_titles(repo)
    matches = repo.recent_matches(result.started_at - TURN_LOOKBACK)
    due.sort(key=lambda r: (r.id not in carried_prev, r.last_success_at or _EPOCH))
    patient = sorted((row for row in due if row.ats_type in PATIENT_FAMILIES),
                     key=lambda r: (r.id not in first, -_turn_score(r, result.started_at, matches)))
    queue, directory, later = plan_queue([row for row in due if row.ats_type not in PATIENT_FAMILIES],
                                         result.started_at, first, matches)
    if len(patient) > PATIENT_PER_CYCLE:
        later[SHARED_API_HOSTS["workday"]] = len(patient) - PATIENT_PER_CYCLE
        patient = patient[:PATIENT_PER_CYCLE]
    if later:
        result.notes.append("taking turns: " + ", ".join(f"{n} boards on {host} wait for a later cycle"
                                                         for host, n in sorted(later.items())))
    # No more than LANE_QUEUE_S of waiting is ever queued on a shared host: a worker that would queue behind
    # that waits here instead, so the limiter never has to refuse a company because its host is booked out.
    lane_slots = {host: asyncio.Semaphore(max(4, int(LANE_QUEUE_S / _pace(host)))) for host in SHARED_API_HOSTS.values()}

    async def check(row: CompanyRow, full_listing: bool = False) -> CheckOutcome:
        async def run() -> CheckOutcome:
            return await check_company(row, adapter_for(row.ats_type, adapters), fetcher, repo,
                                       repo.get_filter_settings(), utcnow(), app.ai_queue, full_listing=full_listing)

        slot = lane_slots.get(SHARED_API_HOSTS.get(row.ats_type, ""))
        if slot is None:
            return await run()
        async with slot:
            return await run()

    def before_hard_deadline() -> bool:
        return elapsed() < cfg.hard_deadline_s

    def time_left() -> float:
        return max(cfg.hard_deadline_s + cfg.grace_s - elapsed(), 1.0)

    # Workday, from the start and beside everything else: the live companies, and one first look at a time. What
    # does not fit is not carried over: it is simply more overdue in the next cycle (_turn_score), and a company
    # stays in its first look until that is done.
    def before_soft_deadline() -> bool:
        return elapsed() < cfg.soft_deadline_s

    async def in_turn(row: CompanyRow, full_listing: bool = False) -> CheckOutcome:
        """Waits until the shared lane moves. Without this a pause would empty both pools in a moment, every company
        put off unasked: that is how 122 first looks were started and none finished (coverage file of 2026-12-30)."""
        busy_for = getattr(fetcher, "busy_for", None)
        while busy_for is not None and before_soft_deadline():
            left = busy_for(SHARED_API_HOSTS["workday"])
            if left <= LANE_READY_S:
                break
            await asyncio.sleep(min(left - LANE_READY_S + 1.0, 60.0))
        if not before_soft_deadline():
            return CheckOutcome(row.id, "postponed", error="no time left in this cycle")
        return await check(row, full_listing=full_listing)

    async def first_look(row: CompanyRow) -> CheckOutcome:
        _LOOK_TRIES[row.id] += 1
        return await in_turn(row, full_listing=True)

    looks = [row for row in repo.baselining_companies() if row.ats_type in PATIENT_FAMILIES
             and (row.cooloff_until is None or row.cooloff_until <= result.started_at)]
    looks.sort(key=lambda r: _LOOK_TRIES[r.id])     # one that was cut off goes behind those not tried yet
    patient_pool: WorkPool[CompanyRow, CheckOutcome] = WorkPool(
        patient, in_turn, concurrency=PATIENT_TASKS, can_start=before_soft_deadline)
    look_pool: WorkPool[CompanyRow, CheckOutcome] = WorkPool(
        looks, first_look, concurrency=1, can_start=before_soft_deadline)

    async def patient_work() -> None:
        await asyncio.gather(patient_pool.run(give_up_after=time_left()), look_pool.run(give_up_after=time_left()))

    patient_task = asyncio.create_task(patient_work(), name="workday-companies")
    try:
        pool, extra_pool = await _run_queues(app, result, settings, adapters, elapsed, queue, directory, check,
                                             before_hard_deadline, time_left)
        await patient_task
    finally:
        if not patient_task.done():
            patient_task.cancel()
            await asyncio.gather(patient_task, return_exceptions=True)

    outcomes = [*pool.results, *extra_pool.results, *patient_pool.results, *look_pool.results]
    put_off = sum(1 for o in outcomes if o.status == "postponed")
    if put_off:
        result.notes.append(f"{put_off} Workday checks put off (too many requests)")
        outcomes = [o for o in outcomes if o.status != "postponed"]
    result.companies_checked += len(outcomes)
    result.new_jobs += sum(o.new_jobs for o in outcomes)
    result.matches += sum(o.matches for o in outcomes)
    result.errors += sum(1 for o in outcomes if not o.ok) + sum(
        p.errors for p in (pool, extra_pool, patient_pool, look_pool))

    try:
        write_coverage_csv(repo, cfg.reports_dir)
    except Exception:
        log.exception("could not write coverage.csv")


async def _run_queues(app: CycleApp, result: CycleResult, settings: FilterSettings, adapters: dict[str, Any],
                      elapsed: Any, queue: list[CompanyRow], directory: list[CompanyRow], check: Any,
                      before_hard_deadline: Any, time_left: Any,
                      ) -> tuple[WorkPool[CompanyRow, CheckOutcome], WorkPool[CompanyRow, CheckOutcome]]:
    """The main queue, then the directory boards beside the background step. Returns the two pools."""
    cfg = app.config
    pool: WorkPool[CompanyRow, CheckOutcome] = WorkPool(
        queue, check, concurrency=cfg.company_tasks, can_start=before_hard_deadline)
    await pool.run(give_up_after=time_left())
    result.carried_over = [row.id for row in pool.leftover]
    if result.carried_over:
        result.deadline_hit = True
        result.notes.append(f"{len(result.carried_over)} companies carried over to the next cycle")

    # The directory boards start once the owner's own companies are done, and run alongside the background
    # work below (they use the three shared hosts, the background mostly everybody else's).
    extra_pool: WorkPool[CompanyRow, CheckOutcome] = WorkPool(
        directory, check, concurrency=cfg.company_tasks, can_start=before_hard_deadline)
    extra_task = asyncio.create_task(extra_pool.run(give_up_after=time_left()), name="directory-boards")
    try:
        if elapsed() < cfg.soft_deadline_s:
            await _background(app, result, settings, adapters, elapsed)
        await extra_task
    finally:
        if not extra_task.done():
            extra_task.cancel()
            await asyncio.gather(extra_task, return_exceptions=True)
    if extra_pool.leftover:
        result.notes.append(f"{len(extra_pool.leftover)} directory boards not reached this cycle")
    return pool, extra_pool


async def _background(app: CycleApp, result: CycleResult, settings: FilterSettings, adapters: dict[str, Any],
                      elapsed: Any) -> None:
    cfg = app.config
    ctx = BackgroundContext(
        repo=app.repo, fetcher=app.fetcher, settings=settings, ai_queue=app.ai_queue,
        retention_days=cfg.closed_job_retention_days, can_start=lambda: elapsed() < cfg.soft_deadline_s,
        adapters=adapters, concurrency=max(1, min(cfg.company_tasks, 8)))
    budget = max(cfg.hard_deadline_s + cfg.grace_s - elapsed(), 1.0)
    try:
        await asyncio.wait_for(run_background(ctx), timeout=budget)
    except TimeoutError:
        result.deadline_hit = True
        result.notes.append("background work cut off at the deadline")
    stats = ctx.stats
    result.companies_checked += stats.companies_checked
    result.new_jobs += stats.new_jobs
    result.matches += stats.matches
    result.errors += stats.errors
    result.notes.append(
        f"background: {stats.companies_checked} company checks, {stats.details_done} details, "
        f"{stats.liveness_checked} liveness checks, {stats.closed} closed")


# --------------------------------------------------------------------------- settings change

@dataclass
class SettingsChangeResult:
    rechecked: int = 0            # open stored jobs run through the decision again
    changed: int = 0              # of those, how many now show, hide or are labelled differently
    refetch_queued: int = 0       # titles newly matching a role, queued for a re-screen from a fresh listing
    details_requested: int = 0    # jobs that now show but have no stored description, queued for a details fetch
    roles_changed: bool = False   # the role include/exclude phrases differ from the stored ones

    @property
    def needs_run(self) -> bool:
        """The queued work is done by the fetch cycle (re-screens) and its background step (details)."""
        return bool(self.refetch_queued or self.details_requested)


def _same_decision(job: JobRow, decision: Decision) -> bool:
    if job.shown != decision.show or job.hidden_reasons != decision.hidden_reasons or job.labels != decision.labels:
        return False
    return decision.role is None or (job.role, job.role_keyword) == (decision.role, decision.role_keyword)


def apply_settings_change(repo: Repository, new_settings: FilterSettings,
                          old_settings: FilterSettings | None = None, now: datetime | None = None,
                          *, rescreen_titles: bool = False) -> SettingsChangeResult:
    """Save the new filter settings and make stored jobs follow them at once (PLAN.md section 10, last
    paragraph). This function is the ONLY place that persists a settings change: callers (the web route) must
    not call repo.set_filter_settings themselves. Everything happens in one transaction, so the settings and
    the re-checked jobs change together or not at all.

      1. stores new_settings (old_settings defaults to what was stored before, to detect changed role phrases);
      2. runs every open stored job through decide() again with its stored facts, so the feed changes now;
         a job that now shows but has no stored description is queued for a details fetch;
      3. when the role phrases changed, re-screens the stored titles of open jobs first seen after baseline
         that matched no role; new title matches are queued (rescreen_pending) so the next cycle screens them
         from a fresh listing, which supplies their URL, locations and extra.

    The caller starts a cycle when result.needs_run (see web.wiring: through the scheduler, thread-safely).
    Synchronous and quick; safe to call from any thread."""
    now = now or utcnow()
    out = SettingsChangeResult()
    refetch: dict[int, list[str]] = {}
    title_rows: dict[int, list[tuple[str, bool, str]]] = {}
    with repo.transaction():
        old = old_settings if old_settings is not None else repo.get_filter_settings()
        out.roles_changed = old.roles != new_settings.roles
        repo.set_filter_settings(new_settings, now)
        for job in repo.open_jobs():
            out.rechecked += 1
            decision = decide(job.to_listing(), job.facts, new_settings,
                              effective_baseline(job.company_baseline_at, job.posted_at, repo.show_posted_since,
                                                 repo.first_look_window))
            if _same_decision(job, decision):
                continue
            repo.set_job_decision(job.id, decision, now)
            out.changed += 1
            if decision.show and not job.has_description:
                repo.request_details(job.id, now)
                out.details_requested += 1
        if out.roles_changed or rescreen_titles:      # rescreen_titles: the owner changed how a title is sorted
            for seen in repo.unmatched_titles():
                if match_role(seen.title, new_settings) is not None:
                    refetch.setdefault(seen.company_id, []).append(seen.job_id)
                    title_rows.setdefault(seen.company_id, []).append((seen.job_id, True, "title"))
        out.refetch_queued = add_rescreen(repo, refetch, now)
        for company_id, rows in title_rows.items():
            repo.mark_screened(company_id, rows)
    log.info("settings applied: %d jobs rechecked, %d changed, %d titles queued for re-screening, "
             "%d details requested", out.rechecked, out.changed, out.refetch_queued, out.details_requested)
    return out


# --------------------------------------------------------------------------- after an update

# Raise this when an update changes how titles, locations or descriptions are judged: the next start then runs
# every stored job through decide() again, so jobs judged by the old rules do not linger in the feed.
RULES_VERSION = 2            # 2: "front end" needs a software word beside it (shop checkout jobs)
RULES_KEY = "rules_version"


def recheck_after_update(repo: Repository, now: datetime | None = None) -> int:
    """Once per RULES_VERSION, at start-up. Returns how many stored jobs changed. The settings themselves are not
    touched. A shown job whose title no longer matches goes to the AI's title queue when its title is in doubt; if
    the AI finds it is one of the roles, the job is screened again and comes back."""
    now = now or utcnow()
    if repo.get_setting(RULES_KEY, 1) == RULES_VERSION:
        return 0
    settings = repo.get_filter_settings()
    checked = changed = 0
    for_ai: list[tuple[str, int, str, str]] = []
    with repo.transaction():
        for job in repo.open_jobs():
            checked += 1
            decision = decide(job.to_listing(), job.facts, settings,
                              effective_baseline(job.company_baseline_at, job.posted_at, repo.show_posted_since,
                                                 repo.first_look_window))
            if _same_decision(job, decision):
                continue
            repo.set_job_decision(job.id, decision, now)
            changed += 1
            if decision.show and not job.has_description:
                repo.request_details(job.id, now)
            if job.shown and decision.stage == "title" and repo.title_ai:
                core = ai_candidate(job.title, settings)
                if core:
                    for_ai.append((core, job.company_id, job.job_id, job.title))
        if for_ai:
            repo.queue_titles(for_ai, now)
        repo.set_setting(RULES_KEY, RULES_VERSION, now)
    log.info("new rules: %d stored jobs checked again, %d changed, %d titles left to the AI", checked, changed, len(for_ai))
    return changed
