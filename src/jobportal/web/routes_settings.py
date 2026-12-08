"""Filter settings and remembered UI state."""
from __future__ import annotations

import asyncio
import dataclasses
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

_SETTINGS_KEYS = {"roles", "experience_min", "experience_max", "experience_mode", "job_types_shown",
                  "hide_no_sponsorship", "show_us_person_only"}
_ROLE_KEYS = {"include", "exclude", "include_requires", "exclude_unless"}
_MAX_PHRASES = 300
_MAX_PHRASE_CHARS = 120


def _check_shape(body: Any) -> None:
    """Reject what FilterSettings.from_json would silently ignore (typos) or accept at absurd size."""
    if not isinstance(body, dict):
        raise ValueError("settings must be a JSON object")
    unknown = set(body) - _SETTINGS_KEYS
    if unknown:
        raise ValueError(f"unknown settings: {sorted(unknown)}")
    roles = body.get("roles")
    if roles is None:
        return
    if not isinstance(roles, dict):
        raise ValueError("roles must be an object")
    for role, rule in roles.items():
        if not isinstance(rule, dict):
            raise ValueError(f"role {role} must be an object")
        unknown = set(rule) - _ROLE_KEYS
        if unknown:
            raise ValueError(f"role {role}: unknown keys {sorted(unknown)}")
        for key in ("include", "exclude"):
            phrases = rule.get(key, [])
            if not isinstance(phrases, list):
                raise ValueError(f"role {role}: {key} must be a list")
            if len(phrases) > _MAX_PHRASES or any(isinstance(p, str) and len(p) > _MAX_PHRASE_CHARS for p in phrases):
                raise ValueError(f"role {role}: {key} is too long (at most {_MAX_PHRASES} phrases of {_MAX_PHRASE_CHARS} characters)")


_ROLE_COUNTS_SQL = ("SELECT role, COUNT(DISTINCT group_key) AS n FROM jobs "
                    "WHERE state = 'open' AND shown = 1 AND role IS NOT NULL GROUP BY role")
_REGISTRY_KEY = "registry_load"      # stored by registry.loader


def _role_counts(repo: Any) -> dict[str, int]:
    """Feed rows (collapsed postings) per role, so Settings can show which roles are doing any work."""
    counts = {role: 0 for role in ROLE_ORDER}
    for r in repo.db.read().execute(_ROLE_COUNTS_SQL).fetchall():
        counts[r["role"]] = int(r["n"])
    return counts


def _applied_json(applied: Any) -> dict[str, Any] | None:
    """What apply_settings_change reported, as a plain dict: rechecked, changed, refetch_queued,
    details_requested, roles_changed, needs_run (+ run_requested when the web wiring started a check)."""
    if isinstance(applied, dict):
        return dict(applied)
    if dataclasses.is_dataclass(applied) and not isinstance(applied, type):
        out = dataclasses.asdict(applied)
        out["needs_run"] = bool(getattr(applied, "needs_run", False))
        return out
    return None


def _settings_payload(request: Request, settings: FilterSettings) -> dict[str, Any]:
    deps = request.app.state.deps
    cfg = deps.config
    counts = deps.repo.db.read().execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(enabled), 0) AS enabled FROM companies WHERE in_csv = 1").fetchone()
    registry = deps.repo.get_setting(_REGISTRY_KEY) or {}
    if not isinstance(registry, dict):
        registry = {}
    return {
        "settings": json.loads(settings.to_json()),
        "role_order": list(ROLE_ORDER),
        "experience_modes": list(EXPERIENCE_MODES),
        "employment_types": list(EMPLOYMENT_TYPES),
        "info": {
            "companies_csv": str(cfg.companies_csv),
            "ai_chain_yaml": str(cfg.ai_chain_yaml),
            "app_yaml": str(cfg.app_yaml),
            "companies_loaded": int(counts["enabled"]),
            "companies_total": int(counts["total"]),
            "registry_row_problems": len(registry.get("errors") or []),
            "registry_ok": registry.get("ok"),
            "registry_fatal": registry.get("fatal"),
            "registry_loaded_at": registry.get("loaded_at"),
        },
        "role_counts": _role_counts(deps.repo),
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
        _check_shape(body)
        settings = FilterSettings.from_json(body)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    deps = request.app.state.deps
    # apply_settings_change is the single owner of persistence: it stores the settings and re-checks the stored
    # jobs in one transaction. The route never writes them itself, so there is no double write and no path
    # that skips the save.
    if deps.apply_settings_change is not None:
        applied = await call_maybe_async(deps.apply_settings_change, deps.repo, settings)
    else:
        from jobportal.pipeline.cycle import apply_settings_change   # no scheduler wired (tests): same persistence
        applied = await asyncio.to_thread(apply_settings_change, deps.repo, settings)
    payload = _settings_payload(request, deps.repo.get_filter_settings())
    applied_json = _applied_json(applied)
    if applied_json is not None:
        payload["applied"] = applied_json
    return payload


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
