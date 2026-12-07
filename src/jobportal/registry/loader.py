"""Read config/companies.csv (Excel friendly) and sync it into the store.

A file that cannot be used at all keeps the last good copy in force: the store already holds the rows of the
last successful load, so a bad save is simply not applied. The outcome is stored under the setting
"registry_load" for the Health page.
"""
from __future__ import annotations

import csv
import io
import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from jobportal.models import GROUPS, Company
from jobportal.store import Repository, utcnow
from jobportal.store.db import ts

log = logging.getLogger(__name__)

SETTING_KEY = "registry_load"
_TRUE = {"yes", "y", "true", "1", "x", "ja", "si"}
_FALSE = {"no", "n", "false", "0"}
_COLUMNS = ("name", "groups", "website", "careers_url", "ats_type", "ats_id", "enabled", "notes")
_GROUP_SPLIT = ("|", ";", ",")


@dataclass
class CsvLoad:
    """Result of parsing the file (no store access)."""
    companies: list[Company] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)   # per-row problems; the file is still usable
    fatal: str | None = None                           # whole file unusable; companies is empty then
    transient: bool = False                            # the file could not be read right now; retry next time


@dataclass
class RegistryStatus:
    """What the Health page shows about the last load attempt."""
    ok: bool
    loaded_at: str
    rows: int = 0
    errors: list[str] = field(default_factory=list)
    fatal: str | None = None
    changed: bool = False           # the store was updated by this call
    added: int = 0
    updated: int = 0
    removed: int = 0
    ats_changed: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _decode(raw: bytes) -> str:
    """UTF-8 (BOM allowed) first; Excel's plain "CSV" on Windows is cp1252, so fall back to that."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _delimiter(text: str) -> str:
    """Excel in many locales saves with semicolons; pick the one the header line uses most."""
    header = text.split("\n", 1)[0]
    return max((",", ";", "\t"), key=header.count)


def _parse_enabled(value: str, line: int, errors: list[str]) -> bool:
    v = value.strip().lower()
    if not v or v in _TRUE:
        return True
    if v in _FALSE:
        return False
    errors.append(f"line {line}: enabled must be yes or no, got {value!r}; treated as yes")
    return True


def _parse_groups(value: str, line: int, errors: list[str]) -> list[str]:
    raw = value
    for sep in _GROUP_SPLIT[1:]:
        raw = raw.replace(sep, _GROUP_SPLIT[0])
    out: list[str] = []
    for token in (t.strip().lower() for t in raw.split(_GROUP_SPLIT[0])):
        if not token:
            continue
        if token not in GROUPS:
            errors.append(f"line {line}: unknown group {token!r} ignored (known: {', '.join(GROUPS)})")
        elif token not in out:
            out.append(token)
    return out


def parse_companies_csv(raw: bytes) -> CsvLoad:
    """Parse the file content. Tolerates missing columns (only `name` is required) and unknown extra columns."""
    text = _decode(raw)
    if not text.strip():
        return CsvLoad(fatal="the file is empty")
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
        rows = list(reader)
    except csv.Error as exc:
        return CsvLoad(fatal=f"not a valid CSV file: {exc}")
    header = [h.strip().lower().lstrip("﻿") for h in rows[0]]
    if "name" not in header:
        return CsvLoad(fatal="the header row has no 'name' column")
    index = {col: header.index(col) for col in _COLUMNS if col in header}
    result = CsvLoad()
    seen: dict[str, int] = {}
    for line, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue

        def cell(col: str, _row: list[str] = row) -> str:
            i = index.get(col)
            return _row[i].strip() if i is not None and i < len(_row) else ""

        name = cell("name")
        if not name:
            result.errors.append(f"line {line}: row has no name; skipped")
            continue
        company = Company(
            name=name,
            groups=_parse_groups(cell("groups"), line, result.errors),
            website=cell("website"),
            careers_url=cell("careers_url"),
            ats_type=cell("ats_type").lower(),
            ats_id=cell("ats_id"),
            enabled=_parse_enabled(cell("enabled"), line, result.errors),
            notes=cell("notes"),
        )
        if company.key in seen:
            result.errors.append(f"line {line}: duplicate of line {seen[company.key]} ({name}); skipped")
            continue
        seen[company.key] = line
        result.companies.append(company)
    if not result.companies:
        return CsvLoad(errors=result.errors, fatal="the file has no usable company rows")
    return result


class RegistryLoader:
    """Keeps the store in step with companies.csv, reloading only when the file changed."""

    def __init__(self, path: Path, repo: Repository) -> None:
        self.path = Path(path)
        self.repo = repo
        self._signature: tuple[int, int] | None = None   # (mtime_ns, size) of the last file we acted on
        self._acted = False                              # a load was attempted (a missing file has no signature)
        self.status: RegistryStatus | None = None

    def _current_signature(self) -> tuple[int, int] | None:
        try:
            st = self.path.stat()
        except OSError:
            return None
        return (st.st_mtime_ns, st.st_size)

    def has_changed(self) -> bool:
        return not self._acted or self._current_signature() != self._signature

    def reload_if_changed(self, now: datetime | None = None) -> RegistryStatus | None:
        """Sync when the file's mtime or size differs from the last attempt. Returns the status of a new
        attempt, or None when nothing changed. Never raises for file problems."""
        if not self.has_changed():
            return None
        return self.reload(now)

    def reload(self, now: datetime | None = None) -> RegistryStatus:
        now = now or utcnow()
        signature = self._current_signature()
        parsed = self._read()
        if parsed.fatal:
            status = RegistryStatus(ok=False, loaded_at=ts(now), errors=parsed.errors, fatal=parsed.fatal)
            log.error("companies.csv not applied, keeping the last good copy: %s", parsed.fatal)
        else:
            sync = self.repo.upsert_companies_from_csv_rows(parsed.companies, now)
            status = RegistryStatus(
                ok=True, loaded_at=ts(now), rows=len(parsed.companies), errors=parsed.errors, changed=True,
                added=sync.added, updated=sync.updated, removed=sync.removed, ats_changed=sync.ats_changed)
            log.info("companies.csv loaded: %d rows (%d added, %d removed, %d with a new ATS), %d row problems",
                     len(parsed.companies), sync.added, sync.removed, sync.ats_changed, len(parsed.errors))
        self.repo.set_setting(SETTING_KEY, status.to_dict(), now)
        # A signature is kept even for a bad file so it is not re-parsed every cycle; the next edit changes it.
        if not parsed.transient:
            self._signature = signature
            self._acted = True
        self.status = status
        return status

    def _read(self) -> CsvLoad:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return CsvLoad(fatal=f"{self.path.name} not found")
        except OSError as exc:   # e.g. Excel has it locked while saving
            return CsvLoad(fatal=f"cannot read {self.path.name}: {exc}", transient=True)
        return parse_companies_csv(raw)
