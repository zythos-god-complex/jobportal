"""Health page data, AI entry retest, run-now."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from jobportal.store import utcnow
from jobportal.web.deps import call_maybe_async

router = APIRouter(prefix="/api")


def _chain_rows_from_store(chain: dict[str, Any]) -> list[dict[str, Any]]:
    return [dict(state) for state in chain.values()]


@router.get("/health")
async def get_health(request: Request, problems_only: bool = False) -> dict[str, Any]:
    deps = request.app.state.deps
    repo = deps.repo
    now = utcnow()
    summary = repo.health_summary(now, today=now.strftime("%Y-%m-%d"))   # counters of an older day read as 0
    companies = [c.to_dict() for c in repo.company_health(problems_only=problems_only)]
    scheduler = await call_maybe_async(deps.scheduler_status) if deps.scheduler_status else {}
    if deps.ai_chain_status is not None:
        ai_chain = await call_maybe_async(deps.ai_chain_status)
    else:
        ai_chain = _chain_rows_from_store(summary.get("chain", {}))
    return {
        "scheduler": scheduler or {},
        "summary": summary,
        "companies": companies,
        "ai_chain": ai_chain or [],
        "ai_queue": summary.get("ai_queue", 0),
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
