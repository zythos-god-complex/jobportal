"""Evidence record for one detection decision, and the CSV writer for reports/registry_evidence.csv (PLAN.md section 5)."""
from __future__ import annotations

import csv
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SNIPPET_MAX = 300


def now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


@dataclass
class Evidence:
    company: str
    page_examined: str = ""      # the page on which the pattern was found (or the last page looked at)
    redirect_chain: str = ""     # "start -> ... -> final"; only the first and last hop are visible through PoliteFetcher
    matched_pattern: str = ""    # fingerprint that matched, e.g. "greenhouse: boards.greenhouse.io/<token>"
    snippet: str = ""            # the text around the match
    probe_result: str = ""       # outcome of the adapter probe() call
    checked_at: str = ""
    status: str = ""             # verified | blocked | unsupported | needs_review
    reason: str = ""

    def __post_init__(self) -> None:
        if not self.checked_at:
            self.checked_at = now_iso()
        self.snippet = " ".join(self.snippet.split())[:SNIPPET_MAX]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Evidence:
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})


EVIDENCE_COLUMNS = [f.name for f in fields(Evidence)]


def write_evidence_csv(path: Path, items: Iterable[Evidence]) -> int:
    """Write the evidence file (UTF-8 with BOM so Excel opens it). Returns the number of rows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=EVIDENCE_COLUMNS)
        w.writeheader()
        for ev in items:
            w.writerow(ev.to_dict())
            n += 1
    return n
