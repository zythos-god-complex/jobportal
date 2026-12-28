"""Facts extracted from a job (rules first, AI second). Shared by classify/ and pipeline/."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

SPONSORSHIP = ("offered", "not_offered", "not_mentioned")
CLEARANCE = ("none", "preferred", "required")
FACT_FIELDS = ("min_years", "max_years", "sponsorship", "citizen_only", "us_person_only", "clearance", "job_type", "workplace")


@dataclass
class Facts:
    min_years: int | None = None
    max_years: int | None = None            # None with min_years set => open-ended ("5+ years")
    sponsorship: str = "not_mentioned"      # offered | not_offered | not_mentioned
    citizen_only: bool = False              # "must be a US citizen" (always hidden)
    us_person_only: bool = False            # ITAR/EAR "US person", "citizen or permanent resident" (hidden by default)
    clearance: str = "none"                 # none | preferred | required   ("must be able to obtain" = required)
    job_type: str | None = None             # jobs.EMPLOYMENT_TYPES value or None (not stated)
    workplace: str | None = None            # onsite | hybrid | remote | None
    evidence: dict[str, str] = field(default_factory=dict)   # field -> sentence it came from
    source: dict[str, str] = field(default_factory=dict)     # field -> "rules" | "ai" | "ats"
    unsure: list[str] = field(default_factory=list)          # FACT_FIELDS the rules could not settle
    ai_state: str = "not_needed"            # not_needed | pending | done | failed | skipped_optout
    years_preferred: bool = False           # min_years / max_years are only "preferred": shown, never a reason to hide

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_json(cls, s: str | dict[str, Any]) -> "Facts":
        d = json.loads(s) if isinstance(s, str) else s
        return cls(**d)
