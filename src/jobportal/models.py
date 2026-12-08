"""Core data types shared by every module. Plain dataclasses, no I/O."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

# Company lists a row can belong to. "community" = found only through the public job-board directories.
GROUPS = ("fortune500", "sp500", "unicorn", "cloud100", "ai50", "fast500", "vc-sequoia", "vc-a16z", "vc-accel",
          "vc-benchmark", "community")

# Company status values (stored in companies.status)
STATUS_WORKING = "working"
STATUS_BLOCKED = "blocked"
STATUS_UNSUPPORTED = "unsupported"
STATUS_NEEDS_REVIEW = "needs_review"
STATUSES = (STATUS_WORKING, STATUS_BLOCKED, STATUS_UNSUPPORTED, STATUS_NEEDS_REVIEW)

# Normalised employment types an adapter may emit (None = not stated)
EMPLOYMENT_TYPES = ("full_time", "part_time", "contract", "contract_to_hire", "internship", "temporary", "other")
WORKPLACES = ("onsite", "hybrid", "remote")


@dataclass
class Company:
    """One row of config/companies.csv (one career source)."""
    name: str
    groups: list[str] = field(default_factory=list)
    website: str = ""
    careers_url: str = ""
    ats_type: str = ""      # adapter family key, e.g. "greenhouse"; "" = auto-detect
    ats_id: str = ""        # adapter-specific identifier; Workday: "tenant|wdN|site"
    enabled: bool = True
    notes: str = ""

    @property
    def key(self) -> str:
        """Stable identity for DB joins: name + ats_type + ats_id lowercased."""
        return f"{self.name.strip().lower()}|{self.ats_type}|{self.ats_id}"


@dataclass
class Source:
    """What an adapter needs to talk to one career source."""
    company: str
    ats_id: str
    careers_url: str = ""
    params: dict[str, Any] = field(default_factory=dict)


@dataclass
class JobListing:
    """One posting as returned by an adapter's list call (cheap fields only unless the API includes more)."""
    job_id: str                         # stable per source, string
    title: str
    url: str                            # the company's own posting URL
    locations: list[str] = field(default_factory=list)       # raw location strings
    countries: list[str] = field(default_factory=list)       # ISO-3166 alpha-2 where the ATS says so (same order as locations if possible)
    posted_at: datetime | None = None   # the posting's OWN date (tz-aware UTC) if the ATS provides it
    group_key: str | None = None        # ATS-level id shared by the same job in several locations
    employment_type: str | None = None  # one of EMPLOYMENT_TYPES or None
    workplace: str | None = None        # one of WORKPLACES or None
    department: str | None = None
    description: str | None = None      # plain text, only if the list call already contains it
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class JobDetails:
    """Result of an adapter's get_details call. Any field may refine/override the listing."""
    description: str                    # plain text (HTML stripped, whitespace normalised)
    posted_at: datetime | None = None
    locations: list[str] | None = None
    countries: list[str] | None = None
    employment_type: str | None = None
    workplace: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ConditionalState:
    """HTTP validators saved per company between cycles."""
    etag: str | None = None
    last_modified: str | None = None


@dataclass
class ListResult:
    """Outcome of one adapter list call."""
    jobs: list[JobListing] = field(default_factory=list)
    complete: bool = True            # False if we stopped paging early (hit seen jobs) or a page failed -> pipeline must NOT close missing jobs
    not_modified: bool = False       # 304: nothing parsed, treat as successful check with no change
    state: ConditionalState = field(default_factory=ConditionalState)
    total_reported: int | None = None  # source's own total count if given
    requests_made: int = 0


@dataclass
class ProbeResult:
    """Outcome of Adapter.probe(): does this identifier work and belong to the company?"""
    ok: bool
    reason: str = ""
    job_count: int | None = None
    sample_titles: list[str] = field(default_factory=list)
    board_name: str | None = None
    evidence: str = ""
