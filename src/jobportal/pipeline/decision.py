"""The show-or-hide decision for one job (PLAN.md section 10). Pure: no I/O, no clock."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from jobportal.classify.facts import Facts
from jobportal.models import JobListing
from jobportal.pipeline.locations import LocationJudgement, judge_location
from jobportal.pipeline.settings_model import FilterSettings
from jobportal.pipeline.titles import match_role

_TYPE_LABELS = {"part_time": "part-time", "contract": "contract", "contract_to_hire": "contract-to-hire",
                "temporary": "temporary"}


@dataclass
class Decision:
    show: bool
    hidden_reasons: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    role: str | None = None
    role_keyword: str | None = None
    location: LocationJudgement | None = None   # None when the title already failed
    stage: str = "title"                        # last stage that ran: "title" | "location" | "details"
    details_needed: bool = False                # show is provisional until facts are extracted


def decide(listing: JobListing, facts: Facts | None, settings: FilterSettings,
           baseline_at: datetime | None = None) -> Decision:
    """facts=None means the description has not been read yet: only listing-level checks run."""
    match = match_role(listing.title, settings)
    if match is None:
        return Decision(False, ["title matches no role"])
    d = Decision(True, role=match.role, role_keyword=match.keyword, stage="location")
    if match.unsure:
        d.labels.append("role unsure")       # the AI could not be sure from the title alone
    workplace = listing.workplace or (facts.workplace if facts else None)
    d.location = judge_location(listing.locations, listing.countries, workplace, settings)
    if d.location.status == "non_us":
        return _hide(d, "all locations are outside the US")
    if d.location.label:
        d.labels.append(d.location.label)
    _check_posted(d, listing, baseline_at)
    _check_job_type(d, (facts.job_type if facts else None) or listing.employment_type, settings)
    if facts is None:
        d.details_needed = d.show
        return d
    d.stage = "details"
    _check_facts(d, facts, settings)
    return d


def _hide(d: Decision, reason: str) -> Decision:
    d.show = False
    d.hidden_reasons.append(reason)
    return d


def _check_posted(d: Decision, listing: JobListing, baseline_at: datetime | None) -> None:
    if baseline_at and listing.posted_at and listing.posted_at < baseline_at:
        _hide(d, "posted before the company's baseline (old)")


def _check_job_type(d: Decision, job_type: str | None, settings: FilterSettings) -> None:
    if job_type is None:
        d.labels.append("type not stated")
    elif job_type not in settings.job_types_shown:
        _hide(d, f"job type not shown: {job_type.replace('_', '-')}")
    elif job_type in _TYPE_LABELS:
        d.labels.append(_TYPE_LABELS[job_type])


def _check_facts(d: Decision, facts: Facts, settings: FilterSettings) -> None:
    if facts.clearance == "required":
        _hide(d, "security clearance required")
    elif facts.clearance == "preferred":
        d.labels.append("clearance preferred")
    if facts.citizen_only:
        _hide(d, "US citizens only")
    if facts.us_person_only and not settings.show_us_person_only:
        _hide(d, "US persons only")
    _check_experience(d, facts, settings)
    if facts.sponsorship == "not_offered":
        d.labels.append("visa sponsorship not offered")
        if settings.hide_no_sponsorship:
            _hide(d, "no visa sponsorship")
    elif facts.sponsorship == "offered":
        d.labels.append("visa sponsorship offered")


def _check_experience(d: Decision, facts: Facts, settings: FilterSettings) -> None:
    lo, hi, mode = settings.experience_min, settings.experience_max, settings.experience_mode
    low, high = facts.min_years, facts.max_years
    if low is None and high is None:
        d.labels.append("experience not stated")
    elif facts.years_preferred:
        d.labels.append("experience preferred")     # not a requirement, so never a reason to hide
    elif high is not None:  # bounded range: must overlap the wanted range
        if max(low or 0, lo) > min(high, hi):
            _hide(d, f"experience {low or 0} to {high} years is outside {lo} to {hi}")
    elif mode == "open_ended_2_to_6" and not lo - 1 <= low <= hi:
        _hide(d, f"minimum {low}+ years is outside {lo - 1} to {hi}")
    elif mode == "min_in_range" and not lo <= low <= hi:
        _hide(d, f"minimum {low}+ years is outside {lo} to {hi}")
