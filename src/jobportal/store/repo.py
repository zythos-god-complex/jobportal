"""Repository: every read and write the pipeline and the dashboard need. No other module writes SQL.

Conventions:
- `now` is always passed in (tz-aware datetime; naive is taken as UTC) so callers control the clock.
- Timestamps are stored as UTC text; Repository returns datetimes for pipeline-facing rows and
  ISO strings for dashboard-facing rows (FeedRow, CompanyHealth, RunRow) so they serialise to JSON directly.
- Each public method is one transaction. Calling several methods inside `with repo.transaction():`
  makes them one atomic unit.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import zlib
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any

from jobportal.classify.facts import Facts
from jobportal.config import ShowSince
from jobportal.models import (
    STATUS_NEEDS_REVIEW,
    STATUS_WORKING,
    Company,
    ConditionalState,
    JobListing,
    Source,
)
from jobportal.pipeline.decision import Decision
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.store import queries
from jobportal.store.db import Database, parse_ts, ts, ts_opt, utcnow

log = logging.getLogger(__name__)

COOLOFF_LADDER_MINUTES = (15, 30, 60, 120, 240, 360)   # PLAN.md section 8
FAILURE_REVIEW_AFTER = timedelta(hours=2)               # repeated errors -> needs review
CLOSE_AFTER_MISSES = 2                                  # PLAN.md section 9
US_PERSON_REASON = "US persons only"
FILTERS_KEY = "filters"
LAST_VISIT_KEY = "last_visit_at"
LAST_FILTERS_KEY = "last_filters"
_CHUNK = 500


# --------------------------------------------------------------------------- helpers

def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def _list(text: str | None) -> list[Any]:
    if not text:
        return []
    try:
        value = json.loads(text)
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def _obj(text: str | None) -> dict[str, Any]:
    if not text:
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        return {}
    return value if isinstance(value, dict) else {}


def _json_safe(value: Mapping[str, Any] | None) -> dict[str, Any]:
    """Adapter extras must survive a JSON round trip; anything that does not (datetimes, sets) is stringified."""
    return json.loads(json.dumps(dict(value or {}), ensure_ascii=False, default=str))


def _chunks(items: Sequence[Any], size: int = _CHUNK) -> Iterator[Sequence[Any]]:
    for start in range(0, len(items), size):
        yield items[start:start + size]


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _compress(text: str) -> bytes:
    return zlib.compress(text.encode("utf-8"), 6)


def _decompress(blob: bytes | None) -> str | None:
    return None if blob is None else zlib.decompress(blob).decode("utf-8")


def _facts_from(text: str | None) -> Facts | None:
    if not text:
        return None
    try:
        return Facts.from_json(text)
    except (ValueError, TypeError):
        log.warning("unreadable facts_json ignored")
        return None


# --------------------------------------------------------------------------- row types

@dataclass
class CompanyRow:
    id: int
    csv_key: str
    name: str
    groups: list[str]
    website: str
    careers_url: str
    ats_type: str
    ats_id: str
    ats_from_csv: bool
    notes: str
    enabled: bool
    is_delayed_source: bool
    status: str
    status_reason: str
    state: str                       # new | baselining | live
    baseline_at: datetime | None
    last_success_at: datetime | None
    last_attempt_at: datetime | None
    consecutive_failures: int
    failing_since: datetime | None
    cooloff_until: datetime | None
    last_error: str
    open_jobs_seen: int | None
    etag: str | None
    last_modified: str | None
    last_sweep_at: datetime | None
    last_probe_at: datetime | None

    @classmethod
    def from_row(cls, r: sqlite3.Row) -> CompanyRow:
        return cls(
            id=r["id"], csv_key=r["csv_key"], name=r["name"], groups=[str(g) for g in _list(r["groups"])],
            website=r["website"], careers_url=r["careers_url"], ats_type=r["ats_type"], ats_id=r["ats_id"],
            ats_from_csv=bool(r["ats_from_csv"]), notes=r["notes"], enabled=bool(r["enabled"]),
            is_delayed_source=bool(r["is_delayed_source"]), status=r["status"], status_reason=r["status_reason"],
            state=r["state"], baseline_at=parse_ts(r["baseline_at"]), last_success_at=parse_ts(r["last_success_at"]),
            last_attempt_at=parse_ts(r["last_attempt_at"]), consecutive_failures=r["consecutive_failures"],
            failing_since=parse_ts(r["failing_since"]), cooloff_until=parse_ts(r["cooloff_until"]),
            last_error=r["last_error"], open_jobs_seen=r["open_jobs_seen"], etag=r["etag"],
            last_modified=r["last_modified"], last_sweep_at=parse_ts(r["last_sweep_at"]),
            last_probe_at=parse_ts(r["last_probe_at"]),
        )

    def to_source(self) -> Source:
        return Source(company=self.name, ats_id=self.ats_id, careers_url=self.careers_url)

    def conditional_state(self) -> ConditionalState:
        return ConditionalState(etag=self.etag, last_modified=self.last_modified)


def source_label(ats_type: str, ats_id: str) -> str:
    """What companies.csv says about a row's source, as stored in companies.found_for."""
    return f"{ats_type}|{ats_id}" if ats_type else "none"


@dataclass
class SyncResult:
    added: int = 0
    updated: int = 0
    removed: int = 0        # rows no longer in the CSV (kept in the DB, no longer checked)
    ats_changed: int = 0    # rows whose effective ats_type/ats_id changed (re-baselined)


@dataclass
class SeenResult:
    new_ids: list[str] = field(default_factory=list)       # not seen before, live company, not old: candidates to show
    old_ids: list[str] = field(default_factory=list)       # not seen before but posted before baseline (or baseline run)
    reopened_ids: list[str] = field(default_factory=list)  # closed jobs that reappeared (never "new")


@dataclass
class ClosureResult:
    closed: list[str] = field(default_factory=list)
    missing: int = 0                # open jobs absent from this listing (miss_count incremented)
    skipped: str | None = None      # reason nothing was done (incomplete or empty listing)


@dataclass
class SeenTitle:
    company_id: int
    job_id: str
    title: str
    posted_at: datetime | None
    group_key: str | None


@dataclass
class JobUpsert:
    """Everything insert_or_update_job needs. Build with JobUpsert.from_pipeline in the common case."""
    company_id: int
    job_id: str
    url: str
    title: str
    group_key: str
    source_family: str = ""
    role: str | None = None
    role_keyword: str | None = None
    locations: list[str] = field(default_factory=list)
    countries: list[str] = field(default_factory=list)
    location_status: str | None = None
    workplace: str | None = None
    employment_type: str | None = None
    department: str | None = None
    posted_at: datetime | None = None
    shown: bool = False
    hidden_reasons: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    details_fetched: bool = False
    facts: Facts | None = None
    ai_state: str | None = None          # None keeps the stored value (new rows: "not_needed")
    ai_model: str | None = None
    description: str | None = None       # stored (compressed) only if shown
    extra: dict[str, Any] = field(default_factory=dict)   # JobListing.extra, needed for later detail/liveness calls
    ats_group_key: str | None = None     # JobListing.group_key (the ATS's own shared id), not the prefixed group_key
    backfilled: bool = False             # shown through the show_posted_since backfill; never cleared once set

    @classmethod
    def from_pipeline(cls, company_id: int, listing: JobListing, decision: Decision, group_key: str,
                      source_family: str, facts: Facts | None = None, description: str | None = None,
                      ) -> JobUpsert:
        loc = decision.location
        locations = list(loc.us_locations) if loc and loc.status == "us" and loc.us_locations else list(listing.locations)
        return cls(
            company_id=company_id, job_id=listing.job_id, url=listing.url, title=listing.title,
            group_key=group_key, source_family=source_family, role=decision.role,
            role_keyword=decision.role_keyword, locations=locations, countries=list(listing.countries),
            location_status=loc.status if loc else None, workplace=listing.workplace,
            employment_type=(facts.job_type if facts and facts.job_type else listing.employment_type),
            department=listing.department, posted_at=listing.posted_at, shown=decision.show,
            hidden_reasons=list(decision.hidden_reasons), labels=list(decision.labels),
            details_fetched=facts is not None, facts=facts, ai_state=facts.ai_state if facts else None,
            description=description, extra=dict(listing.extra), ats_group_key=listing.group_key,
        )


@dataclass
class JobRow:
    id: int
    company_id: int
    job_id: str
    url: str
    title: str
    role: str | None
    role_keyword: str | None
    locations: list[str]
    countries: list[str]
    location_status: str | None
    workplace: str | None
    employment_type: str | None
    department: str | None
    posted_at: datetime | None
    first_seen_at: datetime
    last_seen_at: datetime
    last_checked_at: datetime | None
    group_key: str
    source_family: str
    facts: Facts | None
    ai_state: str
    ai_model: str | None
    ai_attempts: int
    details_fetched: bool
    shown: bool
    hidden_reasons: list[str]
    labels: list[str]
    has_description: bool
    description: str | None          # only loaded when asked for
    state: str
    closed_at: datetime | None
    company_name: str
    company_groups: list[str]
    company_ats_type: str
    company_baseline_at: datetime | None
    company_is_delayed: bool
    extra: dict[str, Any]            # the JobListing.extra stored when the job was found
    ats_group_key: str | None
    backfilled: bool = False         # shown through the show_posted_since backfill (company_baseline_at is then None)

    @classmethod
    def from_row(cls, r: sqlite3.Row, with_description: bool) -> JobRow:
        blob = r["description_compressed"]
        return cls(
            id=r["id"], company_id=r["company_id"], job_id=r["job_id"], url=r["url"], title=r["title"],
            role=r["role"], role_keyword=r["role_keyword"], locations=[str(x) for x in _list(r["locations"])],
            countries=[str(x) for x in _list(r["countries"])], location_status=r["location_status"],
            workplace=r["workplace"], employment_type=r["employment_type"], department=r["department"],
            posted_at=parse_ts(r["posted_at"]), first_seen_at=parse_ts(r["first_seen_at"]) or utcnow(),
            last_seen_at=parse_ts(r["last_seen_at"]) or utcnow(), last_checked_at=parse_ts(r["last_checked_at"]),
            group_key=r["group_key"], source_family=r["source_family"], facts=_facts_from(r["facts_json"]),
            ai_state=r["ai_state"], ai_model=r["ai_model"], ai_attempts=r["ai_attempts"],
            details_fetched=bool(r["details_fetched"]), shown=bool(r["shown"]),
            hidden_reasons=[str(x) for x in _list(r["hidden_reasons"])], labels=[str(x) for x in _list(r["labels"])],
            has_description=blob is not None, description=_decompress(blob) if with_description else None,
            state=r["state"], closed_at=parse_ts(r["closed_at"]), company_name=r["company_name"],
            company_groups=[str(x) for x in _list(r["company_groups"])], company_ats_type=r["company_ats_type"],
            # A backfilled job was posted before its company's baseline by definition and must never be hidden as "old"
            # again. Dropping the baseline here covers every decide() caller (AI worker included), also after the
            # show_posted_since setting expires or is blanked.
            company_baseline_at=None if r["backfilled"] else parse_ts(r["company_baseline_at"]),
            backfilled=bool(r["backfilled"]), company_is_delayed=bool(r["company_is_delayed"]),
            extra=_obj(r["extra"]), ats_group_key=r["ats_group_key"],
        )

    def to_listing(self) -> JobListing:
        """Rebuild a JobListing from the stored row, extra included, so adapters can fetch details or check the
        job again after a restart. Description only if it was loaded."""
        return JobListing(
            job_id=self.job_id, title=self.title, url=self.url, locations=list(self.locations),
            countries=list(self.countries), posted_at=self.posted_at, group_key=self.ats_group_key,
            employment_type=self.employment_type, workplace=self.workplace, department=self.department,
            description=self.description, extra=dict(self.extra),
        )

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["facts"] = asdict(self.facts) if self.facts else None
        out.pop("extra", None)           # adapter internals: not for the dashboard
        for key in ("posted_at", "first_seen_at", "last_seen_at", "last_checked_at", "closed_at", "company_baseline_at"):
            value = out[key]
            out[key] = value.isoformat() if value else None
        return out


@dataclass
class GroupMember:
    id: int
    url: str
    locations: list[str]
    countries: list[str]


@dataclass
class JobDetail:
    job: JobRow                      # description loaded
    members: list[GroupMember]       # every open posting in the same group (includes this one)
    locations: list[str]             # merged, de-duplicated across members


@dataclass
class FeedFilters:
    """All optional. Lists mean "any of". The dashboard normally loads everything and filters client side;
    these exist for the API and for tests of the grouping."""
    roles: Sequence[str] = ()
    groups: Sequence[str] = ()                 # company groups, e.g. "fortune500"
    company_ids: Sequence[int] = ()
    workplaces: Sequence[str] = ()
    job_types: Sequence[str] = ()              # employment types; "not_stated" matches jobs with none
    exp_min: int | None = None                 # stated minimum years must be within [exp_min, exp_max]
    exp_max: int | None = None
    exp_include_unstated: bool = True
    hide_no_sponsorship: bool = False
    include_us_person: bool = False            # also list jobs hidden only for "US persons only"
    search: str = ""                           # words; each must match title, company or location
    updated_since: datetime | None = None      # only groups with a member changed after this
    first_seen_after: datetime | None = None   # only postings the app first saw at or after this
    limit: int | None = None
    offset: int = 0


