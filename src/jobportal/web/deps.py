"""Everything the dashboard needs from the rest of the app, injected by the caller that creates it."""
from __future__ import annotations

import asyncio
import inspect
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from jobportal.store import Repository


@dataclass
class ConfigInfo:
    """Paths shown on the Settings page (the company list and AI chain are files, not editable here)."""
    companies_csv: Path = Path("config/companies.csv")
    ai_chain_yaml: Path = Path("config/ai_chain.yaml")
    app_yaml: Path = Path("config/app.yaml")


@dataclass
class Deps:
    repo: Repository
    config: ConfigInfo = field(default_factory=ConfigInfo)
    # -> {"next_run_at": ISO|None, "is_running": bool, ...}; sync or async
    scheduler_status: Callable[[], Any] | None = None
    # asks the scheduler to start a cycle now; sync or async; may return a dict
    request_run_now: Callable[[], Any] | None = None
    # -> list of dicts, one per chain entry (entry_key, provider, model, healthy, reason, ...); sync or async
    ai_chain_status: Callable[[], Any] | None = None
    # pipeline.cycle.apply_settings_change(repo, settings): persists and re-checks stored jobs; sync or async
    apply_settings_change: Callable[[Repository, Any], Any] | None = None
    # re-tests one chain entry by key; sync or async; may return a dict
    retest_ai_entry: Callable[[str], Any] | None = None


async def call_maybe_async(fn: Callable[..., Any], *args: Any) -> Any:
    """Call a sync-or-async dependency without blocking the event loop."""
    if inspect.iscoroutinefunction(fn):
        return await fn(*args)
    result = await asyncio.to_thread(fn, *args)
    if inspect.isawaitable(result):
        result = await result
    return result
