"""Feed, change polling, job detail and the cheap status the page header polls."""
from __future__ import annotations

import asyncio
import hashlib
import inspect
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from jobportal.store import FeedFilters, queries, utcnow
from jobportal.store.db import parse_ts, ts
from jobportal.web.deps import call_maybe_async
from jobportal.web.schemas import DescriptionsBody, feed_row_json, job_detail_json

router = APIRouter(prefix="/api")

# Timestamps have whole-second resolution, so re-send the last couple of seconds; the client merges by key.
_SINCE_OVERLAP = timedelta(seconds=2)

DEFAULT_INTERVAL_MINUTES = 15.0
REGISTRY_SETTING_KEY = "registry_load"      # written by registry.loader (RegistryStatus.to_dict())

# The newest few cycle rows: enough for "last run", "last finished run" and "deadline hit in the last three runs".
_RECENT_RUNS_SQL = ("SELECT id, started_at, finished_at, duration_s, deadline_hit, errors, companies_checked "
                    "FROM runs WHERE kind = 'cycle' ORDER BY id DESC LIMIT 5")

# Groups (collapsed postings) whose earliest open member was first seen after :since: the feed's NEW rows.
_NEW_COUNT_SQL = (
    "SELECT COUNT(DISTINCT j.group_key) FROM jobs j WHERE j.state = 'open' AND j.shown = 1 "
    "AND j.first_seen_at > :since AND NOT EXISTS (SELECT 1 FROM jobs o WHERE o.group_key = j.group_key "
    "AND o.state = 'open' AND o.shown = 1 AND o.first_seen_at <= :since)")

_HEADLINES = {"ok": "Running normally", "attention": "Needs attention", "down": "Not running",
              "first_look": "First look in progress"}


def _norm_ts(value: Any) -> str | None:
    """Any ISO string -> the canonical whole-second UTC form the rest of the API uses (None if unparsable)."""
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = parse_ts(value)
    except ValueError:
        return None
    return ts(parsed) if parsed else None


def sync_scheduler_status(deps: Any) -> dict[str, Any]:
    """Scheduler.status() for sync route handlers; {} when not wired (or when the dependency is async)."""
    fn = getattr(deps, "scheduler_status", None)
    if fn is None or inspect.iscoroutinefunction(fn):
        return {}
    try:
        out = fn()
    except Exception:
        return {}
    if inspect.isawaitable(out):
        getattr(out, "close", lambda: None)()
        return {}
    return out if isinstance(out, dict) else {}


def _coverage(repo: Any) -> dict[str, tuple[int, int]]:
    """{status: (enabled companies, of them still baselining)} from the existing coverage query (cheap)."""
    rows = repo.db.read().execute(queries.COVERAGE_BY_STATUS_SQL).fetchall()
    return {r["status"]: (int(r["companies"]), int(r["baselining"] or 0)) for r in rows}


def _first_look(coverage: dict[str, tuple[int, int]]) -> dict[str, int]:
    """Enabled companies with a working source that have finished their silent baseline, out of all such
    companies. Companies without a detected source (never baselined) are not part of the first look."""
    total, baselining = coverage.get("working", (0, 0))
    return {"done": max(total - baselining, 0), "total": total}


def _run_info(repo: Any, sched: dict[str, Any] | None = None, coverage: dict[str, tuple[int, int]] | None = None,
              rows: Any = None) -> dict[str, Any]:
    """Run facts shared by the feed payload, /api/changes and /api/status. A handful of tiny queries."""
    sched = sched or {}
    if rows is None:
        rows = repo.db.read().execute(_RECENT_RUNS_SQL).fetchall()
    last = rows[0] if rows else None
    finished = next((r for r in rows if r["finished_at"]), None)
    interval = sched.get("interval_minutes")
    return {
        "run_id": last["id"] if last else None,
        "running": repo.running_run() is not None or bool(sched.get("is_running")),
        "next_run_at": _norm_ts(sched.get("next_run_at")),
        "interval_minutes": float(interval) if interval else DEFAULT_INTERVAL_MINUTES,
        "last_started_at": last["started_at"] if last else None,
        "last_finished_at": finished["finished_at"] if finished else None,
        "last_duration_s": finished["duration_s"] if finished else None,
        "last_deadline_hit": bool(finished["deadline_hit"]) if finished else False,
        "first_look": _first_look(coverage if coverage is not None else _coverage(repo)),
    }