@dataclass
class FeedRow:
    id: int                          # representative job (earliest seen in the group): use for /job/<id>
    company_id: int
    company_name: str
    company_groups: list[str]
    is_delayed_source: bool
    ats_type: str
    title: str
    url: str
    role: str | None
    role_keyword: str | None
    locations: list[str]             # merged over group members, US locations first as stored
    member_count: int
    members: list[GroupMember]
    workplace: str | None
    employment_type: str | None
    min_years: int | None
    max_years: int | None
    sponsorship: str | None
    labels: list[str]
    ai_state: str
    location_status: str | None
    us_person_hidden: bool
    posted_at: str | None
    first_seen_at: str               # ISO UTC; compare with last_visit_at for the NEW mark
    group_key: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CompanyHealth:
    id: int
    name: str
    groups: list[str]
    status: str
    status_reason: str
    ats_type: str
    ats_id: str
    state: str
    enabled: bool
    is_delayed_source: bool
    careers_url: str
    baseline_at: str | None
    last_success_at: str | None
    last_attempt_at: str | None
    open_jobs_seen: int | None
    matches: int
    consecutive_failures: int
    cooloff_until: str | None
    last_error: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RunRow:
    id: int
    kind: str
    started_at: str
    finished_at: str | None
    duration_s: float | None
    requests: int
    not_modified: int
    companies_checked: int
    new_jobs: int
    matches: int
    errors: int
    deadline_hit: bool
    carried_over: list[Any]
    notes: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ChainEntryState:
    entry_key: str
    healthy: bool = True
    reason: str = ""
    unhealthy_until: datetime | None = None
    cooldown_until: datetime | None = None
    fail_streak: int = 0
    calls_today: int = 0
    tokens_today: int = 0
    day: str = ""

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out["unhealthy_until"] = ts_opt(self.unhealthy_until)
        out["cooldown_until"] = ts_opt(self.cooldown_until)
        return out


@dataclass
class OutboxRow:
    """One chosen job for one Zytheq candidate (table zytheq_outbox, see pipeline.zytheq)."""
    id: int
    job_key: str                     # the id sent to Zytheq
    job_pk: int                      # jobs.id of the posting that was chosen
    company_name: str
    title: str
    url: str
    candidate_id: str
    candidate_name: str
    status: str                      # waiting | sent | failed
    attempts: int
    next_try_at: datetime | None     # not before this (a failed try backs off; a held row is looked at again)
    hold_until: datetime | None      # waiting for the job's description until then
    last_error: str
    assigned: bool | None            # Zytheq's answer: the candidate was recognised
    duplicate: bool | None           # Zytheq's answer: it already had this job for this candidate
    created_at: str
    updated_at: str
    sent_at: str | None
    preset_id: int | None = None     # the saved filter that sent it (pipeline.autosend); None = sent by hand
    payload: dict[str, Any] | None = None    # the request body; only loaded when asked for

    def to_dict(self) -> dict[str, Any]:
        out = asdict(self)
        out.pop("payload", None)
        out["next_try_at"] = ts_opt(self.next_try_at)
        out["hold_until"] = ts_opt(self.hold_until)
        return out


_OUTBOX_COLS = ("id, job_key, job_pk, company_name, title, url, candidate_id, candidate_name, status, attempts, "
                "next_try_at, hold_until, last_error, assigned, duplicate, created_at, updated_at, sent_at, preset_id")
OUTBOX_STATUSES = ("waiting", "sent", "failed")


COVERAGE_COLUMNS = (
    "name", "groups", "status", "status_reason", "ats_type", "ats_id", "state", "enabled", "delayed_source",
    "last_success_at", "last_attempt_at", "open_jobs_seen", "matches", "consecutive_failures", "careers_url",
)
EVIDENCE_COLUMNS = (
    "name", "groups", "website", "careers_url", "ats_type", "ats_id", "status", "status_reason", "recorded_at",
    "page_url", "redirect_chain", "pattern", "snippet", "evidence_ats_type", "evidence_ats_id", "probe_ok",
    "probe_reason", "probe_job_count", "outcome",
)

_RUN_FIELDS = {"finished_at", "duration_s", "requests", "not_modified", "companies_checked", "new_jobs",
               "matches", "errors", "deadline_hit", "carried_over", "notes"}


# --------------------------------------------------------------------------- repository

