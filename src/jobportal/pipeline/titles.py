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


AI_PREFIX = "ai: "   # RoleMatch.keyword of a title the AI sorted: "ai: <core>"

# Title verdicts from the AI (and the owner's corrections): core -> (role key or "" for none, unsure).
# Loaded from the store at start-up and updated as answers arrive; match_role falls back on it.
_VERDICTS: dict[str, tuple[str, bool]] = {}

_BRACKETS = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_REQ_ID = re.compile(r"^(?:[a-z]{0,3}\d{3,}[a-z]?|\d+)$")     # requisition numbers and bare numbers
_CORE_NOISE = {"remote", "hybrid", "onsite", "usa"}


@dataclass(frozen=True)
class RoleMatch:
    role: str
    keyword: str  # the normalised include phrase that matched, for display ("ai: <core>" when the AI sorted it)
    unsure: bool = False   # the AI could not be sure from the title alone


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


@lru_cache(maxsize=8192)
def title_core(title: str) -> str:
    """The title reduced to what decides its role: brackets, level words, requisition numbers and work-mode
    words removed. "Senior Software Engineer II, Payments (Remote)" -> "software engineer payments".
    The AI sorts each core once; every later title with the same core reuses the answer."""
    text = _BRACKETS.sub(" ", _fold(title))
    words = [w for w in _clean(_unreverse(text)).split()
             if w not in _LEVELS and w not in _CORE_NOISE and not _REQ_ID.match(w)]
    return " ".join(words)[:120]


def set_title_verdicts(verdicts: dict[str, tuple[str, bool]]) -> None:
    """Replace the in-memory verdicts (start-up)."""
    _VERDICTS.clear()
    _VERDICTS.update(verdicts)


def update_title_verdicts(verdicts: dict[str, tuple[str, bool]]) -> None:
    _VERDICTS.update(verdicts)


def title_verdict(core: str) -> tuple[str, bool] | None:
    return _VERDICTS.get(core)


def ai_candidate(title: str, settings: FilterSettings) -> str | None:
    """The core to send to the AI for a title that matched no role, or None when it should not be sent:
    a phrase of the owner's matched but one of his exclude phrases blocked it (his rule stands), the core is
    empty, or the core already has a verdict."""
    norm = normalise_title(title)
    if any(_include_hit(norm, settings.roles[role]) for role in ROLE_ORDER):
        return None
    core = title_core(title)
    if not core or core in _VERDICTS:
        return None
    return core


def _ai_match(title: str, norm: str, settings: FilterSettings) -> RoleMatch | None:
    if not _VERDICTS:
        return None
    core = title_core(title)
    verdict = _VERDICTS.get(core)
    if not verdict or not verdict[0]:
        return None
    rule = settings.roles.get(verdict[0])
    if rule is None or _excluded(norm, rule):     # the owner's exclude phrases always win over the AI
        return None
    return RoleMatch(verdict[0], AI_PREFIX + core, verdict[1])


def match_role(title: str, settings: FilterSettings) -> RoleMatch | None:
    """First role in ROLE_ORDER with an include hit and no exclude hit. A title that matches no phrase falls
    back on the AI's stored verdict for its core. None if no role matches."""
    norm = normalise_title(title)
    for role in ROLE_ORDER:
        rule = settings.roles[role]
        keyword = _include_hit(norm, rule)
        if keyword and not _excluded(norm, rule):
            return RoleMatch(role, keyword)
    return _ai_match(title, norm, settings)
