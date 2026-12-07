"""Application configuration: config/app.yaml, the .env file and the paths derived from the project root."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values

_ALLOWED_HOSTS = ("127.0.0.1", "localhost")

# Cycle timing from PLAN.md section 8, in seconds after the cycle started.
DEFAULT_SOFT_DEADLINE_S = 10 * 60   # no new background work after this
DEFAULT_HARD_DEADLINE_S = 13 * 60   # no new work of any kind after this
DEFAULT_GRACE_S = 45                # in-flight work may finish this long after the hard deadline


def project_root() -> Path:
    """JOBPORTAL_HOME if set, else the repository root (this file is src/jobportal/config.py)."""
    override = os.environ.get("JOBPORTAL_HOME")
    return Path(override).resolve() if override else Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class AppConfig:
    root: Path
    host: str
    port: int
    cycle_minutes: int
    user_agent: str
    max_concurrency: int
    closed_job_retention_days: int
    db_path: Path
    companies_csv: Path
    ai_chain_path: Path
    reports_dir: Path
    logs_dir: Path
    company_tasks: int               # companies processed at the same time (the fetcher still caps requests)
    soft_deadline_s: float
    hard_deadline_s: float
    grace_s: float
    # Environment (real variables win over .env). Holds secrets: never log or print it.
    env: Mapping[str, str] = field(default_factory=dict, repr=False)

    @property
    def cycle_interval_s(self) -> float:
        return self.cycle_minutes * 60.0


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a mapping at the top level")
    return data


def _int(data: Mapping[str, Any], key: str, default: int, minimum: int = 1) -> int:
    value = data.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"app.yaml: {key} must be an integer >= {minimum}")
    return value


def _path(root: Path, value: Any) -> Path:
    p = Path(str(value))
    return p if p.is_absolute() else root / p


def load_env(root: Path, environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """Variables from root/.env overlaid by the real environment. os.environ itself is not modified."""
    merged = {k: v for k, v in dotenv_values(root / ".env", encoding="utf-8-sig").items() if v is not None}
    merged.update(os.environ if environ is None else environ)
    return merged


def load_config(root: Path | None = None, environ: Mapping[str, str] | None = None) -> AppConfig:
    """Read config/app.yaml (missing file or keys fall back to the plan's defaults) and .env."""
    root = (root or project_root()).resolve()
    cfg_dir = root / "config"
    data = _read_yaml(cfg_dir / "app.yaml")
    host = str(data.get("host", "127.0.0.1"))
    if host not in _ALLOWED_HOSTS:
        raise ValueError("app.yaml: host must be 127.0.0.1 (the dashboard is local only)")
    max_concurrency = _int(data, "max_concurrency", 16)
    cycle_minutes = _int(data, "cycle_minutes", 15)
    soft = float(data.get("soft_deadline_s", DEFAULT_SOFT_DEADLINE_S))
    hard = float(data.get("hard_deadline_s", DEFAULT_HARD_DEADLINE_S))
    if not 0 < soft <= hard < cycle_minutes * 60:
        raise ValueError("app.yaml: need 0 < soft_deadline_s <= hard_deadline_s < cycle length")
    return AppConfig(
        root=root,
        host=host,
        port=_int(data, "port", 8765, 1),
        cycle_minutes=cycle_minutes,
        user_agent=str(data.get("user_agent", "JobPortalLocal/1.0 (personal single-user job reader; checks every 15 min)")),
        max_concurrency=max_concurrency,
        closed_job_retention_days=_int(data, "closed_job_retention_days", 45),
        db_path=_path(root, data.get("db_path", "data/jobportal.db")),
        companies_csv=_path(root, data.get("companies_csv", "config/companies.csv")),
        ai_chain_path=_path(root, data.get("ai_chain", "config/ai_chain.yaml")),
        reports_dir=_path(root, data.get("reports_dir", "reports")),
        logs_dir=_path(root, data.get("logs_dir", "data/logs")),
        company_tasks=_int(data, "company_tasks", max_concurrency * 4),
        soft_deadline_s=soft,
        hard_deadline_s=hard,
        grace_s=float(data.get("grace_s", DEFAULT_GRACE_S)),
        env=load_env(root, environ),
    )