class Repository:
    def __init__(self, db: Database):
        self.db = db
        # The one-time backfill cutoff (config show_posted_since). Set by AppRuntime from the config; every
        # place that runs decide() reads it here so a backfilled job is not hidden again as "old".
        self.show_posted_since: ShowSince | None = None
        # The first-look window (config first_look_days): a posting dated at most this long before its company's
        # first look counts as new. Set by AppRuntime; read wherever show_posted_since is read. Zero = off.
        self.first_look_window: timedelta = timedelta(0)
        # True while an AI chain is running: new titles that match no phrase are queued for it (title_pending).
        self.title_ai: bool = False

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Group several repository calls into one atomic transaction."""
        with self.db.write() as conn:
            yield conn

    def _rows(self, sql: str, params: Sequence[Any] | Mapping[str, Any] = ()) -> list[sqlite3.Row]:
        return self.db.read().execute(sql, params).fetchall()

    def _row(self, sql: str, params: Sequence[Any] | Mapping[str, Any] = ()) -> sqlite3.Row | None:
        return self.db.read().execute(sql, params).fetchone()

    # ----- companies: registry sync -------------------------------------------------

    def upsert_companies_from_csv_rows(self, rows: Sequence[Company], now: datetime) -> SyncResult:
        """Sync registry rows. Existing rows keep state, baseline, evidence and counters.

        A row is matched by its CSV key; if the user edited ats_type/ats_id the row is matched by name
        and effective ATS instead, so history is not lost. A filled-in ats_type/ats_id in the CSV always
        wins over detection. Rows no longer in the CSV get in_csv=0 (not checked; jobs stay).
        """
        now_s = ts(now)
        result = SyncResult()
        with self.db.write() as c:
            existing = {r["csv_key"]: r for r in c.execute("SELECT * FROM companies")}
            incoming_keys = {row.key for row in rows}
            claimed: set[int] = set()
            seen_keys: set[str] = set()
            for row in rows:
                if row.key in seen_keys:
                    continue  # duplicate CSV row
                seen_keys.add(row.key)
                rec = existing.get(row.key)
                if rec is None:
                    rec = self._match_edited_row(existing, incoming_keys, claimed, row)
                if rec is not None and rec["id"] in claimed:
                    continue
                if rec is None:
                    claimed.add(self._insert_company(c, row, now_s))
                    result.added += 1
                    continue
                claimed.add(rec["id"])
                result.updated += 1
                if self._update_company(c, rec, row, now_s):
                    result.ats_changed += 1
            for rec in existing.values():
                if rec["id"] not in claimed and rec["in_csv"]:
                    c.execute("UPDATE companies SET in_csv = 0, updated_at = ? WHERE id = ?", (now_s, rec["id"]))
                    result.removed += 1
        return result

    @staticmethod
    def _match_edited_row(existing: dict[str, sqlite3.Row], incoming_keys: set[str], claimed: set[int],
                          row: Company) -> sqlite3.Row | None:
        name = row.name.strip().lower()
        candidates = [r for k, r in existing.items()
                      if k not in incoming_keys and r["id"] not in claimed and r["name"].strip().lower() == name]
        for r in candidates:
            if (r["ats_type"], r["ats_id"]) == (row.ats_type, row.ats_id):
                return r
        if row.ats_type:
            # The same source under another name: the row was renamed. It keeps its jobs and its history.
            for k, r in existing.items():
                if (k not in incoming_keys and r["id"] not in claimed and r["in_csv"]
                        and (r["ats_type"], r["ats_id"]) == (row.ats_type, row.ats_id)):
                    return r
        return candidates[0] if candidates else None

    @staticmethod
    def _insert_company(c: sqlite3.Connection, row: Company, now_s: str) -> int:
        detected = bool(row.ats_type)
        cur = c.execute(
            "INSERT INTO companies (csv_key, name, groups, website, careers_url, ats_type, ats_id, ats_from_csv, "
            "notes, enabled, status, status_reason, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (row.key, row.name.strip(), _dumps(row.groups), row.website, row.careers_url, row.ats_type,
             row.ats_id, int(detected), row.notes, int(row.enabled),
             STATUS_WORKING if detected else STATUS_NEEDS_REVIEW,
             "" if detected else "ATS not detected yet", now_s, now_s),
        )
        return int(cur.lastrowid or 0)

    @staticmethod
    def _update_company(c: sqlite3.Connection, rec: sqlite3.Row, row: Company, now_s: str) -> bool:
        enabled, found_for = row.enabled, ""
        if rec["found_for"] and rec["found_for"] == source_label(row.ats_type, row.ats_id):
            # The finder found this company's source and the file still says what it said then: keep the find.
            # A row without a source is switched off in the file only because there was none.
            ats_type, ats_id, from_csv = rec["ats_type"], rec["ats_id"], 0
            enabled, found_for = (row.enabled or not row.ats_type), rec["found_for"]
        elif row.ats_type:
            ats_type, ats_id, from_csv = row.ats_type, row.ats_id, 1
        elif rec["ats_from_csv"]:
            ats_type, ats_id, from_csv = "", "", 0     # CSV no longer pins the ATS
        else:
            ats_type, ats_id, from_csv = rec["ats_type"], rec["ats_id"], 0
        changed = (ats_type, ats_id) != (rec["ats_type"], rec["ats_id"])
        c.execute(
            "UPDATE companies SET csv_key = ?, name = ?, groups = ?, website = ?, "
            "careers_url = CASE WHEN ? != '' THEN ? ELSE careers_url END, notes = ?, enabled = ?, in_csv = 1, "
            "ats_type = ?, ats_id = ?, ats_from_csv = ?, found_for = ?, updated_at = ? WHERE id = ?",
            (row.key, row.name.strip(), _dumps(row.groups), row.website or (rec["website"] if found_for else ""),
             "" if found_for else row.careers_url,
             row.careers_url, row.notes, int(enabled), ats_type, ats_id, from_csv, found_for, now_s, rec["id"]),
        )
        if changed:
            Repository._reset_for_new_source(c, rec["id"], ats_type, now_s)
        return changed

    @staticmethod
    def _reset_for_new_source(c: sqlite3.Connection, company_id: int, ats_type: str, now_s: str) -> None:
        c.execute(
            "UPDATE companies SET state = 'new', baseline_at = NULL, etag = NULL, last_modified = NULL, "
            "consecutive_failures = 0, failing_since = NULL, cooloff_until = NULL, last_error = '', "
            "open_jobs_seen = NULL, last_sweep_at = NULL, status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
            (STATUS_WORKING if ats_type else STATUS_NEEDS_REVIEW, "" if ats_type else "ATS not detected yet",
             now_s, company_id),
        )

    # ----- companies: reads ------------------------------------------------------------

    def get_company(self, company_id: int) -> CompanyRow | None:
        row = self._row("SELECT * FROM companies WHERE id = ?", (company_id,))
        return CompanyRow.from_row(row) if row else None

    def get_company_by_key(self, csv_key: str) -> CompanyRow | None:
        row = self._row("SELECT * FROM companies WHERE csv_key = ?", (csv_key,))
        return CompanyRow.from_row(row) if row else None

    def list_companies(self, *, only_active: bool = False) -> list[CompanyRow]:
        """All companies in the CSV (plus removed ones unless only_active). only_active = enabled and in the CSV."""
        where = "WHERE enabled = 1 AND in_csv = 1" if only_active else ""
        return [CompanyRow.from_row(r) for r in self._rows(f"SELECT * FROM companies {where} ORDER BY name COLLATE NOCASE, id")]

    def due_companies(self, now: datetime, *, statuses: Sequence[str] = (STATUS_WORKING, STATUS_NEEDS_REVIEW),
                      limit: int | None = None) -> list[CompanyRow]:
        """Companies to fetch this cycle: active, ATS known, cool-off over. Least recently attempted first
        (never attempted first), so carried-over work naturally leads the next cycle."""
        marks = ",".join("?" * len(statuses))
        sql = (f"SELECT * FROM companies WHERE enabled = 1 AND in_csv = 1 AND ats_type != '' "
               f"AND status IN ({marks}) AND (cooloff_until IS NULL OR cooloff_until <= ?) "
               f"ORDER BY COALESCE(last_attempt_at, ''), id")
        params: list[Any] = [*statuses, ts(now)]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        return [CompanyRow.from_row(r) for r in self._rows(sql, params)]

    def reprobe_candidates(self, now: datetime, *, min_age: timedelta = timedelta(hours=24)) -> list[CompanyRow]:
        """Blocked companies due their once-a-day quiet re-probe."""
        rows = self._rows(
            "SELECT * FROM companies WHERE enabled = 1 AND in_csv = 1 AND status = 'blocked' AND ats_type != '' "
            "AND (last_probe_at IS NULL OR last_probe_at <= ?) ORDER BY COALESCE(last_probe_at, ''), id",
            (ts(now - min_age),))
        return [CompanyRow.from_row(r) for r in rows]

    def companies_needing_detection(self, now: datetime, *, retry_after: timedelta = timedelta(days=7),
                                    limit: int | None = None) -> list[CompanyRow]:
        """Active companies with no ATS yet whose last detection attempt (mark_probed) is old enough."""
        sql = ("SELECT * FROM companies WHERE enabled = 1 AND in_csv = 1 AND ats_type = '' "
               "AND (last_probe_at IS NULL OR last_probe_at <= ?) ORDER BY COALESCE(last_probe_at, ''), id")
        params: list[Any] = [ts(now - retry_after)]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        return [CompanyRow.from_row(r) for r in self._rows(sql, params)]

    def companies_due_sweep(self, now: datetime, *, max_age: timedelta = timedelta(hours=24),
                            limit: int | None = None) -> list[CompanyRow]:
        """Live companies whose last complete listing (mark_swept) is older than max_age: paged sources
        need a full sweep about once a day to detect closures."""
        sql = ("SELECT * FROM companies WHERE enabled = 1 AND in_csv = 1 AND ats_type != '' AND state = 'live' "
               "AND status = 'working' AND (last_sweep_at IS NULL OR last_sweep_at <= ?) "
               "ORDER BY COALESCE(last_sweep_at, ''), id")
        params: list[Any] = [ts(now - max_age)]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(limit)
        return [CompanyRow.from_row(r) for r in self._rows(sql, params)]

    def baselining_companies(self) -> list[CompanyRow]:
        """Companies not yet live (state new or baselining) that can be fetched: continue their baseline."""
        rows = self._rows("SELECT * FROM companies WHERE enabled = 1 AND in_csv = 1 AND ats_type != '' "
                          "AND state != 'live' AND status IN ('working', 'needs_review') ORDER BY id")
        return [CompanyRow.from_row(r) for r in rows]

    # ----- companies: writes ---------------------------------------------------------------

    def set_company_status(self, company_id: int, status: str, reason: str, now: datetime) -> None:
        with self.db.write() as c:
            c.execute("UPDATE companies SET status = ?, status_reason = ?, updated_at = ? WHERE id = ?",
                      (status, reason[:500], ts(now), company_id))

    def set_company_ats(self, company_id: int, ats_type: str, ats_id: str, now: datetime, *,
                        careers_url: str | None = None, is_delayed_source: bool | None = None,
                        status: str | None = None, status_reason: str | None = None) -> None:
        """Store a detection result. A changed ATS resets baseline state, validators and failure counters.
        Ignored (returns silently) when the CSV pins the ATS for this row."""
        now_s = ts(now)
        with self.db.write() as c:
            rec = c.execute("SELECT ats_type, ats_id, ats_from_csv FROM companies WHERE id = ?", (company_id,)).fetchone()
            if rec is None or rec["ats_from_csv"]:
                return
            changed = (rec["ats_type"], rec["ats_id"]) != (ats_type, ats_id)
            c.execute(
                "UPDATE companies SET ats_type = ?, ats_id = ?, "
                "careers_url = COALESCE(?, careers_url), is_delayed_source = COALESCE(?, is_delayed_source), "
                "updated_at = ? WHERE id = ?",
                (ats_type, ats_id, careers_url, None if is_delayed_source is None else int(is_delayed_source),
                 now_s, company_id))
            if changed:
                self._reset_for_new_source(c, company_id, ats_type, now_s)
            if status is not None:
                c.execute("UPDATE companies SET status = ?, status_reason = ? WHERE id = ?",
                          (status, (status_reason or "")[:500], company_id))

    # ----- companies: sources the app finds itself (pipeline.finder) ------------------------------

    def companies_to_find(self, now: datetime, *, missing_after: timedelta, dead_after: timedelta,
                          failing_for: timedelta) -> list[CompanyRow]:
        """Companies whose career site should be looked for: rows with no source, and switched-on rows whose source
        has not answered properly for `failing_for`. Blocked companies are not among them. Each comes up again only
        `missing_after` / `dead_after` after the last look."""
        rows = self._rows(
            "SELECT * FROM companies WHERE in_csv = 1 AND ("
            "(ats_type = '' AND (last_find_at IS NULL OR last_find_at <= :missing)) OR "
            "(ats_type != '' AND enabled = 1 AND status = 'needs_review' AND failing_since IS NOT NULL "
            "AND failing_since <= :failing AND (last_find_at IS NULL OR last_find_at <= :dead))) "
            "ORDER BY last_find_at IS NOT NULL, last_find_at, id",
            {"missing": ts(now - missing_after), "dead": ts(now - dead_after), "failing": ts(now - failing_for)})
        return [CompanyRow.from_row(r) for r in rows]

    def mark_looked_for(self, company_id: int, when: datetime) -> None:
        """Record a look for the company's career site (`when` may lie in the past: then it is due again sooner)."""
        with self.db.write() as c:
            c.execute("UPDATE companies SET last_find_at = ? WHERE id = ?", (ts(when), company_id))

    def source_in_use(self, ats_type: str, ats_id: str) -> str | None:
        """Name of the switched-on company that already reads this source, if any."""
        row = self._row("SELECT name FROM companies WHERE enabled = 1 AND in_csv = 1 AND ats_type = ? "
                        "AND lower(ats_id) = lower(?) LIMIT 1", (ats_type, ats_id))
        return str(row["name"]) if row else None

    def adopt_found_source(self, company_id: int, ats_type: str, ats_id: str, careers_url: str,
                           now: datetime, *, website: str = "") -> bool:
        """Use a source the finder verified: the company is switched on and starts with a fresh first look. What the
        file says for the row is remembered (found_for), so re-reading the file does not undo it. `website` fills
        a row that has none."""
        now_s = ts(now)
        with self.db.write() as c:
            rec = c.execute("SELECT ats_type, ats_id, ats_from_csv, found_for FROM companies WHERE id = ?",
                            (company_id,)).fetchone()
            if rec is None or (rec["ats_type"], rec["ats_id"]) == (ats_type, ats_id):
                return False
            in_file = rec["found_for"] or (source_label(rec["ats_type"], rec["ats_id"]) if rec["ats_from_csv"]
                                           else source_label("", ""))
            c.execute("UPDATE companies SET ats_type = ?, ats_id = ?, ats_from_csv = 0, enabled = 1, found_for = ?, "
                      "careers_url = CASE WHEN ? != '' THEN ? ELSE careers_url END, "
                      "website = CASE WHEN website = '' THEN ? ELSE website END, updated_at = ? WHERE id = ?",
                      (ats_type, ats_id, in_file, careers_url, careers_url, website, now_s, company_id))
            self._reset_for_new_source(c, company_id, ats_type, now_s)
        return True

    def set_delayed_source(self, company_id: int, delayed: bool, now: datetime) -> None:
        """Flag (or unflag) a source whose listings lag the real posting date (sitemap based)."""
        with self.db.write() as c:
            c.execute("UPDATE companies SET is_delayed_source = ?, updated_at = ? WHERE id = ? AND is_delayed_source != ?",
                      (int(delayed), ts(now), company_id, int(delayed)))

    def mark_probed(self, company_id: int, now: datetime) -> None:
        """Record a detection or blocked-source re-probe attempt (used for the daily/weekly spacing)."""
        with self.db.write() as c:
            c.execute("UPDATE companies SET last_probe_at = ? WHERE id = ?", (ts(now), company_id))

    def mark_swept(self, company_id: int, now: datetime) -> None:
        """Record that a complete listing was processed (closure sweep done)."""
        with self.db.write() as c:
            c.execute("UPDATE companies SET last_sweep_at = ? WHERE id = ?", (ts(now), company_id))

    def start_baselining(self, company_id: int, now: datetime) -> None:
        """new -> baselining; sets baseline_at (only the first time). No-op for live companies."""
        with self.db.write() as c:
            c.execute("UPDATE companies SET state = 'baselining', baseline_at = COALESCE(baseline_at, ?), "
                      "updated_at = ? WHERE id = ? AND state != 'live'", (ts(now), ts(now), company_id))

    def complete_baseline(self, company_id: int, now: datetime) -> None:
        """baselining -> live. Call only after one complete, error-free listing was recorded."""
        with self.db.write() as c:
            c.execute("UPDATE companies SET state = 'live', baseline_at = COALESCE(baseline_at, ?), "
                      "updated_at = ? WHERE id = ?", (ts(now), ts(now), company_id))

    def record_attempt_success(self, company_id: int, now: datetime, *, open_jobs_seen: int | None = None,
                               state: ConditionalState | None = None, keep_status: bool = False) -> None:
        """A check succeeded (a 304 counts). state=None leaves the stored ETag/Last-Modified alone.
        keep_status=True keeps a status the pipeline just set (e.g. needs_review for a held surge)."""
        now_s = ts(now)
        with self.db.write() as c:
            c.execute(
                "UPDATE companies SET last_attempt_at = :now, last_success_at = :now, consecutive_failures = 0, "
                "failing_since = NULL, cooloff_until = NULL, last_error = '', "
                "open_jobs_seen = COALESCE(:open, open_jobs_seen), "
                "etag = CASE WHEN :set_state = 1 THEN :etag ELSE etag END, "
                "last_modified = CASE WHEN :set_state = 1 THEN :lm ELSE last_modified END, "
                "status = CASE WHEN :keep = 1 THEN status ELSE 'working' END, "
                "status_reason = CASE WHEN :keep = 1 THEN status_reason ELSE '' END, updated_at = :now "
                "WHERE id = :id",
                {"now": now_s, "open": open_jobs_seen, "set_state": int(state is not None),
                 "etag": state.etag if state else None, "lm": state.last_modified if state else None,
                 "keep": int(keep_status), "id": company_id})

    def record_attempt_failure(self, company_id: int, now: datetime, error: str, *, status: str | None = None,
                               status_reason: str | None = None, retry_after_seconds: float | None = None,
                               ) -> datetime | None:
        """A check failed. Increments consecutive_failures and sets the cool-off from the ladder
        (15 min, 30 min, 1 h, 2 h, 4 h, 6 h; a longer Retry-After wins, capped at 6 h).

        status (e.g. "blocked") sets the status; blocked sources get no cool-off (they are re-probed daily).
        With no status given, a working company failing for 2 hours becomes needs_review.
        Returns the cool-off end, or None.
        """
        now = _utc(now)
        now_s = ts(now)
        with self.db.write() as c:
            rec = c.execute("SELECT consecutive_failures, failing_since, status FROM companies WHERE id = ?",
                            (company_id,)).fetchone()
            if rec is None:
                return None
            failures = rec["consecutive_failures"] + 1
            failing_since = parse_ts(rec["failing_since"]) or now
            new_status, reason = status, status_reason
            if new_status is None and rec["status"] == STATUS_WORKING and now - failing_since >= FAILURE_REVIEW_AFTER:
                new_status, reason = STATUS_NEEDS_REVIEW, f"repeated errors for 2 hours: {error}"
            effective_status = new_status or rec["status"]
            cooloff: datetime | None = None
            if effective_status != "blocked":
                minutes = COOLOFF_LADDER_MINUTES[min(failures, len(COOLOFF_LADDER_MINUTES)) - 1]
                seconds = max(minutes * 60.0, min(retry_after_seconds or 0.0, COOLOFF_LADDER_MINUTES[-1] * 60.0))
                cooloff = now + timedelta(seconds=seconds)
            c.execute(
                "UPDATE companies SET last_attempt_at = :now, consecutive_failures = :n, failing_since = :since, "
                "cooloff_until = :cool, last_error = :err, updated_at = :now, "
                "status = COALESCE(:status, status), status_reason = COALESCE(:reason, status_reason), "
                "last_probe_at = CASE WHEN :status = 'blocked' THEN :now ELSE last_probe_at END WHERE id = :id",
                {"now": now_s, "n": failures, "since": ts(failing_since), "cool": ts_opt(cooloff),
                 "err": error[:500], "status": new_status, "reason": None if reason is None else reason[:500],
                 "id": company_id})
            return cooloff

    # ----- detection evidence --------------------------------------------------------------------

    def add_evidence(self, company_id: int, now: datetime, *, page_url: str = "", redirect_chain: Sequence[str] = (),
                     pattern: str = "", snippet: str = "", ats_type: str = "", ats_id: str = "",
                     probe_ok: bool | None = None, probe_reason: str = "", probe_job_count: int | None = None,
                     outcome: str = "", keep_last: int = 20) -> int:
        now_s = ts(now)
        with self.db.write() as c:
            cur = c.execute(
                "INSERT INTO detection_evidence (company_id, recorded_at, page_url, redirect_chain, pattern, snippet, "
                "ats_type, ats_id, probe_ok, probe_reason, probe_job_count, outcome) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (company_id, now_s, page_url, _dumps(list(redirect_chain)), pattern, snippet[:2000], ats_type, ats_id,
                 None if probe_ok is None else int(probe_ok), probe_reason[:500], probe_job_count, outcome))
            c.execute("UPDATE companies SET evidence_first_at = COALESCE(evidence_first_at, ?), evidence_last_at = ? "
                      "WHERE id = ?", (now_s, now_s, company_id))
            c.execute("DELETE FROM detection_evidence WHERE company_id = ? AND id NOT IN "
                      "(SELECT id FROM detection_evidence WHERE company_id = ? ORDER BY id DESC LIMIT ?)",
                      (company_id, company_id, keep_last))
            return int(cur.lastrowid or 0)

    def get_evidence(self, company_id: int) -> list[dict[str, Any]]:
        """Evidence rows for one company, newest first (redirect_chain decoded)."""
        out = []
        for r in self._rows("SELECT * FROM detection_evidence WHERE company_id = ? ORDER BY id DESC", (company_id,)):
            d = dict(r)
            d["redirect_chain"] = _list(d["redirect_chain"])
            out.append(d)
        return out

    # ----- seen jobs / new-only logic ----------------------------------------------------------------

    def get_seen_ids(self, company_id: int) -> set[str]:
        """Every job id ever recorded for the company (open and closed). Not in this set = new."""
        return {r[0] for r in self._rows("SELECT job_id FROM seen_jobs WHERE company_id = ?", (company_id,))}

    def get_open_seen_ids(self, company_id: int) -> set[str]:
        return {r[0] for r in self._rows(
            "SELECT job_id FROM seen_jobs WHERE company_id = ? AND state = 'open'", (company_id,))}

    def count_open_seen(self, company_id: int) -> int:
        """Known open jobs of the company (the base for the surge guard)."""
        row = self._row("SELECT COUNT(*) FROM seen_jobs WHERE company_id = ? AND state = 'open'", (company_id,))
        return int(row[0]) if row else 0

    def has_missed_open(self, company_id: int) -> bool:
        """True when an open job was absent from the last complete listing (miss_count >= 1): the next check
        must fetch the real list (no validators), or a 304 would leave the two-miss closure rule stuck."""
        return self._row("SELECT 1 FROM seen_jobs WHERE company_id = ? AND state = 'open' AND miss_count >= 1 "
                         "LIMIT 1", (company_id,)) is not None

    def record_seen(self, company_id: int, listings: Iterable[JobListing], now: datetime, *, baseline: bool,
                    group_keys: Mapping[str, str] | None = None, not_old_ids: Collection[str] = ()) -> SeenResult:
        """Record every listed job as seen. Existing ones get last_seen_at, miss_count 0, new title; closed ones
        that reappear are reopened (and reported in reopened_ids, never as new).

        baseline=True: all unseen jobs are stored as old (is_old=1), none reported as new.
        baseline=False: an unseen job is new unless its own posted_at is before the company's baseline_at.
        group_keys maps job_id -> group key (see pipeline.grouping.group_key); default is listing.group_key.
        not_old_ids: unseen ids that are being screened through the show_posted_since backfill; they are stored
        as is_old=0 (and reported as new) even during a baseline or when posted before it.
        """
        now_s = ts(now)
        latest = {listing.job_id: listing for listing in listings}
        result = SeenResult()
        with self.db.write() as c:
            rec = c.execute("SELECT baseline_at FROM companies WHERE id = ?", (company_id,)).fetchone()
            baseline_at = parse_ts(rec["baseline_at"]) if rec else None
            known = {r["job_id"]: r["state"] for r in c.execute(
                "SELECT job_id, state FROM seen_jobs WHERE company_id = ?", (company_id,))}
            updates: list[tuple[Any, ...]] = []
            inserts: list[tuple[Any, ...]] = []
            for job_id, listing in latest.items():
                gk = (group_keys or {}).get(job_id) or listing.group_key
                posted = ts_opt(listing.posted_at)
                if job_id in known:
                    updates.append((listing.title, now_s, gk, posted, company_id, job_id))
                    if known[job_id] == "closed":
                        result.reopened_ids.append(job_id)
                    continue
                old = (baseline or bool(listing.posted_at and baseline_at and _utc(listing.posted_at) < baseline_at)) \
                    and job_id not in not_old_ids
                inserts.append((company_id, job_id, listing.title, now_s, now_s, posted, gk, int(old),
                                "baseline" if baseline else "seen"))
                (result.old_ids if old else result.new_ids).append(job_id)
            c.executemany("UPDATE seen_jobs SET title = ?, last_seen_at = ?, miss_count = 0, "
                          "group_key = COALESCE(?, group_key), posted_at = COALESCE(?, posted_at) "
                          "WHERE company_id = ? AND job_id = ?", updates)
            c.executemany("INSERT INTO seen_jobs (company_id, job_id, title, first_seen_at, last_seen_at, posted_at, "
                          "group_key, is_old, stage) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", inserts)
            self._reopen(c, company_id, result.reopened_ids, now_s)
        return result

    @staticmethod
    def _reopen(c: sqlite3.Connection, company_id: int, job_ids: Sequence[str], now_s: str) -> None:
        if not job_ids:
            return
        c.executemany("UPDATE seen_jobs SET state = 'open', closed_at = NULL, miss_count = 0 "
                      "WHERE company_id = ? AND job_id = ?", [(company_id, j) for j in job_ids])
        # Description was dropped at close time, so the details must be fetched again.
        c.executemany("UPDATE jobs SET state = 'open', closed_at = NULL, details_fetched = 0, last_checked_at = NULL, "
                      "updated_at = ? WHERE company_id = ? AND job_id = ? AND state = 'closed'",
                      [(now_s, company_id, j) for j in job_ids])

    def reopen_jobs(self, company_id: int, job_ids: Sequence[str], now: datetime) -> None:
        with self.db.write() as c:
            self._reopen(c, company_id, list(job_ids), ts(now))

    def mark_screened(self, company_id: int, rows: Iterable[tuple[str, bool, str]]) -> None:
        """rows: (job_id, title_matched, stage_reached) with stage one of "title", "location", "details"."""
        with self.db.write() as c:
            # is_old = 0: a screened job is no longer "old" (matters for backfilled jobs, which were stored as old),
            # so a later role-keyword change can re-screen its title like any other post-baseline job.
            c.executemany("UPDATE seen_jobs SET title_matched = ?, stage = ?, is_old = 0 "
                          "WHERE company_id = ? AND job_id = ?",
                          [(int(matched), stage, company_id, job_id) for job_id, matched, stage in rows])

    def unmatched_titles(self) -> list[SeenTitle]:
        """Open post-baseline jobs whose title matched no role: re-screen these after role keywords are added."""
        return [SeenTitle(r["company_id"], r["job_id"], r["title"], parse_ts(r["posted_at"]), r["group_key"])
                for r in self._rows(queries.UNMATCHED_TITLES_SQL)]

    # ----- titles sorted by the AI ---------------------------------------------------

    def title_verdicts(self) -> dict[str, tuple[str, bool]]:
        """Every stored title verdict: core -> (role key, or "" for none of the roles; unsure)."""
        return {r["core"]: (r["role"], bool(r["unsure"]))
                for r in self._rows("SELECT core, role, unsure FROM title_verdicts")}

    def put_title_verdicts(self, rows: Iterable[tuple[str, str, bool, str | None, str]], now: datetime, *,
                           source: str = "ai") -> None:
        """rows: (core, role key or "", unsure, model, a real title). An AI verdict never replaces the owner's."""
        with self.db.write() as c:
            c.executemany(
                "INSERT INTO title_verdicts (core, role, unsure, source, model, sample, decided_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(core) DO UPDATE SET role = excluded.role, unsure = excluded.unsure, "
                "source = excluded.source, model = excluded.model, decided_at = excluded.decided_at, "
                "sample = CASE WHEN excluded.sample != '' THEN excluded.sample ELSE title_verdicts.sample END "
                "WHERE title_verdicts.source != 'user' OR excluded.source = 'user'",
                [(core, role, int(unsure), source, model, sample, ts(now)) for core, role, unsure, model, sample in rows])

    def queue_titles(self, rows: Iterable[tuple[str, int, str, str]], now: datetime) -> None:
        """rows: (core, company_id, job_id, title): jobs whose title waits for the AI."""
        with self.db.write() as c:
            c.executemany("INSERT OR IGNORE INTO title_pending (core, company_id, job_id, title, queued_at) "
                          "VALUES (?, ?, ?, ?, ?)",
                          [(core, company_id, job_id, title, ts(now)) for core, company_id, job_id, title in rows])

    def pending_title_cores(self, limit: int) -> list[tuple[str, str]]:
        """(core, one real title) of up to `limit` distinct waiting cores, the most recently queued first."""
        rows = self._rows("SELECT core, MAX(title) AS title FROM title_pending GROUP BY core "
                          "ORDER BY MAX(queued_at) DESC, core LIMIT ?", (limit,))
        return [(r["core"], r["title"]) for r in rows]

    def count_title_pending(self) -> int:
        row = self._row("SELECT COUNT(DISTINCT core) FROM title_pending")
        return int(row[0]) if row else 0

    def take_title_pending(self, cores: Sequence[str]) -> list[tuple[str, int, str]]:
        """Removes the waiting jobs of these cores and returns them as (core, company_id, job_id)."""
        out: list[tuple[str, int, str]] = []
        cores = list(cores)
        with self.db.write() as c:
            for i in range(0, len(cores), 400):
                chunk = cores[i:i + 400]
                marks = ",".join("?" * len(chunk))
                out += [(r["core"], r["company_id"], r["job_id"]) for r in c.execute(
                    f"SELECT core, company_id, job_id FROM title_pending WHERE core IN ({marks})", chunk)]
                c.execute(f"DELETE FROM title_pending WHERE core IN ({marks})", chunk)
        return out

    def bump_title_attempts(self, cores: Sequence[str], give_up_at: int = 3) -> list[str]:
        """Counts one failed try for these waiting cores. Returns the cores that have now failed `give_up_at` times."""
        cores = list(cores)
        if not cores:
            return []
        marks = ",".join("?" * len(cores))
        with self.db.write() as c:
            c.execute(f"UPDATE title_pending SET attempts = attempts + 1 WHERE core IN ({marks})", cores)
            rows = c.execute(f"SELECT DISTINCT core FROM title_pending WHERE core IN ({marks}) AND attempts >= ?",
                             [*cores, give_up_at]).fetchall()
        return [r["core"] for r in rows]

    def list_title_verdicts(self, *, q: str = "", role: str | None = None, limit: int = 100,
                            offset: int = 0) -> tuple[list[dict[str, Any]], int]:
        """Stored verdicts, newest first, for the Settings page. role: a role key, "" for none, None for all."""
        where, params = ["1 = 1"], []
        if q.strip():
            where.append("(instr(core, ?) > 0 OR instr(lower(sample), ?) > 0)")
            params += [q.strip().lower(), q.strip().lower()]
        if role is not None:
            where.append("role = ?")
            params.append(role)
        clause = " AND ".join(where)
        total = self._row(f"SELECT COUNT(*) FROM title_verdicts WHERE {clause}", params)
        rows = self._rows("SELECT core, role, unsure, source, model, sample, decided_at FROM title_verdicts "
                          f"WHERE {clause} ORDER BY decided_at DESC, core LIMIT ? OFFSET ?", [*params, limit, offset])
        return [dict(r) for r in rows], int(total[0]) if total else 0

    def title_verdict_counts(self) -> dict[str, int]:
        return {r["role"]: int(r["n"]) for r in self._rows("SELECT role, COUNT(*) AS n FROM title_verdicts GROUP BY role")}

    def backfill_candidates(self, since: ShowSince, limit: int) -> list[tuple[int, str]]:
        """(company_id, job_id) of open seen jobs of live companies that were never screened, have no jobs row
        and whose own posted date is on or after the cutoff; newest posting first, at most `limit`."""
        rows = self._rows(queries.BACKFILL_CANDIDATES_SQL + " LIMIT :limit",
                          {"start": ts(since.start_utc), "day": since.day.isoformat(), "limit": limit})
        return [(r["company_id"], r["job_id"]) for r in rows]

    def backfill_scan(self, since: ShowSince, limit: int,
                      after: tuple[str, int, str] | None = None) -> list[tuple[int, str, str, str]]:
        """One keyset page of backfill candidates (same rule as backfill_candidates) as (company_id, job_id,
        title, posted_at as stored), newest first. `after` is the (posted_at, company_id, job_id) of the last
        row of the previous page; None starts from the newest."""
        a_posted, a_company, a_job = after if after else (None, 0, "")
        rows = self._rows(queries.BACKFILL_SCAN_SQL,
                          {"start": ts(since.start_utc), "day": since.day.isoformat(), "limit": limit,
                           "after_posted": a_posted, "after_company": a_company, "after_job": a_job})
        return [(r["company_id"], r["job_id"], r["title"], r["posted_at"]) for r in rows]

    def backfill_company_ids(self, company_id: int, since: ShowSince, limit: int) -> set[str]:
        """Same rule for one company, whatever its state (a baselining company reads this directly)."""
        return self.unscreened_seen_from(company_id, since.start_utc, since.day, limit)

    def unscreened_seen_from(self, company_id: int, start: datetime, day: date, limit: int) -> set[str]:
        """Open seen ids of one company that were never screened, have no jobs row and whose own posted date is
        `start` or later (a day-only date: `day` or later); newest posting first, at most `limit`."""
        rows = self._rows(queries.BACKFILL_COMPANY_SQL, {"company_id": company_id, "start": ts(start),
                                                         "day": day.isoformat(), "limit": limit})
        return {r["job_id"] for r in rows}

    def mark_missing(self, company_id: int, job_ids: Sequence[str], now: datetime, *,
                     close_after: int = CLOSE_AFTER_MISSES) -> list[str]:
        """Count one more miss for each id (open jobs only) and close any open job of the company that reached
        close_after misses. Only call after a COMPLETE successful listing. Returns the ids closed."""
        with self.db.write() as c:
            c.executemany("UPDATE seen_jobs SET miss_count = miss_count + 1 "
                          "WHERE company_id = ? AND job_id = ? AND state = 'open'",
                          [(company_id, j) for j in job_ids])
            closed = [r["job_id"] for r in c.execute(
                "SELECT job_id FROM seen_jobs WHERE company_id = ? AND state = 'open' AND miss_count >= ?",
                (company_id, close_after))]
            self._close(c, company_id, closed, ts(now))
        return closed

    def apply_closure(self, company_id: int, listed_ids: Iterable[str], now: datetime, *, complete: bool,
                      allow_empty: bool = False) -> ClosureResult:
        """Two-miss closure rule over one listing. Never closes anything when complete is False.

        An empty listing is also ignored (skipped="empty listing") unless allow_empty, because an empty answer
        from a glitching source would otherwise close a whole company in two cycles.
        """
        if not complete:
            return ClosureResult(skipped="incomplete listing")
        listed = set(listed_ids)
        if not listed and not allow_empty:
            return ClosureResult(skipped="empty listing")
        with self.db.write() as c:
            missing = [r["job_id"] for r in c.execute(
                "SELECT job_id FROM seen_jobs WHERE company_id = ? AND state = 'open'", (company_id,))
                if r["job_id"] not in listed]
            closed = self.mark_missing(company_id, missing, now)
        return ClosureResult(closed=closed, missing=len(missing))

    def close_jobs(self, company_id: int, job_ids: Sequence[str], now: datetime) -> int:
        """Close immediately (a job's own page is gone). Returns how many were open."""
        with self.db.write() as c:
            open_ids = [j for chunk in _chunks(list(job_ids)) for j in (r["job_id"] for r in c.execute(
                f"SELECT job_id FROM seen_jobs WHERE company_id = ? AND state = 'open' "
                f"AND job_id IN ({','.join('?' * len(chunk))})", [company_id, *chunk]))]
            self._close(c, company_id, open_ids, ts(now))
        return len(open_ids)

    @staticmethod
    def _close(c: sqlite3.Connection, company_id: int, job_ids: Sequence[str], now_s: str) -> None:
        if not job_ids:
            return
        c.executemany("UPDATE seen_jobs SET state = 'closed', closed_at = ? WHERE company_id = ? AND job_id = ?",
                      [(now_s, company_id, j) for j in job_ids])
        # Description is dropped when a job closes (PLAN.md section 13).
        c.executemany("UPDATE jobs SET state = 'closed', closed_at = ?, description_compressed = NULL, updated_at = ? "
                      "WHERE company_id = ? AND job_id = ? AND state = 'open'",
                      [(now_s, now_s, company_id, j) for j in job_ids])

    def purge_closed_older_than(self, days: int, now: datetime | None = None) -> dict[str, int]:
        """Delete closed jobs and closed seen ids whose closed_at is older than `days`."""
        cutoff = ts((now or utcnow()) - timedelta(days=days))
        with self.db.write() as c:
            jobs = c.execute(queries.PURGE_JOBS_SQL, {"cutoff": cutoff}).rowcount
            seen = c.execute(queries.PURGE_SEEN_SQL, {"cutoff": cutoff}).rowcount
        return {"jobs": jobs, "seen": seen}

    # ----- jobs ------------------------------------------------------------------------------------------

    def insert_or_update_job(self, job: JobUpsert, now: datetime) -> int:
        """Insert a matching-candidate job or refresh it (first_seen_at is kept). Re-opens a closed row.
        The description is stored compressed only when job.shown; a hidden job's stored description is cleared.
        Facts, ai fields and details_fetched are not downgraded by a call that omits them. Returns jobs.id."""
        now_s = ts(now)
        facts = job.facts
        params = {
            "company_id": job.company_id, "job_id": job.job_id, "url": job.url, "title": job.title,
            "role": job.role, "role_keyword": job.role_keyword, "locations": _dumps(job.locations),
            "countries": _dumps(job.countries), "location_status": job.location_status, "workplace": job.workplace,
            "employment_type": job.employment_type, "department": job.department, "posted_at": ts_opt(job.posted_at),
            "now": now_s, "group_key": job.group_key, "source_family": job.source_family,
            "facts_json": facts.to_json() if facts else None, "min_years": facts.min_years if facts else None,
            "max_years": facts.max_years if facts else None, "sponsorship": facts.sponsorship if facts else None,
            "us_person_only": int(facts.us_person_only) if facts else None,
            "ai_state": job.ai_state, "ai_model": job.ai_model, "details_fetched": int(job.details_fetched),
            "shown": int(job.shown), "us_person_hidden": int(_is_us_person_hidden(job.shown, job.hidden_reasons)),
            "hidden_reasons": _dumps(job.hidden_reasons), "labels": _dumps(job.labels),
            "description": _compress(job.description) if job.description and job.shown else None,
            "extra": _dumps(_json_safe(job.extra)), "ats_group_key": job.ats_group_key,
            "backfilled": int(job.backfilled),
        }
        with self.db.write() as c:
            c.execute(
                "INSERT INTO jobs (company_id, job_id, url, title, role, role_keyword, locations, countries, "
                "location_status, workplace, employment_type, department, posted_at, first_seen_at, last_seen_at, "
                "updated_at, group_key, source_family, facts_json, min_years, max_years, sponsorship, us_person_only, "
                "ai_state, ai_model, details_fetched, shown, us_person_hidden, hidden_reasons, labels, "
                "description_compressed, extra, ats_group_key, backfilled) VALUES (:company_id, :job_id, :url, :title, :role, :role_keyword, :locations, "
                ":countries, :location_status, :workplace, :employment_type, :department, :posted_at, :now, :now, "
                ":now, :group_key, :source_family, :facts_json, :min_years, :max_years, :sponsorship, "
                "COALESCE(:us_person_only, 0), COALESCE(:ai_state, 'not_needed'), :ai_model, :details_fetched, :shown, "
                ":us_person_hidden, :hidden_reasons, :labels, CASE WHEN :shown = 1 THEN :description ELSE NULL END, "
                ":extra, :ats_group_key, :backfilled) "
                "ON CONFLICT(company_id, job_id) DO UPDATE SET url = excluded.url, title = excluded.title, "
                "role = excluded.role, role_keyword = excluded.role_keyword, locations = excluded.locations, "
                "countries = excluded.countries, location_status = excluded.location_status, "
                "workplace = COALESCE(excluded.workplace, workplace), "
                "employment_type = COALESCE(excluded.employment_type, employment_type), "
                "department = COALESCE(excluded.department, department), posted_at = COALESCE(excluded.posted_at, posted_at), "
                "last_seen_at = excluded.last_seen_at, updated_at = excluded.updated_at, group_key = excluded.group_key, "
                "source_family = excluded.source_family, facts_json = COALESCE(excluded.facts_json, facts_json), "
                "min_years = CASE WHEN excluded.facts_json IS NULL THEN min_years ELSE excluded.min_years END, "
                "max_years = CASE WHEN excluded.facts_json IS NULL THEN max_years ELSE excluded.max_years END, "
                "sponsorship = CASE WHEN excluded.facts_json IS NULL THEN sponsorship ELSE excluded.sponsorship END, "
                "us_person_only = CASE WHEN excluded.facts_json IS NULL THEN us_person_only ELSE excluded.us_person_only END, "
                "ai_state = CASE WHEN :ai_state IS NULL THEN ai_state ELSE excluded.ai_state END, "
                "ai_model = COALESCE(excluded.ai_model, ai_model), "
                "details_fetched = MAX(details_fetched, excluded.details_fetched), shown = excluded.shown, "
                "us_person_hidden = excluded.us_person_hidden, hidden_reasons = excluded.hidden_reasons, "
                "labels = excluded.labels, "
                "description_compressed = CASE WHEN excluded.shown = 0 THEN NULL "
                "ELSE COALESCE(excluded.description_compressed, description_compressed) END, "
                "extra = CASE WHEN excluded.extra = '{}' THEN extra ELSE excluded.extra END, "
                "ats_group_key = COALESCE(excluded.ats_group_key, ats_group_key), "
                "backfilled = MAX(backfilled, excluded.backfilled), "
                "state = 'open', closed_at = NULL", params)
            row = c.execute("SELECT id FROM jobs WHERE company_id = ? AND job_id = ?",
                            (job.company_id, job.job_id)).fetchone()
        return int(row["id"])

    def set_job_facts(self, job_pk: int, facts: Facts, now: datetime, *, ai_state: str | None = None,
                      ai_model: str | None = None, description: str | None = None,
                      details_fetched: bool | None = None) -> None:
        """Store extracted facts (after details were read or after AI answered). ai_state defaults to
        facts.ai_state. A description is stored compressed; call set_job_decision afterwards, which drops it
        again if the job ends up hidden. A 'done' or 'failed' ai_state counts one AI attempt."""
        state = ai_state or facts.ai_state
        fetched = details_fetched if details_fetched is not None else (True if description is not None else None)
        with self.db.write() as c:
            c.execute(
                "UPDATE jobs SET facts_json = :facts, min_years = :min_y, max_years = :max_y, sponsorship = :spons, "
                "us_person_only = :usp, ai_state = :ai_state, ai_model = COALESCE(:ai_model, ai_model), "
                "employment_type = COALESCE(:jt, employment_type), workplace = COALESCE(:wp, workplace), "
                "ai_attempts = ai_attempts + :bump, "
                "details_fetched = COALESCE(:fetched, details_fetched), "
                "description_compressed = COALESCE(:desc, description_compressed), updated_at = :now WHERE id = :id",
                {"facts": facts.to_json(), "min_y": facts.min_years, "max_y": facts.max_years,
                 "spons": facts.sponsorship, "usp": int(facts.us_person_only), "ai_state": state,
                 "jt": facts.job_type, "wp": facts.workplace,
                 "ai_model": ai_model, "bump": int(state in ("done", "failed")),
                 "fetched": None if fetched is None else int(fetched),
                 "desc": _compress(description) if description else None, "now": ts(now), "id": job_pk})

    def request_details(self, job_pk: int, now: datetime) -> None:
        """Ask for the description to be fetched again (a job that now shows but has no stored text)."""
        with self.db.write() as c:
            c.execute("UPDATE jobs SET details_fetched = 0, detail_failures = 0, updated_at = ? WHERE id = ?",
                      (ts(now), job_pk))

    def count_detail_failure(self, job_pk: int, times: int = 1) -> None:
        """The job's own page gave no description (`times` counts at once, to give a job up)."""
        with self.db.write() as c:
            c.execute("UPDATE jobs SET detail_failures = detail_failures + ? WHERE id = ?", (times, job_pk))

    def set_job_decision(self, job_pk: int, decision: Decision, now: datetime) -> None:
        """Apply a (re-)decision: shown flag, hidden reasons, labels, role. A job that stops matching loses its
        stored description. role/role_keyword/location_status are kept when the decision has none."""
        loc = decision.location
        with self.db.write() as c:
            c.execute(
                "UPDATE jobs SET shown = :shown, us_person_hidden = :usp, hidden_reasons = :reasons, labels = :labels, "
                "role = COALESCE(:role, role), role_keyword = COALESCE(:kw, role_keyword), "
                "location_status = COALESCE(:loc, location_status), "
                "description_compressed = CASE WHEN :shown = 1 THEN description_compressed ELSE NULL END, "
                "updated_at = :now WHERE id = :id",
                {"shown": int(decision.show), "usp": int(_is_us_person_hidden(decision.show, decision.hidden_reasons)),
                 "reasons": _dumps(decision.hidden_reasons), "labels": _dumps(decision.labels),
                 "role": decision.role, "kw": decision.role_keyword, "loc": loc.status if loc else None,
                 "now": ts(now), "id": job_pk})

    def get_job(self, job_pk: int, *, with_description: bool = False) -> JobRow | None:
        row = self._row(queries.JOB_SELECT + " WHERE j.id = ?", (job_pk,))
        return JobRow.from_row(row, with_description) if row else None

    def job_descriptions(self, job_pks: Sequence[int]) -> dict[int, str]:
        """Stored description text of the given jobs (jobs.id), for the ones that have one. Open, shown jobs keep
        theirs; hidden and closed ones do not. Used by the feed's Export."""
        ids = list(dict.fromkeys(int(i) for i in job_pks))[:500]
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        out: dict[int, str] = {}
        for r in self._rows(f"SELECT id, description_compressed FROM jobs WHERE id IN ({marks}) "
                            "AND description_compressed IS NOT NULL", ids):
            try:
                text = _decompress(r["description_compressed"])
            except (zlib.error, UnicodeDecodeError):
                continue                  # an unreadable stored text is simply left out
            if text:
                out[int(r["id"])] = text
        return out

    def get_job_by_source_id(self, company_id: int, job_id: str, *, with_description: bool = False) -> JobRow | None:
        row = self._row(queries.JOB_SELECT + " WHERE j.company_id = ? AND j.job_id = ?", (company_id, job_id))
        return JobRow.from_row(row, with_description) if row else None

    def open_jobs(self, *, company_id: int | None = None, with_description: bool = False) -> list[JobRow]:
        """Every open job row (shown or hidden), for re-running decide() after a settings change."""
        sql = queries.JOB_SELECT + " WHERE j.state = 'open'"
        params: list[Any] = []
        if company_id is not None:
            sql += " AND j.company_id = ?"
            params.append(company_id)
        return [JobRow.from_row(r, with_description) for r in self._rows(sql, params)]

    def jobs_without_years(self, limit: int, before_id: int | None = None) -> list[JobRow]:
        """Shown open jobs with a stored description and no years of experience, newest first, description loaded.
        `before_id` continues after the last job of the previous part."""
        rows = self._rows(queries.JOB_SELECT + " WHERE j.state = 'open' AND j.shown = 1 AND j.min_years IS NULL "
                          "AND j.max_years IS NULL AND j.description_compressed IS NOT NULL "
                          "AND (:before IS NULL OR j.id < :before) ORDER BY j.id DESC LIMIT :limit",
                          {"before": before_id, "limit": limit})
        return [JobRow.from_row(r, True) for r in rows]

    def jobs_awaiting_details(self, limit: int = 200, max_failures: int = 3) -> list[JobRow]:
        """Shown (provisional) open jobs whose description has not been fetched yet, newest first. Jobs whose page
        failed `max_failures` times are given up on."""
        rows = self._rows(queries.JOB_SELECT + " WHERE j.state = 'open' AND j.shown = 1 AND j.details_fetched = 0 "
                          "AND j.detail_failures < ? ORDER BY j.first_seen_at DESC, j.id DESC LIMIT ?",
                          (max_failures, limit))
        return [JobRow.from_row(r, False) for r in rows]

    def ai_queue(self, limit: int = 50) -> list[JobRow]:
        """Shown open jobs waiting for AI (ai_state 'pending'), newest first, description loaded."""
        rows = self._rows(queries.JOB_SELECT + " WHERE j.state = 'open' AND j.shown = 1 AND j.ai_state = 'pending' "
                          "ORDER BY j.first_seen_at DESC, j.id DESC LIMIT ?", (limit,))
        return [JobRow.from_row(r, True) for r in rows]

    def ai_queue_length(self) -> int:
        row = self._row("SELECT COUNT(*) FROM jobs WHERE state = 'open' AND shown = 1 AND ai_state = 'pending'")
        return int(row[0]) if row else 0

    def jobs_due_liveness(self, now: datetime, *, older_than: timedelta = timedelta(hours=6),
                          slow_family: str = "", slow_older_than: timedelta = timedelta(hours=24),
                          limit: int = 200) -> list[JobRow]:
        """Shown open jobs whose own page has not been re-checked for `older_than` (least recently first); jobs of
        `slow_family` only after `slow_older_than`. The caller filters to paged-source families
        (JobRow.source_family)."""
        rows = self._rows(queries.JOB_SELECT + " WHERE j.state = 'open' AND j.shown = 1 "
                          "AND (j.last_checked_at IS NULL OR j.last_checked_at <= "
                          "CASE WHEN j.source_family = ? THEN ? ELSE ? END) "
                          "ORDER BY COALESCE(j.last_checked_at, ''), j.id LIMIT ?",
                          (slow_family, ts(now - slow_older_than), ts(now - older_than), limit))
        return [JobRow.from_row(r, False) for r in rows]

    def mark_jobs_checked(self, job_pks: Sequence[int], now: datetime) -> None:
        with self.db.write() as c:
            c.executemany("UPDATE jobs SET last_checked_at = ? WHERE id = ?", [(ts(now), pk) for pk in job_pks])

    def recent_matches(self, since: datetime) -> dict[int, int]:
        """company id -> how many of its jobs went into the feed since then, as new jobs (closed ones count)."""
        return {r["company_id"]: int(r["n"]) for r in self._rows(
            "SELECT company_id, COUNT(*) AS n FROM jobs WHERE backfilled = 0 AND first_seen_at >= ? "
            "AND (shown = 1 OR us_person_hidden = 1) GROUP BY company_id", (ts(since),))}

    def posting_delays(self, since: datetime, families: Sequence[str]) -> list[float]:
        """Minutes between a job's own publication time and the moment it went into the feed, shortest first. Only
        jobs of systems that give the exact time (`families`), found since `since`, that were published after the
        company's first look; a time of exactly midnight is a day, not a time."""
        marks = ",".join("?" * len(families))
        rows = self._rows(
            "SELECT (julianday(j.first_seen_at) - julianday(j.posted_at)) * 1440.0 AS minutes "
            "FROM jobs j JOIN companies c ON c.id = j.company_id "
            f"WHERE j.shown = 1 AND j.backfilled = 0 AND j.first_seen_at >= ? AND c.ats_type IN ({marks}) "
            "AND j.posted_at IS NOT NULL AND c.baseline_at IS NOT NULL AND j.posted_at > c.baseline_at "
            "AND j.posted_at NOT LIKE '%T00:00:00Z' AND j.first_seen_at >= j.posted_at", (ts(since), *families))
        return sorted(float(r["minutes"]) for r in rows)

    def count_matches(self) -> int:
        row = self._row("SELECT COUNT(*) FROM jobs WHERE state = 'open' AND shown = 1")
        return int(row[0]) if row else 0

    # ----- AI cache and chain state -------------------------------------------------------------------------

    def get_ai_cache(self, cache_key: str, prompt_version: str) -> dict[str, Any] | None:
        row = self._row("SELECT result_json FROM ai_cache WHERE cache_key = ? AND prompt_version = ?",
                        (cache_key, prompt_version))
        return json.loads(row[0]) if row else None

    def put_ai_cache(self, cache_key: str, prompt_version: str, result: Mapping[str, Any], now: datetime,
                     model: str = "") -> None:
        with self.db.write() as c:
            c.execute("INSERT OR REPLACE INTO ai_cache (cache_key, prompt_version, result_json, model, created_at) "
                      "VALUES (?, ?, ?, ?, ?)", (cache_key, prompt_version, _dumps(dict(result)), model, ts(now)))

    def get_chain_states(self, today: str | None = None) -> dict[str, ChainEntryState]:
        """All stored chain entries keyed by entry_key. With `today` (YYYY-MM-DD), counters of an older day read as 0."""
        out: dict[str, ChainEntryState] = {}
        for r in self._rows("SELECT * FROM ai_chain_state"):
            stale = today is not None and r["day"] != today
            out[r["entry_key"]] = ChainEntryState(
                entry_key=r["entry_key"], healthy=bool(r["healthy"]), reason=r["reason"],
                unhealthy_until=parse_ts(r["unhealthy_until"]), cooldown_until=parse_ts(r["cooldown_until"]),
                fail_streak=r["fail_streak"], calls_today=0 if stale else r["calls_today"],
                tokens_today=0 if stale else r["tokens_today"], day=r["day"])
        return out

    def save_chain_state(self, state: ChainEntryState, now: datetime) -> None:
        """Upsert health fields (healthy, reason, unhealthy_until, cooldown_until, fail_streak).
        Usage counters are left alone: use add_chain_usage."""
        with self.db.write() as c:
            c.execute(
                "INSERT INTO ai_chain_state (entry_key, healthy, reason, unhealthy_until, cooldown_until, fail_streak, "
                "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(entry_key) DO UPDATE SET "
                "healthy = excluded.healthy, reason = excluded.reason, unhealthy_until = excluded.unhealthy_until, "
                "cooldown_until = excluded.cooldown_until, fail_streak = excluded.fail_streak, "
                "updated_at = excluded.updated_at",
                (state.entry_key, int(state.healthy), state.reason[:500], ts_opt(state.unhealthy_until),
                 ts_opt(state.cooldown_until), state.fail_streak, ts(now)))

    def add_chain_usage(self, entry_key: str, day: str, calls: int, tokens: int, now: datetime) -> None:
        """Add to today's counters; counters stored for a different day are replaced."""
        with self.db.write() as c:
            c.execute(
                "INSERT INTO ai_chain_state (entry_key, calls_today, tokens_today, day, updated_at) "
                "VALUES (?, ?, ?, ?, ?) ON CONFLICT(entry_key) DO UPDATE SET "
                "calls_today = CASE WHEN day = excluded.day THEN calls_today + excluded.calls_today ELSE excluded.calls_today END, "
                "tokens_today = CASE WHEN day = excluded.day THEN tokens_today + excluded.tokens_today ELSE excluded.tokens_today END, "
                "day = excluded.day, updated_at = excluded.updated_at",
                (entry_key, calls, tokens, day, ts(now)))

    # ----- runs -------------------------------------------------------------------------------------------------

    def add_run(self, kind: str, started_at: datetime) -> int:
        with self.db.write() as c:
            cur = c.execute("INSERT INTO runs (kind, started_at) VALUES (?, ?)", (kind, ts(started_at)))
            return int(cur.lastrowid or 0)

    def update_run(self, run_id: int, **fields: Any) -> None:
        """Set any of: finished_at (datetime), duration_s, requests, not_modified, companies_checked, new_jobs,
        matches, errors, deadline_hit (bool), carried_over (list), notes."""
        unknown = set(fields) - _RUN_FIELDS
        if unknown:
            raise ValueError(f"unknown run fields: {sorted(unknown)}")
        values: dict[str, Any] = {}
        for key, value in fields.items():
            if key == "finished_at":
                value = ts_opt(value)
            elif key == "deadline_hit":
                value = int(bool(value))
            elif key == "carried_over":
                value = _dumps(list(value))
            values[key] = value
        if not values:
            return
        assignments = ", ".join(f"{key} = :{key}" for key in values)
        with self.db.write() as c:
            c.execute(f"UPDATE runs SET {assignments} WHERE id = :_id", {**values, "_id": run_id})

    def mark_interrupted_runs(self, now: datetime) -> int:
        """At startup: close runs left open by a crash or shutdown. Returns how many."""
        with self.db.write() as c:
            return c.execute("UPDATE runs SET finished_at = ?, notes = CASE WHEN notes = '' THEN 'interrupted' "
                             "ELSE notes || '; interrupted' END WHERE finished_at IS NULL", (ts(now),)).rowcount

    @staticmethod
    def _run(r: sqlite3.Row) -> RunRow:
        return RunRow(
            id=r["id"], kind=r["kind"], started_at=r["started_at"], finished_at=r["finished_at"],
            duration_s=r["duration_s"], requests=r["requests"], not_modified=r["not_modified"],
            companies_checked=r["companies_checked"], new_jobs=r["new_jobs"], matches=r["matches"],
            errors=r["errors"], deadline_hit=bool(r["deadline_hit"]), carried_over=_list(r["carried_over"]),
            notes=r["notes"])

    def last_run(self, kind: str | None = "cycle") -> RunRow | None:
        """Most recent run (finished or running) of a kind; kind=None for any."""
        if kind is None:
            row = self._row("SELECT * FROM runs ORDER BY id DESC LIMIT 1")
        else:
            row = self._row("SELECT * FROM runs WHERE kind = ? ORDER BY id DESC LIMIT 1", (kind,))
        return self._run(row) if row else None

    def running_run(self) -> RunRow | None:
        row = self._row("SELECT * FROM runs WHERE finished_at IS NULL ORDER BY id DESC LIMIT 1")
        return self._run(row) if row else None

    def recent_runs(self, since: datetime, kind: str | None = "cycle") -> list[RunRow]:
        """Runs started at or after `since`, oldest first (cycle times for the Health page)."""
        if kind is None:
            rows = self._rows("SELECT * FROM runs WHERE started_at >= ? ORDER BY id", (ts(since),))
        else:
            rows = self._rows("SELECT * FROM runs WHERE started_at >= ? AND kind = ? ORDER BY id", (ts(since), kind))
        return [self._run(r) for r in rows]

    # ----- settings and ui state ------------------------------------------------------------------------------------

    def get_setting(self, key: str, default: Any = None) -> Any:
        row = self._row("SELECT value FROM settings WHERE key = ?", (key,))
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value: Any, now: datetime) -> None:
        with self.db.write() as c:
            c.execute("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
                      "value = excluded.value, updated_at = excluded.updated_at", (key, _dumps(value), ts(now)))

    def get_filter_settings(self) -> FilterSettings:
        """Stored FilterSettings, or the defaults if none are stored or the stored JSON is invalid (logged)."""
        stored = self.get_setting(FILTERS_KEY)
        if stored is None:
            return FilterSettings()
        try:
            return FilterSettings.from_json(stored)
        except ValueError as exc:
            log.warning("stored filter settings are invalid (%s); using defaults", exc)
            return FilterSettings()

    def set_filter_settings(self, settings: FilterSettings, now: datetime) -> None:
        self.set_setting(FILTERS_KEY, json.loads(settings.to_json()), now)

    def get_ui_state(self, key: str, default: Any = None) -> Any:
        row = self._row("SELECT value FROM ui_state WHERE key = ?", (key,))
        return json.loads(row[0]) if row else default

    def set_ui_state(self, key: str, value: Any, now: datetime) -> None:
        with self.db.write() as c:
            c.execute("INSERT INTO ui_state (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
                      "value = excluded.value, updated_at = excluded.updated_at", (key, _dumps(value), ts(now)))

    def get_last_visit_at(self) -> datetime | None:
        return parse_ts(self.get_ui_state(LAST_VISIT_KEY))

    def set_last_visit_at(self, now: datetime) -> None:
        """"Mark all seen": jobs first seen up to now stop carrying the NEW mark next visit."""
        self.set_ui_state(LAST_VISIT_KEY, ts(now), now)

    def get_last_filters(self) -> dict[str, Any]:
        value = self.get_ui_state(LAST_FILTERS_KEY, {})
        return value if isinstance(value, dict) else {}

    def set_last_filters(self, filters: Mapping[str, Any], now: datetime) -> None:
        self.set_ui_state(LAST_FILTERS_KEY, dict(filters), now)

    # ----- feed and job detail -------------------------------------------------------------------------------------------

    def feed(self, filters: FeedFilters | None = None) -> list[FeedRow]:
        """Shown open jobs, same-job postings collapsed into one row, newest first by first_seen_at of the
        earliest member (backfilled jobs: by their own posted_at, see queries.FEED_SQL)."""
        f = filters or FeedFilters()
        where, params = self._feed_where(f)
        since = ""
        if f.updated_since is not None:
            since = "AND group_updated_at > :since"
            params["since"] = ts(f.updated_since)
        params.update(inc_us=int(f.include_us_person), limit=-1 if f.limit is None else f.limit, offset=f.offset)
        rows = self._rows(queries.FEED_SQL.format(where=where, since=since), params)
        members = self._group_members([r["group_key"] for r in rows], f.include_us_person)
        return [self._feed_row(r, members.get(r["group_key"], [])) for r in rows]

    @staticmethod
    def _feed_where(f: FeedFilters) -> tuple[str, dict[str, Any]]:
        clauses: list[str] = []
        params: dict[str, Any] = {}

        def any_of(prefix: str, values: Sequence[Any]) -> str:
            names = []
            for i, value in enumerate(values):
                params[f"{prefix}{i}"] = value
                names.append(f":{prefix}{i}")
            return ",".join(names)

        if f.roles:
            clauses.append(f"j.role IN ({any_of('role', f.roles)})")
        if f.groups:
            clauses.append(f"EXISTS (SELECT 1 FROM json_each(c.groups) g WHERE g.value IN ({any_of('grp', f.groups)}))")
        if f.company_ids:
            clauses.append(f"j.company_id IN ({any_of('co', f.company_ids)})")
        if f.workplaces:
            clauses.append(f"j.workplace IN ({any_of('wp', f.workplaces)})")
        if f.job_types:
            real = [t for t in f.job_types if t != "not_stated"]
            parts = []
            if real:
                parts.append(f"j.employment_type IN ({any_of('jt', real)})")
            if "not_stated" in f.job_types:
                parts.append("j.employment_type IS NULL")
            clauses.append("(" + " OR ".join(parts) + ")")
        if f.exp_min is not None or f.exp_max is not None:
            params["exp_lo"] = 0 if f.exp_min is None else f.exp_min
            params["exp_hi"] = 1000 if f.exp_max is None else f.exp_max
            unstated = "j.min_years IS NULL OR " if f.exp_include_unstated else ""
            clauses.append(f"({unstated}(j.min_years BETWEEN :exp_lo AND :exp_hi))")
        if f.hide_no_sponsorship:
            clauses.append("(j.sponsorship IS NULL OR j.sponsorship != 'not_offered')")
        if f.first_seen_after is not None:
            params["seen_after"] = ts(f.first_seen_after)
            clauses.append("j.first_seen_at >= :seen_after")
        for i, word in enumerate(f.search.split()):
            params[f"s{i}"] = _like(word)
            clauses.append(f"(j.title LIKE :s{i} ESCAPE '\\' OR c.name LIKE :s{i} ESCAPE '\\' "
                           f"OR j.locations LIKE :s{i} ESCAPE '\\')")
        return "".join(f" AND {clause}" for clause in clauses), params

    def _group_members(self, group_keys: Sequence[str], include_us: bool) -> dict[str, list[GroupMember]]:
        out: dict[str, list[GroupMember]] = {}
        for chunk in _chunks(list(group_keys)):
            names = {f"g{i}": key for i, key in enumerate(chunk)}
            sql = queries.GROUP_MEMBERS_SQL.format(placeholders=",".join(f":{n}" for n in names))
            for r in self._rows(sql, {**names, "inc_us": int(include_us)}):
                out.setdefault(r["group_key"], []).append(GroupMember(
                    id=r["id"], url=r["url"], locations=[str(x) for x in _list(r["locations"])],
                    countries=[str(x) for x in _list(r["countries"])]))
        return out

    @staticmethod
    def _feed_row(r: sqlite3.Row, members: list[GroupMember]) -> FeedRow:
        return FeedRow(
            id=r["id"], company_id=r["company_id"], company_name=r["company_name"],
            company_groups=[str(g) for g in _list(r["company_groups"])], is_delayed_source=bool(r["is_delayed_source"]),
            ats_type=r["ats_type"], title=r["title"], url=r["url"], role=r["role"], role_keyword=r["role_keyword"],
            locations=_merge_locations(members, [str(x) for x in _list(r["locations"])]),
            member_count=len(members) or max(r["member_count"], 1), members=members, workplace=r["workplace"],
            employment_type=r["employment_type"], min_years=r["min_years"], max_years=r["max_years"],
            sponsorship=r["sponsorship"], labels=[str(x) for x in _list(r["labels"])], ai_state=r["ai_state"],
            location_status=r["location_status"], us_person_hidden=bool(r["us_person_hidden"]),
            posted_at=r["posted_at"], first_seen_at=r["first_seen_at"], group_key=r["group_key"])

    def feed_stamp(self, include_us_person: bool = False) -> dict[str, Any]:
        """Cheap change indicator for the 20-second auto-refresh: {"count": visible jobs, "last_change": ISO}.
        If either differs from the last poll, re-fetch (feed(FeedFilters(updated_since=...)) or the whole feed)."""
        row = self._row(queries.FEED_STAMP_SQL, {"inc_us": int(include_us_person)})
        return {"count": int(row["n"]), "last_change": row["last_change"]}

    def job_detail(self, job_pk: int) -> JobDetail | None:
        job = self.get_job(job_pk, with_description=True)
        if job is None:
            return None
        rows = self._rows("SELECT id, url, locations, countries FROM jobs WHERE group_key = ? AND state = 'open' "
                          "ORDER BY first_seen_at, id", (job.group_key,))
        members = [GroupMember(r["id"], r["url"], [str(x) for x in _list(r["locations"])],
                               [str(x) for x in _list(r["countries"])]) for r in rows]
        if not members:  # closed job: still show itself
            members = [GroupMember(job.id, job.url, job.locations, job.countries)]
        return JobDetail(job=job, members=members, locations=_merge_locations(members, job.locations))

    # ----- Zytheq outbox (pipeline.zytheq) ---------------------------------------------------------------------------

    @staticmethod
    def _outbox_row(r: sqlite3.Row, with_payload: bool = False) -> OutboxRow:
        payload: dict[str, Any] | None = None
        if with_payload and r["payload"]:
            try:
                loaded = json.loads(_decompress(r["payload"]) or "null")
                payload = loaded if isinstance(loaded, dict) else None
            except (zlib.error, UnicodeDecodeError, ValueError):
                payload = None            # an unreadable stored body: the worker marks the row failed
        return OutboxRow(
            id=r["id"], job_key=r["job_key"], job_pk=r["job_pk"], company_name=r["company_name"], title=r["title"],
            url=r["url"], candidate_id=r["candidate_id"], candidate_name=r["candidate_name"], status=r["status"],
            attempts=r["attempts"], next_try_at=parse_ts(r["next_try_at"]), hold_until=parse_ts(r["hold_until"]),
            last_error=r["last_error"], assigned=None if r["assigned"] is None else bool(r["assigned"]),
            duplicate=None if r["duplicate"] is None else bool(r["duplicate"]), created_at=r["created_at"],
            updated_at=r["updated_at"], sent_at=r["sent_at"], preset_id=r["preset_id"], payload=payload)

    def outbox_put(self, *, job_key: str, job_pk: int, company_name: str, title: str, url: str, candidate_id: str,
                   candidate_name: str, payload: Mapping[str, Any], hold_until: datetime | None, now: datetime,
                   force: bool = False, preset_id: int | None = None) -> str:
        """Queue one job for one candidate. Returns "queued" (a new row), "requeued" (a failed row, or with force
        any row, set back to waiting with the fresh body) or "already" (waiting or sent: left as it is)."""
        now_s = ts(now)
        blob = _compress(_dumps(dict(payload)))
        with self.db.write() as c:
            row = c.execute("SELECT id, status FROM zytheq_outbox WHERE job_key = ? AND candidate_id = ?",
                            (job_key, candidate_id)).fetchone()
            if row is None:
                c.execute(
                    "INSERT INTO zytheq_outbox (job_key, job_pk, company_name, title, url, candidate_id, "
                    "candidate_name, payload, hold_until, created_at, updated_at, preset_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (job_key, job_pk, company_name, title, url, candidate_id, candidate_name, blob,
                     ts_opt(hold_until), now_s, now_s, preset_id))
                return "queued"
            if row["status"] != "failed" and not force:
                return "already"
            c.execute(
                "UPDATE zytheq_outbox SET job_pk = ?, company_name = ?, title = ?, url = ?, candidate_name = ?, "
                "payload = ?, status = 'waiting', attempts = 0, next_try_at = NULL, hold_until = ?, last_error = '', "
                "assigned = NULL, duplicate = NULL, sent_at = NULL, updated_at = ? WHERE id = ?",
                (job_pk, company_name, title, url, candidate_name, blob, ts_opt(hold_until), now_s, row["id"]))
            return "requeued"

    def outbox_for_jobs(self, job_pks: Sequence[int]) -> list[OutboxRow]:
        """Every outbox row of the given postings (jobs.id), any status, without the bodies."""
        out: list[OutboxRow] = []
        for chunk in _chunks(list(dict.fromkeys(int(p) for p in job_pks))):
            marks = ",".join("?" * len(chunk))
            out += [self._outbox_row(r) for r in self._rows(
                f"SELECT {_OUTBOX_COLS} FROM zytheq_outbox WHERE job_pk IN ({marks})", list(chunk))]
        return out

    def group_job_pks(self, group_key: str) -> list[int]:
        """jobs.id of every stored posting in a group (open or closed): the same job in its other places."""
        return [int(r["id"]) for r in self._rows("SELECT id FROM jobs WHERE group_key = ?", (group_key,))]

    def outbox_delete(self, row_ids: Sequence[int]) -> None:
        ids = [int(i) for i in row_ids]
        if not ids:
            return
        with self.db.write() as c:
            for chunk in _chunks(ids):
                c.execute(f"DELETE FROM zytheq_outbox WHERE id IN ({','.join('?' * len(chunk))})", list(chunk))

    def outbox_due(self, now: datetime, limit: int = 25) -> list[OutboxRow]:
        """Waiting rows whose time has come, oldest first, bodies loaded."""
        rows = self._rows(
            f"SELECT {_OUTBOX_COLS}, payload FROM zytheq_outbox WHERE status = 'waiting' "
            "AND (next_try_at IS NULL OR next_try_at <= ?) ORDER BY id LIMIT ?", (ts(now), limit))
        return [self._outbox_row(r, True) for r in rows]

    def outbox_wait_s(self, now: datetime) -> float | None:
        """Seconds until the next waiting row is due: 0 when one is due now, None when nothing is waiting."""
        row = self._row("SELECT COUNT(*) AS n, COALESCE(SUM(next_try_at IS NULL), 0) AS ready, MIN(next_try_at) AS t "
                        "FROM zytheq_outbox WHERE status = 'waiting'")
        if row is None or not row["n"]:
            return None
        if row["ready"]:
            return 0.0
        due = parse_ts(row["t"])
        return max((due - _utc(now)).total_seconds(), 0.0) if due else 0.0

    def outbox_sent(self, row_id: int, now: datetime, *, assigned: bool | None, duplicate: bool | None) -> None:
        """The inbox took the job. The stored body is emptied (it is no longer needed)."""
        now_s = ts(now)
        with self.db.write() as c:
            c.execute(
                "UPDATE zytheq_outbox SET status = 'sent', sent_at = ?, updated_at = ?, attempts = attempts + 1, "
                "next_try_at = NULL, hold_until = NULL, last_error = '', assigned = ?, duplicate = ?, payload = ? "
                "WHERE id = ?",
                (now_s, now_s, None if assigned is None else int(assigned),
                 None if duplicate is None else int(duplicate), b"", row_id))

    def outbox_tried(self, row_id: int, now: datetime, error: str, *, next_try_at: datetime | None,
                     counted: bool = True) -> None:
        """A try that did not get through. next_try_at None = no further tries (the row is marked failed).
        counted=False: the fault was not this row's (no connection, a refused key), so it costs it no try."""
        with self.db.write() as c:
            c.execute(
                "UPDATE zytheq_outbox SET attempts = attempts + ?, last_error = ?, next_try_at = ?, status = ?, "
                "updated_at = ? WHERE id = ?",
                (1 if counted else 0, error[:300], ts_opt(next_try_at),
                 "waiting" if next_try_at is not None else "failed", ts(now), row_id))

    def outbox_look_again(self, row_id: int, at: datetime) -> None:
        """A held row (waiting for its description) is looked at again at `at`. Not counted as a try."""
        with self.db.write() as c:
            c.execute("UPDATE zytheq_outbox SET next_try_at = ? WHERE id = ? AND status = 'waiting'", (ts(at), row_id))

    def outbox_set_payload(self, row_id: int, payload: Mapping[str, Any], now: datetime, *,
                           hold_until: datetime | None) -> None:
        with self.db.write() as c:
            c.execute("UPDATE zytheq_outbox SET payload = ?, hold_until = ?, updated_at = ? WHERE id = ?",
                      (_compress(_dumps(dict(payload))), ts_opt(hold_until), ts(now), row_id))

    def outbox_counts(self) -> dict[str, int]:
        out = {status: 0 for status in OUTBOX_STATUSES}
        for r in self._rows("SELECT status, COUNT(*) AS n FROM zytheq_outbox GROUP BY status"):
            out[r["status"]] = int(r["n"])
        return out

    def outbox_preset_counts(self, today: datetime) -> dict[int, tuple[int, int]]:
        """What each saved filter (pipeline.autosend) put into the outbox: id -> (since `today`, in all)."""
        rows = self._rows("SELECT preset_id, COUNT(*) AS n, SUM(created_at >= ?) AS t FROM zytheq_outbox "
                          "WHERE preset_id IS NOT NULL GROUP BY preset_id", (ts(today),))
        return {int(r["preset_id"]): (int(r["t"] or 0), int(r["n"])) for r in rows}

    def jobs_unread(self, job_pks: Sequence[int]) -> set[int]:
        """Of the given jobs, those whose description has not been read yet."""
        out: set[int] = set()
        for chunk in _chunks([int(p) for p in job_pks]):
            out |= {int(r["id"]) for r in self._rows(
                f"SELECT id FROM jobs WHERE details_fetched = 0 AND id IN ({','.join('?' * len(chunk))})", list(chunk))}
        return out

    def outbox_stamp(self) -> str:
        """Changes whenever a row is added, sent, fails or is queued again (for the dashboard's cheap polling)."""
        r = self._row("SELECT COUNT(*) AS n, COALESCE(MAX(updated_at), '') AS t, COALESCE(SUM(status = 'sent'), 0) AS s, "
                      "COALESCE(SUM(status = 'failed'), 0) AS f, COALESCE(MAX(id), 0) AS top FROM zytheq_outbox")
        return f"{r['n']}|{r['t']}|{r['s']}|{r['f']}|{r['top']}"

    def outbox_marks(self, job_pk: int | None = None) -> list[dict[str, Any]]:
        """What the feed shows on its rows: one entry per outbox row whose job is still stored, with that job's
        current group key (the same job in another place carries the mark too). With job_pk: only the rows of
        that posting and of the other postings in its group."""
        sql = ("SELECT o.job_pk, j.group_key, o.candidate_id, o.candidate_name, o.status, o.assigned, o.sent_at, "
               "o.hold_until, o.last_error FROM zytheq_outbox o JOIN jobs j ON j.id = o.job_pk")
        params: tuple[Any, ...] = ()
        if job_pk is not None:
            sql += " WHERE o.job_pk = ? OR j.group_key = (SELECT group_key FROM jobs WHERE id = ?)"
            params = (job_pk, job_pk)
        return [{
            "job": int(r["job_pk"]), "group": r["group_key"], "cid": r["candidate_id"], "name": r["candidate_name"],
            "status": r["status"], "assigned": None if r["assigned"] is None else bool(r["assigned"]),
            "sent_at": r["sent_at"], "held": r["hold_until"] is not None and r["status"] == "waiting",
            "error": r["last_error"],
        } for r in self._rows(sql + " ORDER BY o.id", params)]

    def outbox_list(self, *, status: str | None = None, limit: int = 200) -> list[OutboxRow]:
        """Newest changes first, for the dashboard's outbox window."""
        where, params = "", []
        if status in OUTBOX_STATUSES:
            where, params = " WHERE status = ?", [status]
        rows = self._rows(f"SELECT {_OUTBOX_COLS} FROM zytheq_outbox{where} ORDER BY updated_at DESC, id DESC LIMIT ?",
                          (*params, max(1, min(int(limit), 1000))))
        return [self._outbox_row(r) for r in rows]

    def outbox_requeue_failed(self, now: datetime, row_ids: Sequence[int] | None = None) -> int:
        """Failed rows go back to waiting (all of them, or the given ones). Returns how many."""
        sql = ("UPDATE zytheq_outbox SET status = 'waiting', attempts = 0, next_try_at = NULL, last_error = '', "
               "updated_at = ? WHERE status = 'failed' AND length(payload) > 0")
        with self.db.write() as c:
            if row_ids is None:
                return int(c.execute(sql, (ts(now),)).rowcount or 0)
            n = 0
            for chunk in _chunks([int(i) for i in row_ids]):
                n += int(c.execute(sql + f" AND id IN ({','.join('?' * len(chunk))})", (ts(now), *chunk)).rowcount or 0)
            return n

    def outbox_hurry(self, now: datetime) -> int:
        """Rows waiting for their next try are due now (the owner asked). Rows waiting for a description keep
        their own pace."""
        with self.db.write() as c:
            return int(c.execute("UPDATE zytheq_outbox SET next_try_at = NULL, updated_at = ? WHERE status = 'waiting' "
                                 "AND hold_until IS NULL AND next_try_at IS NOT NULL", (ts(now),)).rowcount or 0)

    def outbox_purge(self, now: datetime, *, sent_days: int = 90, failed_days: int = 60) -> int:
        """Forget old rows: sent ones whose job is no longer stored, and failures nobody retried."""
        with self.db.write() as c:
            a = c.execute("DELETE FROM zytheq_outbox WHERE status = 'sent' AND sent_at < ? "
                          "AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = zytheq_outbox.job_pk)",
                          (ts(now - timedelta(days=sent_days)),)).rowcount or 0
            b = c.execute("DELETE FROM zytheq_outbox WHERE status = 'failed' AND updated_at < ?",
                          (ts(now - timedelta(days=failed_days)),)).rowcount or 0
        return int(a) + int(b)

    # ----- health and exports ----------------------------------------------------------------------------------------------

    def company_health(self, *, problems_only: bool = False) -> list[CompanyHealth]:
        """Per-company table for the Health page (companies in the CSV, problems first)."""
        sql = queries.COMPANY_HEALTH_SQL.format(where=queries.PROBLEM_WHERE if problems_only else "")
        out = []
        for r in self._rows(sql):
            out.append(CompanyHealth(
                id=r["id"], name=r["name"], groups=[str(g) for g in _list(r["groups"])], status=r["status"],
                status_reason=r["status_reason"], ats_type=r["ats_type"], ats_id=r["ats_id"], state=r["state"],
                enabled=bool(r["enabled"]), is_delayed_source=bool(r["is_delayed_source"]),
                careers_url=r["careers_url"], baseline_at=r["baseline_at"], last_success_at=r["last_success_at"],
                last_attempt_at=r["last_attempt_at"], open_jobs_seen=r["open_jobs_seen"], matches=r["matches"],
                consecutive_failures=r["consecutive_failures"], cooloff_until=r["cooloff_until"],
                last_error=r["last_error"]))
        return out

    def health_summary(self, now: datetime, *, today: str | None = None) -> dict[str, Any]:
        """Everything the top of the Health page needs, as plain JSON-able values:
        companies_total/enabled/disabled, by_status {status: {companies, baselining}},
        by_family {family: {status: n, ..., "total": n}}, matches, ai_queue, running (RunRow dict|None),
        last_run (RunRow dict|None), runs_last_day (list of RunRow dicts), chain {entry_key: state dict}."""
        by_status = {r["status"]: {"companies": r["companies"], "baselining": r["baselining"] or 0}
                     for r in self._rows(queries.COVERAGE_BY_STATUS_SQL)}
        by_family: dict[str, dict[str, int]] = {}
        for r in self._rows(queries.COVERAGE_BY_FAMILY_SQL):
            fam = by_family.setdefault(r["family"], {"total": 0})
            fam[r["status"]] = r["companies"]
            fam["total"] += r["companies"]
        counts = self._row("SELECT COUNT(*) AS total, COALESCE(SUM(enabled), 0) AS enabled FROM companies WHERE in_csv = 1")
        running, last = self.running_run(), self.last_run()
        return {
            "companies_total": int(counts["total"]), "companies_enabled": int(counts["enabled"]),
            "companies_disabled": int(counts["total"]) - int(counts["enabled"]),
            "by_status": by_status, "by_family": by_family, "matches": self.count_matches(),
            "ai_queue": self.ai_queue_length(), "running": running.to_dict() if running else None,
            "last_run": last.to_dict() if last else None,
            "runs_last_day": [r.to_dict() for r in self.recent_runs(now - timedelta(days=1))],
            "chain": {k: v.to_dict() for k, v in self.get_chain_states(today).items()},
        }

    def coverage_export_rows(self) -> list[dict[str, Any]]:
        """Rows for reports/coverage.csv, keys = COVERAGE_COLUMNS."""
        return [{
            "name": h.name, "groups": "|".join(h.groups), "status": h.status, "status_reason": h.status_reason,
            "ats_type": h.ats_type, "ats_id": h.ats_id, "state": h.state, "enabled": "yes" if h.enabled else "no",
            "delayed_source": "yes" if h.is_delayed_source else "no", "last_success_at": h.last_success_at or "",
            "last_attempt_at": h.last_attempt_at or "", "open_jobs_seen": "" if h.open_jobs_seen is None else h.open_jobs_seen,
            "matches": h.matches, "consecutive_failures": h.consecutive_failures, "careers_url": h.careers_url,
        } for h in self.company_health()]

    def evidence_export_rows(self) -> list[dict[str, Any]]:
        """Rows for reports/registry_evidence.csv (latest evidence per company), keys = EVIDENCE_COLUMNS."""
        rows = self._rows(
            "SELECT c.name, c.groups, c.website, c.careers_url, c.ats_type, c.ats_id, c.status, c.status_reason, "
            "e.recorded_at, e.page_url, e.redirect_chain, e.pattern, e.snippet, e.ats_type AS e_ats_type, "
            "e.ats_id AS e_ats_id, e.probe_ok, e.probe_reason, e.probe_job_count, e.outcome "
            "FROM companies c LEFT JOIN detection_evidence e ON e.id = "
            "(SELECT MAX(id) FROM detection_evidence WHERE company_id = c.id) "
            "WHERE c.in_csv = 1 ORDER BY c.name COLLATE NOCASE, c.id")
        out = []
        for r in rows:
            out.append({
                "name": r["name"], "groups": "|".join(str(g) for g in _list(r["groups"])), "website": r["website"],
                "careers_url": r["careers_url"], "ats_type": r["ats_type"], "ats_id": r["ats_id"],
                "status": r["status"], "status_reason": r["status_reason"], "recorded_at": r["recorded_at"] or "",
                "page_url": r["page_url"] or "", "redirect_chain": " > ".join(str(u) for u in _list(r["redirect_chain"])),
                "pattern": r["pattern"] or "", "snippet": r["snippet"] or "", "evidence_ats_type": r["e_ats_type"] or "",
                "evidence_ats_id": r["e_ats_id"] or "",
                "probe_ok": "" if r["probe_ok"] is None else ("yes" if r["probe_ok"] else "no"),
                "probe_reason": r["probe_reason"] or "",
                "probe_job_count": "" if r["probe_job_count"] is None else r["probe_job_count"],
                "outcome": r["outcome"] or ""})
        return out


def _is_us_person_hidden(shown: bool, reasons: Sequence[str]) -> bool:
    """True when the only reason a job is hidden is the default-hidden "US persons only" wording."""
    return (not shown) and list(reasons) == [US_PERSON_REASON]


def _merge_locations(members: Sequence[GroupMember], fallback: Sequence[str]) -> list[str]:
    seen: dict[str, None] = {}
    for member in members:
        for loc in member.locations:
            seen.setdefault(loc, None)
    if not seen:
        for loc in fallback:
            seen.setdefault(loc, None)
    return list(seen)
