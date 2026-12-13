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
    # Sync callables are run in a worker thread by call_maybe_async, so they must be thread-safe (see
    # web.wiring, which builds the real ones). Async callables run on the web server's event loop.
    # -> {"next_run_at": ISO|None, "is_running": bool, ...} (Scheduler.status())
    scheduler_status: Callable[[], Any] | None = None
    # asks the scheduler to start a cycle now (Scheduler.request_run_now is thread-safe); may return a dict
    request_run_now: Callable[[], Any] | None = None
    # -> list of dicts, one per chain entry: AIChain.status() rows {entry_key, entry, provider, model, state
    #    (healthy|cooling|unhealthy), cooldown_until (ISO), reason, calls_today, tokens_today, last_error}
    ai_chain_status: Callable[[], Any] | None = None
    # (repo, FilterSettings) -> dict. Must persist the settings itself (pipeline.cycle.apply_settings_change
    # does, together with re-checking stored jobs). When None the route calls that function directly.
    apply_settings_change: Callable[[Repository, Any], Any] | None = None
    # re-tests one chain entry by its entry_key; raises KeyError for an unknown key; may return a dict
    retest_ai_entry: Callable[[str], Any] | None = None
    # Zytheq (pipeline.zytheq). zytheq_status() -> {"enabled": bool, "problem": str, "paused": bool}; None is read
    # as "not set up". zytheq_candidates(force) -> [{"id", "name"}], raises ZytheqError with a text for the owner;
    # None while Zytheq is not set up. zytheq_wake() asks the worker to look at the outbox now (thread-safe).
    zytheq_status: Callable[[], Any] | None = None
    zytheq_candidates: Callable[[bool], Any] | None = None
    zytheq_wake: Callable[[], Any] | None = None
    # Folder with the company logos the app fetched (pipeline.logos); None = no logos are served.
    logos_dir: Path | None = None


async def call_maybe_async(fn: Callable[..., Any], *args: Any) -> Any:
    """Call a sync-or-async dependency without blocking the event loop."""
    if inspect.iscoroutinefunction(fn):
        return await fn(*args)
    result = await asyncio.to_thread(fn, *args)
    if inspect.isawaitable(result):
        result = await result
    return result
