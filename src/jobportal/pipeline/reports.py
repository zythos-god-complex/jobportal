"""CSV reports written for the owner: reports/coverage.csv (every cycle) and reports/registry_evidence.csv."""
from __future__ import annotations

import csv
import logging
import os
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from jobportal.store import COVERAGE_COLUMNS, EVIDENCE_COLUMNS, Repository

log = logging.getLogger(__name__)


def _write_csv(path: Path, columns: Sequence[str], rows: Iterable[Mapping[str, Any]]) -> Path | None:
    """Write via a temporary file and rename, so a reader never sees half a file. UTF-8 with BOM so Excel
    opens it correctly. Returns None (and logs) if the file cannot be replaced, e.g. Excel has it open."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    try:
        with tmp.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(columns), extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("could not write %s: %s", path.name, exc)
        return None
    return path


def write_coverage_csv(repo: Repository, reports_dir: Path) -> Path | None:
    """One row per company: group, status and reason, ATS family, last successful fetch, open jobs seen,
    matches, consecutive failures (the store's COVERAGE_COLUMNS)."""
    return _write_csv(Path(reports_dir) / "coverage.csv", COVERAGE_COLUMNS, repo.coverage_export_rows())


def write_evidence_csv(repo: Repository, reports_dir: Path) -> Path | None:
    return _write_csv(Path(reports_dir) / "registry_evidence.csv", EVIDENCE_COLUMNS, repo.evidence_export_rows())
