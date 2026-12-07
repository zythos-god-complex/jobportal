"""Feed, change polling and job detail."""
from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse

from jobportal.store import FeedFilters
from jobportal.store.db import parse_ts
from jobportal.web.schemas import feed_row_json, job_detail_json

router = APIRouter(prefix="/api")

# Timestamps have whole-second resolution, so re-send the last couple of seconds; the client merges by key.
_SINCE_OVERLAP = timedelta(seconds=2)


def _run_info(repo: Any) -> dict[str, Any]:
    last = repo.last_run()
    return {"run_id": last.id if last else None, "running": repo.running_run() is not None}


@router.get("/feed")
def get_feed(request: Request) -> Response:
    """The whole shown feed (US-person-flagged rows included, marked). Filtering happens in the browser."""
    repo = request.app.state.deps.repo
    stamp = repo.feed_stamp(include_us_person=True)
    etag = '"' + hashlib.sha1(f"{stamp['count']}|{stamp['last_change']}".encode()).hexdigest()[:16] + '"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    rows = repo.feed(FeedFilters(include_us_person=True))
    body = {"stamp": stamp, "rows": [feed_row_json(r) for r in rows], **_run_info(repo)}
    return JSONResponse(body, headers={"ETag": etag, "Cache-Control": "no-cache"})


@router.get("/changes")
def get_changes(request: Request, since: str = "", count: int | None = None) -> dict[str, Any]:
    """Cheap poll. `since` is the stamp.last_change and `count` the stamp.count the client last saw (a job that
    closes lowers the count without raising last_change, so both are compared). Returns the new stamp and, only
    when something changed, the changed rows plus every current group key so the client can drop closed jobs."""
    repo = request.app.state.deps.repo
    stamp = repo.feed_stamp(include_us_person=True)
    out: dict[str, Any] = {"stamp": stamp, **_run_info(repo), "changed": False, "full": False,
                           "rows": [], "keys": []}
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
