"""Health page data, AI entry retest, run-now."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request

from jobportal.store import utcnow
from jobportal.store.db import ts
from jobportal.web.deps import call_maybe_async
from jobportal.web.routes_feed import REGISTRY_SETTING_KEY, build_status

router = APIRouter(prefix="/api")

TABS = ("problems", "working", "not_set_up", "all")
# sort key -> (value getter, missing values sort last). Default order (no sort): the store's own (problems first, by name).
_SORTS = {
    "name": lambda c: (c["name"] or "").lower(),
    "status": lambda c: (c["status"] or ""),
    "reason": lambda c: (c["status_reason"] or c["last_error"] or "").lower(),
    "source": lambda c: (c["ats_type"] or "~").lower(),
    "last_ok": lambda c: c["last_success_at"] or "",
    "jobs": lambda c: c["open_jobs_seen"] if c["open_jobs_seen"] is not None else -1,
    "matches": lambda c: c["matches"] or 0,
}


def _chain_rows_from_store(chain: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(state) for state in chain.values()]


def company_tab(c: dict[str, Any]) -> str:
    """Which Health tab a company row belongs to. Exactly one of: problems, working, not_set_up.
    not_set_up = switched off in the company file (never set up). problems = switched on but not working, or
    working with recent failures. working = switched on, status working, no failures in a row."""
    if not c["enabled"]:
        return "not_set_up"
    if c["status"] != "working" or (c["consecutive_failures"] or 0) > 0:
        return "problems"
    return "working"


def _by_source(by_family: dict[str, dict[str, int]]) -> list[dict[str, Any]]:
    """by_family reshaped for the Sources bars: largest first, the status split spelled out."""
    out = []
    for family, counts in by_family.items():
        known = {k: counts.get(k, 0) for k in ("working", "blocked", "needs_review", "unsupported")}
        total = counts.get("total", sum(known.values()))
        out.append({"family": family, "total": total, **known, "other": max(total - sum(known.values()), 0)})
    out.sort(key=lambda r: (-r["total"], r["family"]))
    return out


def _matches_today(repo: Any, now: datetime) -> int:
    """Shown open jobs first seen since the start of today on this PC's calendar."""
    local_start = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0)
    row = repo.db.read().execute(
        "SELECT COUNT(*) FROM jobs WHERE state = 'open' AND shown = 1 AND first_seen_at >= ?",
        (ts(local_start),)).fetchone()
    return int(row[0]) if row else 0


# Systems whose list gives the moment of publication, not only the day (Lever gives the creation of a draft).
EXACT_TIME_FAMILIES = ("greenhouse", "ashby", "gem", "paylocity")
DELAY_DAYS = 7
DELAY_MIN_JOBS = 5


