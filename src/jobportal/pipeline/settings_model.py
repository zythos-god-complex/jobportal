"""User-editable filter settings with the defaults from PLAN.md section 10."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from jobportal.models import EMPLOYMENT_TYPES

ROLE_ORDER = ("product_manager", "business_analyst", "ai_engineer", "software_engineer", "cybersecurity")

EXPERIENCE_MODES = ("open_ended_show_all", "open_ended_2_to_6", "min_in_range")

# "ml" is expanded to "machine learning" by the title normaliser, so companions are written expanded.
_AI_COMPANIONS = ["ai", "machine learning"]


@dataclass
class RoleRule:
    """Phrases for one role. Phrases are matched as whole words after title normalisation."""
    include: list[str]
    exclude: list[str] = field(default_factory=list)
    # include phrase -> the title must also contain one of these phrases
    include_requires: dict[str, list[str]] = field(default_factory=dict)
    # exclude phrase -> ignored when the title contains one of these phrases
    exclude_unless: dict[str, list[str]] = field(default_factory=dict)


def default_roles() -> dict[str, RoleRule]:
    return {
        "product_manager": RoleRule(
            include=["product manager", "product management", "product owner", "product lead",
                     "group product manager", "technical product manager"],
            exclude=["project manager", "program manager", "product marketing", "production manager"],
        ),
        "business_analyst": RoleRule(
            include=["business analyst", "business systems analyst", "business analysis",
                     "IT business analyst", "technical business analyst"],
        ),
        "ai_engineer": RoleRule(
            include=["AI engineer", "ML engineer", "machine learning engineer", "GenAI engineer",
                     "generative AI engineer", "LLM engineer", "applied AI engineer", "MLOps engineer",
                     "NLP engineer", "deep learning engineer", "computer vision engineer",
                     "applied scientist", "machine learning scientist", "research engineer"],
            exclude=["manager", "director"],
            include_requires={"research engineer": list(_AI_COMPANIONS)},
        ),
        "software_engineer": RoleRule(
            include=["software engineer", "software developer", "software development engineer", "SDE",
                     "backend", "back end", "frontend", "front end", "full stack", "fullstack",
                     "web developer", "mobile engineer", "iOS engineer", "iOS developer",
                     "Android engineer", "Android developer", "application developer",
                     "member of technical staff"],
            exclude=["engineering manager", "director", "sales engineer"],
        ),
        "cybersecurity": RoleRule(
            include=["security engineer", "security analyst", "SOC", "security operations",
                     "application security", "AppSec", "cloud security", "product security",
                     "cybersecurity", "information security", "InfoSec", "security architect",
                     "penetration tester", "red team", "detection engineer", "incident response",
                     "threat intelligence", "vulnerability management", "DevSecOps"],
            exclude=["security guard", "security officer", "physical security", "loss prevention"],
            exclude_unless={"security officer": ["information", "cyber"]},
        ),
    }


@dataclass
class FilterSettings:
    roles: dict[str, RoleRule] = field(default_factory=default_roles)
    experience_min: int = 3
    experience_max: int = 6
    experience_mode: str = "open_ended_show_all"
    job_types_shown: list[str] = field(
        default_factory=lambda: ["full_time", "contract", "contract_to_hire", "part_time", "temporary", "other"])
    hide_no_sponsorship: bool = False
    show_us_person_only: bool = False

    def to_json(self) -> str:
        return json.dumps(_to_dict(self), sort_keys=True)

    @classmethod
    def from_json(cls, s: str | dict[str, Any]) -> FilterSettings:
        """Missing keys take defaults; wrong types or unknown values raise ValueError."""
        d = json.loads(s) if isinstance(s, str) else s
        if not isinstance(d, dict):
            raise ValueError("settings must be a JSON object")
        base = cls()
        lo = _int(d, "experience_min", base.experience_min)
        hi = _int(d, "experience_max", base.experience_max)
        if lo > hi:
            raise ValueError("experience_min must not exceed experience_max")
        mode = d.get("experience_mode", base.experience_mode)
        if mode not in EXPERIENCE_MODES:
            raise ValueError(f"experience_mode must be one of {EXPERIENCE_MODES}")
        types = d.get("job_types_shown", base.job_types_shown)
        if not isinstance(types, list) or any(t not in EMPLOYMENT_TYPES for t in types):
            raise ValueError(f"job_types_shown must be a list of {EMPLOYMENT_TYPES}")
        return cls(
            roles=_roles_from(d.get("roles"), base.roles),
            experience_min=lo, experience_max=hi, experience_mode=mode, job_types_shown=list(types),
            hide_no_sponsorship=_bool(d, "hide_no_sponsorship", base.hide_no_sponsorship),
            show_us_person_only=_bool(d, "show_us_person_only", base.show_us_person_only),
        )


def _to_dict(s: FilterSettings) -> dict[str, Any]:
    return {
        "roles": {k: vars(r) for k, r in s.roles.items()},
        "experience_min": s.experience_min, "experience_max": s.experience_max,
        "experience_mode": s.experience_mode, "job_types_shown": s.job_types_shown,
        "hide_no_sponsorship": s.hide_no_sponsorship, "show_us_person_only": s.show_us_person_only,
    }


def _int(d: dict[str, Any], key: str, default: int) -> int:
    v = d.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise ValueError(f"{key} must be a non-negative integer")
    return v


def _bool(d: dict[str, Any], key: str, default: bool) -> bool:
    v = d.get(key, default)
    if not isinstance(v, bool):
        raise ValueError(f"{key} must be true or false")
    return v


def _phrases(v: Any, what: str) -> list[str]:
    if not isinstance(v, list) or any(not isinstance(p, str) or not p.strip() for p in v):
        raise ValueError(f"{what} must be a list of non-empty strings")
    return [p.strip() for p in v]


def _phrase_map(v: Any, what: str) -> dict[str, list[str]]:
    if not isinstance(v, dict):
        raise ValueError(f"{what} must be an object")
    return {k: _phrases(p, what) for k, p in v.items()}


def _roles_from(v: Any, base: dict[str, RoleRule]) -> dict[str, RoleRule]:
    if v is None:
        return base
    if not isinstance(v, dict) or set(v) - set(ROLE_ORDER):
        raise ValueError(f"roles must be an object keyed by {ROLE_ORDER}")
    out = dict(base)
    for role, rd in v.items():
        if not isinstance(rd, dict):
            raise ValueError(f"role {role} must be an object")
        dflt = base[role]
        out[role] = RoleRule(
            include=_phrases(rd.get("include", dflt.include), f"{role}.include"),
            exclude=_phrases(rd.get("exclude", dflt.exclude), f"{role}.exclude"),
            include_requires=_phrase_map(rd.get("include_requires", dflt.include_requires), f"{role}.include_requires"),
            exclude_unless=_phrase_map(rd.get("exclude_unless", dflt.exclude_unless), f"{role}.exclude_unless"),
        )
    return out
