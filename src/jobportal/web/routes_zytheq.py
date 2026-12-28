"""Zytheq: the jobs the owner chose in the feed go to his Zytheq inbox (pipeline.zytheq does the work), and the
filters he saved per candidate, whose new matches go there by themselves (pipeline.autosend).

The inbox address (with its key) never passes through here: the browser only names jobs and candidates, and
gets back counts, states and texts that pipeline.zytheq wrote without the address."""
from __future__ import annotations

import hashlib
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from jobportal.pipeline import autosend
from jobportal.pipeline.zytheq import ENV_NAME, MAX_CANDIDATES_PER_SEND, MAX_JOBS_PER_SEND, ZytheqError, queue_jobs
from jobportal.store import utcnow
from jobportal.web.deps import call_maybe_async

router = APIRouter(prefix="/api/zytheq")

CONFIRM_ABOVE = 200        # the send window asks a second time above this many jobs
_OFF = {"enabled": False, "problem": "", "paused": False}
_LETTER = {"waiting": "w", "sent": "s", "failed": "f"}


class CandidateIn(BaseModel):
    id: str = Field(min_length=1, max_length=120)
    name: str = Field(default="", max_length=120)


class SendBody(BaseModel):
    job_ids: list[int] = Field(min_length=1, max_length=MAX_JOBS_PER_SEND)       # jobs.id of the chosen postings
    candidates: list[CandidateIn] = Field(min_length=1, max_length=MAX_CANDIDATES_PER_SEND)
    force: bool = False        # also send the ones already sent to that candidate


class PresetBody(BaseModel):
    candidate: CandidateIn
    filter: dict[str, Any]                                     # the feed's filters as the feed stores them
    summary: list[str] = Field(default_factory=list, max_length=100)         # the same in words
    per_day: int = Field(default=autosend.PER_DAY_DEFAULT, ge=1, le=autosend.PER_DAY_MAX)


class PresetChange(BaseModel):
    enabled: bool | None = None
    per_day: int | None = Field(default=None, ge=1, le=autosend.PER_DAY_MAX)
    filter: dict[str, Any] | None = None
    summary: list[str] = Field(default_factory=list, max_length=100)


class RetryBody(BaseModel):
    ids: list[int] | None = Field(default=None, max_length=5000)                 # outbox rows; None = every failed one


def _status(deps: Any) -> dict[str, Any]:
    fn = getattr(deps, "zytheq_status", None)
    if fn is None:
        return dict(_OFF)
    try:
        out = fn()
    except Exception:  # noqa: BLE001 - the page must still load
        return dict(_OFF)
    return out if isinstance(out, dict) else dict(_OFF)


def _not_set_up(status: dict[str, Any]) -> str:
    return str(status.get("problem") or "") or (
        f"Zytheq is not set up yet. Add a {ENV_NAME} line to the .env file, then stop and start the app.")


@router.get("/state")
def get_state(request: Request) -> JSONResponse:
    """Whether Zytheq is set up, what is wrong if it is not, and how much is in the outbox."""
    deps = request.app.state.deps
    body = {**_status(deps), "env_name": ENV_NAME, "counts": deps.repo.outbox_counts(),
            "limits": {"jobs": MAX_JOBS_PER_SEND, "candidates": MAX_CANDIDATES_PER_SEND, "confirm_above": CONFIRM_ABOVE}}
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


@router.get("/candidates")
async def get_candidates(request: Request, refresh: int = 0) -> dict[str, Any]:
    """The people a job can be sent for, read from the inbox (kept a few minutes; refresh=1 asks again)."""
    deps = request.app.state.deps
    if deps.zytheq_candidates is None:
        raise HTTPException(status_code=503, detail=_not_set_up(_status(deps)))
    try:
        people = await call_maybe_async(deps.zytheq_candidates, bool(refresh))
    except ZytheqError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from None
    return {"candidates": people}


@router.post("/send")
def post_send(body: SendBody, request: Request) -> dict[str, Any]:
    """Queue the chosen jobs for the chosen candidates. Nothing leaves the PC in this call: the rows are written
    to the outbox and the worker is woken. Returns QueueResult plus the outbox counts."""
    deps = request.app.state.deps
    status = _status(deps)
    if not status.get("enabled"):
        raise HTTPException(status_code=503, detail=_not_set_up(status))
    result = queue_jobs(deps.repo, body.job_ids, [(c.id, c.name) for c in body.candidates], utcnow(), force=body.force)
    if deps.zytheq_wake is not None:
        deps.zytheq_wake()
    return {**asdict(result), "counts": deps.repo.outbox_counts()}