@router.get("/feed")
def get_feed(request: Request) -> Response:
    """The whole shown feed (US-person-flagged rows included, marked). Filtering happens in the browser."""
    deps = request.app.state.deps
    repo = deps.repo
    stamp = repo.feed_stamp(include_us_person=True)
    etag = '"' + hashlib.sha1(f"{stamp['count']}|{stamp['last_change']}".encode()).hexdigest()[:16] + '"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    rows = repo.feed(FeedFilters(include_us_person=True))
    body = {"stamp": stamp, "rows": [feed_row_json(r) for r in rows], **_run_info(repo, sync_scheduler_status(deps))}
    return JSONResponse(body, headers={"ETag": etag, "Cache-Control": "no-cache"})


@router.get("/changes")
def get_changes(request: Request, since: str = "", count: int | None = None) -> dict[str, Any]:
    """Cheap poll. `since` is the stamp.last_change and `count` the stamp.count the client last saw (a job that
    closes lowers the count without raising last_change, so both are compared). Returns the new stamp and, only
    when something changed, the changed rows plus every current group key so the client can drop closed jobs.
    Always carries the run info (see _run_info) so the page can show when the next check is."""
    deps = request.app.state.deps
    repo = deps.repo
    stamp = repo.feed_stamp(include_us_person=True)
    out: dict[str, Any] = {"stamp": stamp, **_run_info(repo, sync_scheduler_status(deps)), "changed": False,
                           "full": False, "rows": [], "keys": []}
    if since == stamp["last_change"] and (count is None or count == stamp["count"]):
        return out
    out["changed"] = True
    since_dt = parse_ts(since) if since else None
    if since_dt is None:
        out["full"] = True
        out["rows"] = [feed_row_json(r) for r in repo.feed(FeedFilters(include_us_person=True))]
        return out
    everything = repo.feed(FeedFilters(include_us_person=True))
    changed = repo.feed(FeedFilters(include_us_person=True, updated_since=since_dt - _SINCE_OVERLAP))
    out["rows"] = [feed_row_json(r) for r in changed]
    out["keys"] = [r.group_key for r in everything]
    return out


