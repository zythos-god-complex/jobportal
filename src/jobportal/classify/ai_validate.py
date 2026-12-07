"""Validation of the model's JSON answer. Nothing leaves here that was not checked.

Rules: valid JSON object; only requested fields are considered; each field is {"value", "evidence"};
years are integers 0..30 with min <= max; enums are valid; every non-null value needs an evidence quote (>= 12 chars, 2 words) that must appear in the
excerpt that was sent (whitespace-normalised substring). A field that fails is dropped, never repaired.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from jobportal.classify.facts import CLEARANCE, SPONSORSHIP
from jobportal.models import EMPLOYMENT_TYPES, WORKPLACES

MAX_YEARS = 30
MAX_EVIDENCE_CHARS = 300
MIN_EVIDENCE_CHARS = 12
MIN_EVIDENCE_WORDS = 2

_ENUMS: dict[str, tuple[str, ...]] = {
    "sponsorship": SPONSORSHIP,
    "clearance": CLEARANCE,
    "job_type": EMPLOYMENT_TYPES,
    "workplace": WORKPLACES,
}
_BOOLS = ("citizen_only", "us_person_only")
_YEARS = ("min_years", "max_years")
_NUMBER_WORDS = {
    0: ("zero", "no"), 1: ("one", "a", "an"), 2: ("two",), 3: ("three",), 4: ("four",), 5: ("five",), 6: ("six",),
    7: ("seven",), 8: ("eight",), 9: ("nine",), 10: ("ten",), 11: ("eleven",), 12: ("twelve",), 15: ("fifteen",),
    20: ("twenty",),
}


def _number_in_evidence(value: int, evidence: str) -> bool:
    low = evidence.lower()
    if re.search(rf"(?<![\d.]){value}(?![\d])", low):
        return True
    return any(re.search(rf"\b{w}\b", low) for w in _NUMBER_WORDS.get(value, ()))


@dataclass
class ValidationResult:
    values: dict[str, dict[str, Any]] = field(default_factory=dict)   # field -> {"value", "evidence"}
    problems: list[str] = field(default_factory=list)                 # why fields/answers were rejected
    parsed: bool = True                                               # False: not a usable JSON object at all

    @property
    def usable(self) -> bool:
        """The answer counts as valid unless it was unparsable, or it filled things and every one was rejected."""
        return self.parsed and (bool(self.values) or not self.problems)


def normalize_ws(text: str) -> str:
    return " ".join(text.split())


def _strip_json_fence(text: str) -> str:
    s = text.strip()
    if s.startswith("```"):
        s = s.split("\n", 1)[1] if "\n" in s else ""
        s = s.rsplit("```", 1)[0]
    return s.strip()


def _check_value(name: str, value: Any) -> str | None:
    """Return a problem description, or None if `value` is acceptable (non-null) for `name`."""
    if name in _YEARS:
        if isinstance(value, bool) or not isinstance(value, int):
            return "not an integer"
        if not 0 <= value <= MAX_YEARS:
            return f"outside 0..{MAX_YEARS}"
    elif name in _BOOLS:
        if not isinstance(value, bool):
            return "not a boolean"
    elif name in _ENUMS:
        if not isinstance(value, str) or value not in _ENUMS[name]:
            return "not an allowed value"
    return None


def validate_answer(raw: str, excerpt: str, requested: list[str]) -> ValidationResult:
    """Validate the model's message content against the excerpt that was sent."""
    result = ValidationResult()
    try:
        data = json.loads(_strip_json_fence(raw))
    except (ValueError, TypeError):
        return ValidationResult(parsed=False, problems=["answer is not valid JSON"])
    if not isinstance(data, dict):
        return ValidationResult(parsed=False, problems=["answer is not a JSON object"])

    haystack = normalize_ws(excerpt)
    for name in requested:
        item = data.get(name)
        if item is None:
            result.problems.append(f"{name}: missing")
            continue
        if not isinstance(item, dict) or "value" not in item:
            result.problems.append(f"{name}: not a {{value, evidence}} object")
            continue
        value = item["value"]
        if value is None:
            continue   # model declined to fill it; fine, the field simply stays unsure
        problem = _check_value(name, value)
        if problem:
            result.problems.append(f"{name}: value {problem}")
            continue
        evidence = item.get("evidence", "")
        if not isinstance(evidence, str):
            result.problems.append(f"{name}: evidence is not text")
            continue
        evidence = normalize_ws(evidence)
        if len(evidence) > MAX_EVIDENCE_CHARS:
            result.problems.append(f"{name}: evidence too long")
            continue
        # Every non-null value needs a real quote: the excerpt holds only trigger sentences, so "nothing stated"
        # without a quote is not accepted either.
        if len(evidence) < MIN_EVIDENCE_CHARS or len(evidence.split()) < MIN_EVIDENCE_WORDS:
            result.problems.append(f"{name}: evidence missing or too short")
            continue
        if evidence not in haystack:
            result.problems.append(f"{name}: evidence quote not found in the excerpt")
            continue
        if name in _YEARS and not _number_in_evidence(value, evidence):
            result.problems.append(f"{name}: evidence does not contain the number {value}")
            continue
        result.values[name] = {"value": value, "evidence": evidence}

    lo, hi = result.values.get("min_years"), result.values.get("max_years")
    if lo and hi and lo["value"] > hi["value"]:
        del result.values["min_years"], result.values["max_years"]
        result.problems.append("min_years > max_years: both rejected")
    return result
