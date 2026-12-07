"""Title normalisation and role matching (PLAN.md section 10, "Title matching")."""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from jobportal.pipeline.settings_model import ROLE_ORDER, FilterSettings, RoleRule

_ABBREVIATIONS = {
    "sr": "senior", "jr": "junior", "swe": "software engineer", "sde": "software development engineer",
    "sw": "software", "pm": "product manager", "apm": "associate product manager",
    "ml": "machine learning", "mle": "machine learning engineer", "genai": "generative ai",
    "mgr": "manager",
}
_PHRASE_ABBREVIATIONS = (("gen ai", "generative ai"),)

# Words that may sit around a bare role noun without being a domain ("Senior Engineer II, Backend").
_NOUNS = {"engineer", "developer", "manager", "analyst", "architect", "scientist", "owner"}
_LEVELS = {"senior", "sr", "junior", "jr", "staff", "principal", "associate", "distinguished",
           "i", "ii", "iii", "iv", "v", "1", "2", "3", "4", "5"}


@dataclass(frozen=True)
class RoleMatch:
    role: str
    keyword: str  # the normalised include phrase that matched, for display


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return s.lower().replace("&", " and ")


def _unreverse(title: str) -> str:
    """'engineer, software' -> 'software engineer'; leaves 'software engineer, security' alone."""
    parts = [p.strip() for p in title.split(",")]
    if len(parts) < 2:
        return title
    words = parts[0].split()
    nouns = [i for i, w in enumerate(words) if w in _NOUNS]
    others = [w for w in words if w not in _NOUNS]
    if len(nouns) != 1 or any(w not in _LEVELS for w in others):
        return title
    i = nouns[0]
    return " ".join(words[:i] + [parts[1]] + words[i:] + parts[2:])


def _clean(s: str) -> str:
    s = re.sub(r"[^a-z0-9]+", " ", s.replace("'", ""))
    for src, dst in _PHRASE_ABBREVIATIONS:
        s = re.sub(rf"\b{src}\b", dst, s)
    return " ".join(_ABBREVIATIONS.get(w, w) for w in s.split())


@lru_cache(maxsize=4096)
def normalise_title(title: str) -> str:
    return _clean(_unreverse(_fold(title)))


def _has(norm: str, phrase: str) -> bool:
    return f" {phrase} " in f" {norm} "


def _first_hit(norm: str, phrases: list[str]) -> str | None:
    return next((p for p in map(normalise_title, phrases) if _has(norm, p)), None)


def _excluded(norm: str, rule: RoleRule) -> bool:
    for raw in rule.exclude:
        phrase = normalise_title(raw)
        if _has(norm, phrase) and not _first_hit(norm, rule.exclude_unless.get(raw, [])):
            return True
    return False


def _include_hit(norm: str, rule: RoleRule) -> str | None:
    for raw in rule.include:
        phrase = normalise_title(raw)
        if not _has(norm, phrase):
            continue
        needed = rule.include_requires.get(raw)
        if needed is None or _first_hit(norm, needed):
            return phrase
    return None


def match_role(title: str, settings: FilterSettings) -> RoleMatch | None:
    """First role in ROLE_ORDER with an include hit and no exclude hit; None if no role matches."""
    norm = normalise_title(title)
    for role in ROLE_ORDER:
        rule = settings.roles[role]
        keyword = _include_hit(norm, rule)
        if keyword and not _excluded(norm, rule):
            return RoleMatch(role, keyword)
    return None