@router.get("/job/{job_id}")
def get_job(job_id: int, request: Request) -> dict[str, Any]:
    detail = request.app.state.deps.repo.job_detail(job_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job_detail_json(detail)


@router.post("/descriptions")
def post_descriptions(body: DescriptionsBody, request: Request) -> dict[str, Any]:
    """The stored description text of the given job ids, for the feed's Export (asked in chunks). Jobs without a
    stored description are simply missing from the answer. Keys are the ids as strings."""
    found = request.app.state.deps.repo.job_descriptions(body.ids)
    return {"descriptions": {str(job_id): text for job_id, text in found.items()}}


# ----------------------------------------------------------------------------------------------- status

def _unhealthy_chain_entries(deps: Any, chain: Any, now: datetime) -> int:
    """AI models that are unhealthy (not merely cooling down). `chain` is the live AIChain.status() list, or None
    to fall back on the stored per-entry state."""
    if isinstance(chain, list):
        return sum(1 for r in chain if isinstance(r, dict) and (
            r.get("state") == "unhealthy" or (r.get("state") is None and r.get("healthy") is False)))
    states = deps.repo.get_chain_states(now.strftime("%Y-%m-%d"))
    return sum(1 for s in states.values()
               if not s.healthy and (s.unhealthy_until is None or s.unhealthy_until > now))


def _new_count(repo: Any, since: str | None) -> int | None:
    """Jobs the header badge calls new: feed rows first seen after `since` (default: the stored last visit)."""
    since_dt = None
    if since:
        try:
            since_dt = parse_ts(since)
        except ValueError:
            since_dt = None
    if since_dt is None:
        since_dt = repo.get_last_visit_at()
    if since_dt is None:
        return None
    row = repo.db.read().execute(_NEW_COUNT_SQL, {"since": ts(since_dt)}).fetchone()
    return int(row[0]) if row else 0


def _verdict(info: dict[str, Any], *, now: datetime, ai_unhealthy: int, registry_error: str,
             deadline_streak: int, many_errors: bool, last_run: Any) -> dict[str, Any]:
    """Health verdict, UI_PLAN section 9.1. Order: not running > needs attention > first look > running normally."""
    first = info["first_look"]
    first_look_open = first["total"] > 0 and first["done"] < first["total"]
    interval = timedelta(minutes=info["interval_minutes"])
    started = parse_ts(info["last_started_at"]) if info["last_started_at"] else None
    if started and not info["running"] and now - started > 2 * interval:
        minutes = int((now - started).total_seconds() // 60)
        reasons = [{"code": "not_running", "text": f"No check has started for {minutes} minutes."}]
        level = "down"
    else:
        reasons = []
        if ai_unhealthy:
            reasons.append({"code": "ai_unhealthy", "text": (
                "An AI model is unhealthy." if ai_unhealthy == 1 else f"{ai_unhealthy} AI models are unhealthy.")})
        if registry_error:
            reasons.append({"code": "registry_error", "text": f"The company file could not be loaded: {registry_error}"})
        if deadline_streak >= 3 and not first_look_open:
            reasons.append({"code": "deadline", "text": "The last three checks all ran out of time."})
        if many_errors and last_run is not None:
            reasons.append({"code": "many_errors", "text": f"The last check had {last_run['errors']} errors."})
        if reasons:
            level = "attention"
        elif first_look_open:
            level = "first_look"
            left = first["total"] - first["done"]
            reasons = [{"code": "first_look", "text": f"{left} of {first['total']} companies are still on their first look."}]
        else:
            level = "ok"
    return {"level": level, "headline": _HEADLINES[level], "reasons": reasons}


def status_snapshot(deps: Any, sched: dict[str, Any], chain: Any, since: str | None) -> dict[str, Any]:
    """Everything the header pill, the Health dot and the Health verdict need. Sync; run in a worker thread."""
    repo = deps.repo
    now = utcnow()
    coverage = _coverage(repo)
    recent = repo.db.read().execute(_RECENT_RUNS_SQL).fetchall()
    info = _run_info(repo, sched, coverage, recent)
    finished = [r for r in recent if r["finished_at"]]
    deadline_streak = 0
    for r in finished[:3]:
        if not r["deadline_hit"]:
            break
        deadline_streak += 1
    last = finished[0] if finished else None
    many_errors = bool(last and last["errors"] >= 10 and last["errors"] * 4 >= max(last["companies_checked"], 1))
    registry = repo.get_setting(REGISTRY_SETTING_KEY) or {}
    registry_error = ""
    if isinstance(registry, dict) and (registry.get("fatal") or registry.get("ok") is False):
        registry_error = str(registry.get("fatal") or "unknown error")
    ai_unhealthy = _unhealthy_chain_entries(deps, chain, now)
    verdict = _verdict(info, now=now, ai_unhealthy=ai_unhealthy, registry_error=registry_error,
                       deadline_streak=deadline_streak, many_errors=many_errors, last_run=last)
    return {
        "server_now": ts(now),
        **info,
        "new_count": _new_count(repo, since),
        "blocked": coverage.get("blocked", (0, 0))[0],
        "ai_unhealthy": ai_unhealthy,
        "ai_enabled": deps.retest_ai_entry is not None,
        "registry_error": bool(registry_error),
        "consecutive_deadline_hits": deadline_streak,
        "many_errors": many_errors,
        "level": verdict["level"],
        "headline": verdict["headline"],
        "reasons": verdict["reasons"],
    }


async def build_status(deps: Any, since: str | None = None, chain: Any = None) -> dict[str, Any]:
    """Async wrapper: scheduler and AI chain are read the way the other routes read them, the SQL runs in a thread.
    Pass `chain` (a list from deps.ai_chain_status) when the caller already fetched it."""
    sched: Any = {}
    if deps.scheduler_status:
        try:
            sched = await call_maybe_async(deps.scheduler_status)
        except Exception:      # the pill must still answer when the scheduler cannot
            sched = {}
    if chain is None and deps.ai_chain_status is not None:
        try:
            chain = await call_maybe_async(deps.ai_chain_status)
        except Exception:
            chain = None
    return await asyncio.to_thread(status_snapshot, deps, sched if isinstance(sched, dict) else {}, chain, since)


@router.get("/status")
async def get_status(request: Request, since: str = "") -> JSONResponse:
    """The header's poll (every 20 s from every page). `since` is the visit marker the page holds (the feed's NEW
    boundary); without it the stored last visit is used. See status_snapshot for the fields."""
    body = await build_status(request.app.state.deps, since or None)
    return JSONResponse(body, headers={"Cache-Control": "no-store"})
