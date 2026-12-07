"""Filter settings and remembered UI state."""
from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from jobportal.models import EMPLOYMENT_TYPES
from jobportal.pipeline.settings_model import EXPERIENCE_MODES, ROLE_ORDER, FilterSettings
from jobportal.store import utcnow
from jobportal.store.db import ts
from jobportal.web.deps import call_maybe_async
from jobportal.web.schemas import UiStateBody

router = APIRouter(prefix="/api")


def _settings_payload(request: Request, settings: FilterSettings) -> dict[str, Any]:
    deps = request.app.state.deps
    cfg = deps.config
    return {
        "settings": json.loads(settings.to_json()),
        "role_order": list(ROLE_ORDER),
        "experience_modes": list(EXPERIENCE_MODES),
        "employment_types": list(EMPLOYMENT_TYPES),
        "info": {
            "companies_csv": str(cfg.companies_csv),
            "ai_chain_yaml": str(cfg.ai_chain_yaml),
            "app_yaml": str(cfg.app_yaml),
            "companies_loaded": len(deps.repo.list_companies(only_active=True)),
        },
    }


@router.get("/settings")
def get_settings(request: Request) -> dict[str, Any]:
    return _settings_payload(request, request.app.state.deps.repo.get_filter_settings())


@router.put("/settings")
async def put_settings(request: Request) -> dict[str, Any]:
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=400, detail="body must be JSON")
    # The UI sends the whole object back; the wrapper from GET is accepted too.
    if isinstance(body, dict) and isinstance(body.get("settings"), dict):
        body = body["settings"]
    try:
        settings = FilterSettings.from_json(body)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    deps = request.app.state.deps
    if deps.apply_settings_change is not None:
        await call_maybe_async(deps.apply_settings_change, deps.repo, settings)
    else:
        deps.repo.set_filter_settings(settings, utcnow())
    return _settings_payload(request, deps.repo.get_filter_settings())


@router.get("/ui-state")
def get_ui_state(request: Request) -> dict[str, Any]:
    repo = request.app.state.deps.repo
    visit = repo.get_last_visit_at()
    return {"last_filters": repo.get_last_filters(), "last_visit_at": ts(visit) if visit else None,
            "server_now": ts(utcnow())}


@router.put("/ui-state")
def put_ui_state(body: UiStateBody, request: Request) -> dict[str, Any]:
    repo = request.app.state.deps.repo
    now = utcnow()
    if body.last_filters is not None:
        repo.set_last_filters(body.last_filters, now)
    if body.mark_all_seen:
        repo.set_last_visit_at(now)
    visit = repo.get_last_visit_at()
    return {"last_filters": repo.get_last_filters(), "last_visit_at": ts(visit) if visit else None,
            "server_now": ts(now)}
