"""The 15-minute fetch cycle (PLAN.md section 8) and the instant re-check after a settings change (section 10).

Timeline of one cycle, measured from its start:
  * every due company is checked through a worker pool (carried-over companies first, then oldest success);
  * when that queue is drained and less than the soft deadline (10 min) has passed, background work runs
    with the time that is left (pipeline.background);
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
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from jobportal.config import AppConfig, active_show_since
from jobportal.fetch.client import PoliteFetcher
from jobportal.fetch.types import Fetcher
from jobportal.pipeline.ai_worker import AIQueue, AIWorker, build_ai
from jobportal.pipeline.background import BackgroundContext, WorkPool, run_background
from jobportal.pipeline.company_check import (
    AIQueueLike,
    CheckOutcome,
    adapter_for,
    add_rescreen,
    check_company,
    effective_baseline,
    queue_backfill,
)
from jobportal.pipeline.decision import Decision, decide
from jobportal.pipeline.reports import write_coverage_csv
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.pipeline.title_worker import TitleWorker
from jobportal.pipeline.titles import match_role, set_title_verdicts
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

    @classmethod
    def create(cls, config: AppConfig) -> AppRuntime:
        repo = Repository(Database(config.db_path))
        repo.show_posted_since = config.show_posted_since
        fetcher = PoliteFetcher(config.user_agent, max_concurrency=config.max_concurrency)
        queue, worker = build_ai(config, repo, fetcher)
        # Titles the AI (or the owner) already sorted keep matching even while no AI key is set.
        set_title_verdicts(repo.title_verdicts())
        title_worker = None
        if worker is not None:
            title_worker = TitleWorker(repo, worker.chain, daily_tokens=config.title_ai_tokens_per_day)
            repo.title_ai = True
        return cls(config, repo, fetcher, RegistryLoader(config.companies_csv, repo), queue, worker, title_worker)

    def startup(self) -> None:
        """Call once before the first cycle: close runs a crash left open and load companies.csv."""
        now = utcnow()
        interrupted = self.repo.mark_interrupted_runs(now)
        if interrupted:
            log.warning("%d run(s) were interrupted by the last shutdown", interrupted)
        self.registry.reload(now)

    def start_ai_worker(self) -> None:
        if self.ai_worker is not None:
            self.ai_worker.start()
        if self.title_worker is not None:
            self.title_worker.start()

    async def aclose(self) -> None:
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

    due = [row for row in repo.due_companies(result.started_at) if _is_primary(row, adapters)]
    due.sort(key=lambda r: (r.id not in carried_prev, r.last_success_at or _EPOCH))

    async def check(row: CompanyRow) -> CheckOutcome:
        return await check_company(row, adapter_for(row.ats_type, adapters), fetcher, repo, repo.get_filter_settings(),
                                   utcnow(), app.ai_queue)

    pool: WorkPool[CompanyRow, CheckOutcome] = WorkPool(
        due, check, concurrency=cfg.company_tasks, can_start=lambda: elapsed() < cfg.hard_deadline_s)
    await pool.run(give_up_after=max(cfg.hard_deadline_s + cfg.grace_s - elapsed(), 1.0))
    outcomes = pool.results
    result.companies_checked = len(outcomes)
    result.new_jobs = sum(o.new_jobs for o in outcomes)
    result.matches = sum(o.matches for o in outcomes)
    result.errors = sum(1 for o in outcomes if not o.ok) + pool.errors
    result.carried_over = [row.id for row in pool.leftover]
    if result.carried_over:
        result.deadline_hit = True
        result.notes.append(f"{len(result.carried_over)} companies carried over to the next cycle")

    if elapsed() < cfg.soft_deadline_s:
        await _background(app, result, settings, adapters, elapsed)
    try:
        write_coverage_csv(repo, cfg.reports_dir)
    except Exception:
        log.exception("could not write coverage.csv")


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
                              effective_baseline(job.company_baseline_at, job.posted_at, repo.show_posted_since))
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
