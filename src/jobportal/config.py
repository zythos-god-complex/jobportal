"""Application configuration: config/app.yaml, the .env file and the paths derived from the project root."""
from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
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
class ShowSince:
    """The one-time "show postings from this day on" cutoff (app.yaml: show_posted_since).
    day is the calendar day the owner typed; start_utc is the start of that day in the PC's local time zone,
    converted to UTC."""
    day: date
    start_utc: datetime


def posted_on_or_after(posted_at: datetime | None, since: ShowSince | None) -> bool:
    """True when the posting's OWN date is on or after the cutoff. False without a cutoff or without a date.

    A date at exactly 00:00:00 UTC is how sources that only give a day (Workday, Oracle, iCIMS classic, ...)
    arrive: it is compared by calendar day, so the whole day counts. Every other time is a real timestamp and
    is compared with the local start of the day. Naive values are taken as UTC."""
    if since is None or posted_at is None:
        return False
    posted = posted_at if posted_at.tzinfo else posted_at.replace(tzinfo=timezone.utc)
    posted = posted.astimezone(timezone.utc)
    if (posted.hour, posted.minute, posted.second, posted.microsecond) == (0, 0, 0, 0):
        return posted.date() >= since.day
    return posted >= since.start_utc


SHOW_SINCE_GRACE_DAYS = 2    # the cutoff stops working this many days after its day (it is a one-time thing)
DEFAULT_FIRST_LOOK_DAYS = 2  # app.yaml first_look_days
MAX_FIRST_LOOK_DAYS = 14     # a larger window would turn a first look into a flood


def active_show_since(since: ShowSince | None, today: date | None = None) -> ShowSince | None:
    """The cutoff while it is still worth using, else None. show_posted_since is meant for "today's postings, once":
    two days after the chosen day it is ignored (even if the owner forgot to blank it), so companies added later
    get the normal "new since first look" behaviour. `today` is the PC's local date (injectable)."""
    if since is None:
        return None
    return since if (today or date.today()) <= since.day + timedelta(days=SHOW_SINCE_GRACE_DAYS) else None


def _show_since(value: Any) -> ShowSince | None:
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, datetime):
        day = value.date()
    elif isinstance(value, date):          # YAML turns an unquoted 2026-12-08 into a date
        day = value
    elif isinstance(value, str):
        try:
            day = datetime.strptime(value.strip(), "%Y-%m-%d").date()
        except ValueError:
            raise ValueError("app.yaml: show_posted_since must be a date like 2026-12-08 (or empty)") from None
    else:
        raise ValueError("app.yaml: show_posted_since must be a date like 2026-12-08 (or empty)")
    try:
        start = datetime.combine(day, time.min).astimezone(timezone.utc)   # naive = PC local time
    except (OverflowError, OSError, ValueError):
        raise ValueError("app.yaml: show_posted_since is out of range") from None
    return ShowSince(day=day, start_utc=start)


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
    # One-time backfill (README: "Show today's postings once"); None = off.
    show_posted_since: ShowSince | None = None
    # Most tokens a day the AI may spend on sorting job titles (the rest of the free allowance is for reading
    # descriptions). 0 = no cap.
    title_ai_tokens_per_day: int = 150_000
    # A company's first look: postings whose own date is at most this many days older than that first look
    # count as new (README: "A new company's recent postings"). 0 = off, everything found then is silent.
    first_look_days: int = DEFAULT_FIRST_LOOK_DAYS
    # Company logos in the dashboard, fetched once per company from a free logo service (README: "Company logos").
    company_logos: bool = True
    # Look, slowly and one company at a time, for the career sites of companies that have none in the file or whose
    # source stopped working (README: "Companies without a career site").
    find_sources: bool = True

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
    company_logos = data.get("company_logos", True)
    if not isinstance(company_logos, bool):
        raise ValueError("app.yaml: company_logos must be true or false")
    find_sources = data.get("find_sources", True)
    if not isinstance(find_sources, bool):
        raise ValueError("app.yaml: find_sources must be true or false")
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
        show_posted_since=active_show_since(_show_since(data.get("show_posted_since"))),
        title_ai_tokens_per_day=_int(data, "title_ai_tokens_per_day", 150_000, 0),
        first_look_days=min(_int(data, "first_look_days", DEFAULT_FIRST_LOOK_DAYS, 0), MAX_FIRST_LOOK_DAYS),
        company_logos=company_logos,
        find_sources=find_sources,
    )