def _found_after(repo: Any, now: datetime) -> dict[str, Any] | None:
    """How long new jobs were online before they were in the feed, over the last week: half of them within
    `half` minutes, nine in ten within `most`. None with too few jobs to say. Time the app was off counts."""
    minutes = repo.posting_delays(now - timedelta(days=DELAY_DAYS), EXACT_TIME_FAMILIES)
    if len(minutes) < DELAY_MIN_JOBS:
        return None
    return {"jobs": len(minutes), "days": DELAY_DAYS, "half": round(minutes[len(minutes) // 2], 1),
            "most": round(minutes[min(len(minutes) - 1, int(len(minutes) * 0.9))], 1)}


def _registry(repo: Any) -> dict[str, Any]:
    stored = repo.get_setting(REGISTRY_SETTING_KEY) or {}
    if not isinstance(stored, dict):
        stored = {}
    errors = [str(e) for e in (stored.get("errors") or [])]
    return {"ok": stored.get("ok"), "loaded_at": stored.get("loaded_at"), "rows": stored.get("rows"),
            "fatal": stored.get("fatal"), "row_problems": len(errors), "errors": errors[:20]}


def _companies_payload(repo: Any, tab: str, q: str, sort: str, desc: bool, limit: int | None, offset: int,
                       ) -> dict[str, Any]:
    everything = [c.to_dict() for c in repo.company_health()]
    counts = {"problems": 0, "working": 0, "not_set_up": 0, "all": len(everything)}
    for c in everything:
        counts[company_tab(c)] += 1
    rows = everything if tab == "all" else [c for c in everything if company_tab(c) == tab]
    needle = q.strip().lower()
    if needle:
        rows = [c for c in rows if needle in (c["name"] or "").lower()]
    if sort in _SORTS:
        rows = sorted(rows, key=_SORTS[sort], reverse=desc)
    total = len(rows)
    page = rows[offset:] if limit is None else rows[offset:offset + limit]
    for c in page:
        c["tab"] = company_tab(c)
    return {"rows": page, "counts": counts, "total": total, "offset": offset,
            "limit": limit, "has_more": offset + len(page) < total}


@router.get("/health")
async def get_health(
    request: Request,
    problems_only: bool = False,
    tab: str | None = Query(None, description="problems | working | not_set_up | all"),
    q: str = Query("", max_length=100, description="company name search"),
    limit: int | None = Query(None, ge=1, le=1000, description="rows per page; omit for all"),
    offset: int = Query(0, ge=0),
    sort: str = Query("", description="name | status | reason | source | last_ok | jobs | matches"),
    desc: bool = False,
) -> dict[str, Any]:
    """Health page data. `companies` is the requested tab (default: all rows, or only problems when the old
    problems_only flag is set), filtered by `q`, sorted by `sort`, paged by limit/offset. `company_counts` always
    covers every company (not filtered by q) so the tabs can show their numbers."""
    deps = request.app.state.deps
    repo = deps.repo
    if tab is not None and tab not in TABS:
        raise HTTPException(status_code=422, detail=f"tab must be one of {list(TABS)}")
    if tab is None:
        tab = "problems" if problems_only else "all"
    now = utcnow()
    summary = repo.health_summary(now, today=now.strftime("%Y-%m-%d"))   # counters of an older day read as 0
    companies = await asyncio.to_thread(_companies_payload, repo, tab, q, sort, desc, limit, offset)
    scheduler = await call_maybe_async(deps.scheduler_status) if deps.scheduler_status else {}
    if deps.ai_chain_status is not None:
        ai_chain = await call_maybe_async(deps.ai_chain_status)
    else:
        ai_chain = _chain_rows_from_store(summary.get("chain", {}))
    status = await build_status(deps, None, chain=ai_chain if isinstance(ai_chain, list) else [])
    return {
        "scheduler": scheduler or {},
        "summary": summary,
        "companies": companies["rows"],
        "company_tab": tab,
        "company_counts": companies["counts"],
        "company_total": companies["total"],
        "company_offset": companies["offset"],
        "company_limit": companies["limit"],
        "company_has_more": companies["has_more"],
        "by_source": _by_source(summary.get("by_family", {})),
        "matches_today": await asyncio.to_thread(_matches_today, repo, now),
        "found_after": await asyncio.to_thread(_found_after, repo, now),
        "registry": await asyncio.to_thread(_registry, repo),
        "status": status,
        "ai_chain": ai_chain or [],
        "ai_queue": summary.get("ai_queue", 0),
        "title_queue": await asyncio.to_thread(repo.count_title_pending),
        "ai_enabled": deps.retest_ai_entry is not None,
    }


@router.post("/health/retest-ai/{entry:path}")
async def retest_ai(entry: str, request: Request) -> dict[str, Any]:
    deps = request.app.state.deps
    if deps.retest_ai_entry is None:
        raise HTTPException(status_code=503, detail="AI chain is not available")
    if not entry or len(entry) > 200:
        raise HTTPException(status_code=422, detail="invalid entry")
    try:
        result = await call_maybe_async(deps.retest_ai_entry, entry)
    except KeyError:
        raise HTTPException(status_code=404, detail="no such AI chain entry")
    return {"ok": True, "result": result if isinstance(result, (dict, list, str, int, bool)) else None}


@router.post("/run-now")
async def run_now(request: Request) -> dict[str, Any]:
    deps = request.app.state.deps
    if deps.request_run_now is None:
        raise HTTPException(status_code=503, detail="scheduler is not available")
    result = await call_maybe_async(deps.request_run_now)
    return {"ok": True, "result": result if isinstance(result, (dict, list, str, int, bool)) else None}
