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


# "Front end" is also the checkout area of a shop ("Front End Clerk", "Front End Supervisor"). These two phrases
# count as software only next to one of the words below, unless the owner's settings say what they need.
_SHOP_PHRASES = {"front end", "back end"}
_SOFTWARE_WORDS = ["engineer", "engineers", "engineering", "developer", "developers", "development", "software", "web",
                   "programmer", "architect", "full stack", "fullstack", "javascript", "typescript", "react", "angular",
                   "vue", "node", "nodejs", "java", "python", "golang", "ruby", "rails", "php", "net", "dotnet", "scala",
                   "kotlin", "rust", "ui", "ux", "api", "apis", "platform", "ai", "machine learning"]

# Titles that need no AI to be told apart (clearly_no_role). A title is one of the five roles only when it contains
# at least one of the hint words; most of what large employers post (nurses, drivers, store staff) has none.
_HINT_WORDS = frozenset("""
engineer engineers engineering developer developers development dev devs devops devsecops programmer programmers
programming coder coding software firmware embedded web website app apps application applications mobile ios android
frontend backend fullstack stack sde sdet architect architects architecture analyst analysts analysis analytics product
products scientist scientists ai llm llms generative genai nlp mlops llmops data algorithm algorithms robotics
robot robots autonomy autonomous perception vision simulation quant quantitative research researcher cyber cybersecurity
security infosec appsec soc siem iam identity grc threat vulnerability penetration pentest pentester offensive forensic
forensics malware cryptography crypto blockchain solidity cloud aws azure gcp kubernetes linux unix java javascript
typescript python golang rust ruby rails php react angular vue node nodejs net dotnet scala kotlin swift sql salesforce
servicenow sap erp oracle workday guidewire pega mulesoft sharepoint dynamics appian snowflake databricks api apis saas
sre infrastructure platform platforms system systems technical technology technologies technologist tech it information
computer computing hacker game games gameplay graphics unity unreal compiler kernel runtime database etl agile scrum
requirements automation qa test tester testing functional integration integrations
""".split())
_HINT_PHRASES = ("front end", "back end", "machine learning", "deep learning", "full stack")
# Words that settle a title as none of the roles whatever else it says (it matched no phrase of the owner's before).
_OTHER_JOB_WORDS = frozenset("""
nurse nurses nursing rn lpn lvn cna physician surgeon dentist dental hygienist pharmacist pharmacy therapist
veterinarian veterinary phlebotomist sonographer paramedic caregiver cashier clerk barista janitor custodian housekeeper
housekeeping cook chef baker butcher deli bartender dishwasher stocker forklift welder electrician plumber carpenter
machinist mechanic mechanics teller attorney paralegal recruiter recruiters guard guards teacher tutor nanny stylist
esthetician cosmetologist merchandiser intern interns internship apprentice apprenticeship
""".split())
_GENERIC_WORDS = frozenset("""
manager management lead leader group senior staff member of and the a in for to specialist associate officer operations
team director head chief consultant coordinator assistant owner business process program project front back end full
red learning deep response applied time
""".split())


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
        if needed is None and phrase in _SHOP_PHRASES:
            needed = _SOFTWARE_WORDS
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


@lru_cache(maxsize=64)
def _phrase_words(phrases: tuple[str, ...]) -> frozenset[str]:
    """The telling words of the owner's own include phrases ("data scientist" -> data, scientist)."""
    return frozenset(w for p in phrases for w in normalise_title(p).split()) - _GENERIC_WORDS


def clearly_no_role(core: str, settings: FilterSettings) -> bool:
    """True when a title core that matched no phrase can be settled as "none of the roles" without the AI:
    it names another kind of job, or holds no word that any of the roles' titles would hold. Everything in
    doubt is False and goes to the AI."""
    words = set(core.split())
    if words & _OTHER_JOB_WORDS:
        return True
    if words & _HINT_WORDS or any(_has(core, p) for p in _HINT_PHRASES):
        return False
    own = _phrase_words(tuple(p for role in ROLE_ORDER for p in settings.roles[role].include))
    return not words & own


def ai_candidate(title: str, settings: FilterSettings) -> str | None:
    """The core to send to the AI for a title that matched no role, or None when it should not be sent:
    a phrase of the owner's matched but one of his exclude phrases blocked it (his rule stands), the core is
    empty, the core already has a verdict, or it is clearly none of the roles (clearly_no_role)."""
    norm = normalise_title(title)
    if any(_include_hit(norm, settings.roles[role]) for role in ROLE_ORDER):
        return None
    core = title_core(title)
    if not core or core in _VERDICTS or clearly_no_role(core, settings):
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