@router.get("/sent")
def get_sent(request: Request, job: int | None = None) -> Response:
    """The marks the feed puts on its rows. rows: [jobs.id, group key, candidate id, state, flag, sent at] with
    state w (waiting), s (sent) or f (failed); flag h = waiting for the description, u = sent but Zytheq did not
    know the candidate. candidates: {id: name}. With ?job=<id>: only that job and the same job in other places.
    Answers 304 while nothing changed (ETag)."""
    deps = request.app.state.deps
    repo = deps.repo
    status = _status(deps)
    seed = f"{repo.outbox_stamp()}|{job}|{status.get('enabled')}|{status.get('problem')}|{status.get('paused')}"
    etag = '"' + hashlib.sha1(seed.encode()).hexdigest()[:16] + '"'
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers={"ETag": etag})
    names: dict[str, str] = {}
    rows: list[list[Any]] = []
    for mark in repo.outbox_marks(job):
        names[mark["cid"]] = mark["name"]
        flag = "h" if mark["held"] else ("u" if mark["status"] == "sent" and mark["assigned"] is False else "")
        rows.append([mark["job"], mark["group"], mark["cid"], _LETTER.get(mark["status"], "w"), flag, mark["sent_at"]])
    body = {**status, "counts": repo.outbox_counts(), "candidates": names, "rows": rows}
    return JSONResponse(body, headers={"ETag": etag, "Cache-Control": "no-cache"})


@router.get("/outbox")
def get_outbox(request: Request) -> JSONResponse:
    """For the outbox window: what failed (and why), what is waiting, and the latest that went through."""
    deps = request.app.state.deps
    repo = deps.repo
    body = {
        **_status(deps), "counts": repo.outbox_counts(),
        "failed": [r.to_dict() for r in repo.outbox_list(status="failed", limit=200)],
        "waiting": [r.to_dict() for r in repo.outbox_list(status="waiting", limit=200)],
        "sent": [r.to_dict() for r in repo.outbox_list(status="sent", limit=50)],
    }
    return JSONResponse(body, headers={"Cache-Control": "no-store"})


@router.post("/retry")
def post_retry(body: RetryBody, request: Request) -> dict[str, Any]:
    """Failed sends go back to waiting, and everything that is waiting for its next try is tried now."""
    deps = request.app.state.deps
    now = utcnow()
    requeued = deps.repo.outbox_requeue_failed(now, body.ids)
    deps.repo.outbox_hurry(now)
    if deps.zytheq_wake is not None:
        deps.zytheq_wake()
    return {"requeued": requeued, "counts": deps.repo.outbox_counts()}


# --------------------------------------------------------------------------- automatic sending

def _presets(deps: Any) -> dict[str, Any]:
    return {"presets": autosend.describe(deps.repo, utcnow()),
            "limits": {"per_day": autosend.PER_DAY_DEFAULT, "per_day_max": autosend.PER_DAY_MAX}}


@router.get("/presets")
def get_presets(request: Request) -> JSONResponse:
    """The saved filters, each with how many jobs it sent today and in all."""
    return JSONResponse(_presets(request.app.state.deps), headers={"Cache-Control": "no-store"})


@router.post("/presets")
def post_preset(body: PresetBody, request: Request) -> dict[str, Any]:
    """Save the filter for a candidate and turn it on. Only jobs found from now on are sent."""
    deps = request.app.state.deps
    status = _status(deps)
    if not status.get("enabled"):
        raise HTTPException(status_code=503, detail=_not_set_up(status))
    try:
        autosend.create(deps.repo, body.candidate.id, body.candidate.name, body.filter, body.summary, body.per_day, utcnow())
    except autosend.PresetError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return _presets(deps)


@router.put("/presets/{preset_id}")
def put_preset(preset_id: int, body: PresetChange, request: Request) -> dict[str, Any]:
    """Turn a saved filter on or off, change its number of jobs a day, or give it another filter."""
    deps = request.app.state.deps
    try:
        found = autosend.update(deps.repo, preset_id, utcnow(), enabled=body.enabled, per_day=body.per_day,
                                raw_filter=body.filter, summary=body.summary)
    except autosend.PresetError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    if not found:
        raise HTTPException(status_code=404, detail="This saved filter was removed.")
    return _presets(deps)


@router.delete("/presets/{preset_id}")
def delete_preset(preset_id: int, request: Request) -> dict[str, Any]:
    """Remove a saved filter. What it sent stays sent."""
    deps = request.app.state.deps
    autosend.remove(deps.repo, preset_id, utcnow())
    return _presets(deps)
