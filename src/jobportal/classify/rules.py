"""Rules-based reader for job descriptions (PLAN.md section 11, "Rules first").

Extracts years of experience, sponsorship, citizenship / US-person flags, clearance, job type and
workplace from plain text. Every extracted value records the sentence it came from. Anything the
rules cannot settle goes into Facts.unsure: an unsure field is better than a confidently wrong one.
Pure functions, deterministic, no I/O.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

from jobportal.classify import patterns as P
from jobportal.classify.facts import FACT_FIELDS, Facts

SOURCE_RULES = "rules"
SOURCE_ATS = "ats"
YEARS_FIELDS = ("min_years", "max_years")
_MAX_YEARS = 30
_EVIDENCE_MAX = 400


@dataclass(frozen=True, slots=True)
class Sentence:
    """One sentence (or heading line) of a description plus the section it sits in."""
    text: str
    section: str | None   # "required" | "preferred" | None, from the nearest preceding heading
    heading: bool


# --------------------------------------------------------------------------------------
# Segmentation
# --------------------------------------------------------------------------------------

def _is_heading(line: str) -> bool:
    if len(line) > 80:
        return False
    if line.endswith(":"):
        return True
    words = line.split()
    if not words or len(words) > 6 or line[-1] in ".,;!?":
        return False
    return all(w[0].isupper() or not w[0].isalpha() or w.lower() in P.SMALL_WORDS for w in words)


def _heading_section(line: str, current: str | None) -> str | None:
    if P.PREF_HEADING.search(line):
        return "preferred"
    if P.REQ_HEADING.search(line):
        return "required"
    # A long colon-terminated lead-in ("You will have the following:") keeps the section running.
    if len(line.split()) > 6:
        return current
    return None


def _split_line(line: str) -> list[str]:
    pieces: list[str] = []
    start = 0
    for m in P.SENTENCE_BOUNDARY.finditer(line):
        end = m.end()
        piece = line[start:end]
        if piece.endswith(".") and piece.rsplit(None, 1)[-1].lower() in P.ABBREVIATIONS:
            continue
        pieces.append(piece.strip())
        start = end
    pieces.append(line[start:].strip())
    return [p for p in pieces if p]


def segment(text: str) -> list[Sentence]:
    """Split plain text into sentences, one per bullet/line at minimum, tracking the section."""
    text = P.BULLET_CHARS.sub("\n• ", text.translate(P.TRANSLATE))
    out: list[Sentence] = []
    section: str | None = None
    for raw in text.split("\n"):
        line = P.WHITESPACE.sub(" ", raw).strip()
        if not line:
            continue
        bullet = False
        m = P.BULLET_PREFIX.match(line)
        if m:
            bullet = True
            line = line[m.end():].strip()
            if not line:
                continue
        if not bullet and _is_heading(line):
            section = _heading_section(line, section)
            out.append(Sentence(line, section, True))
            continue
        out.extend(Sentence(piece, section, False) for piece in _split_line(line))
    return out


# --------------------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------------------

def _clip(text: str) -> str:
    return text if len(text) <= _EVIDENCE_MAX else text[: _EVIDENCE_MAX - 3].rstrip() + "..."


def _num(token: str) -> int:
    return int(token) if token.isdigit() else P.NUMBER_WORDS[token.lower()]


def _around(lows: list[str], i: int) -> str:
    return " ".join(lows[max(0, i - 1): i + 2])


def _set(facts: Facts, field_name: str, value: Any, evidence: str) -> None:
    setattr(facts, field_name, value)
    facts.evidence[field_name] = _clip(evidence)
    facts.source[field_name] = SOURCE_RULES


# --------------------------------------------------------------------------------------
# Years of experience
# --------------------------------------------------------------------------------------

def _year_figure(m: Any) -> tuple[int, int | None] | None:
    lo = _num(m["a"])
    if lo > _MAX_YEARS:
        return None
    if m["b"] is None:
        return lo, None            # "5 years", "5+ years", "at least 5 years": open-ended
    hi = _num(m["b"])
    if hi < lo or hi > _MAX_YEARS:
        return None
    return lo, hi


_LABEL_MAX = 80
_MAX_LIKELY_YEARS = 15          # above this, a figure without the word "experience" is usually the company's age


def _years_area(s: Sentence) -> str:
    """What a heading says about the figures below it: "candidate", "other" (benefits, the company) or ""."""
    if P.YEARS_HEADING_OTHER.search(s.text):
        return "other"
    return "candidate" if s.section is not None or P.YEARS_HEADING.search(s.text) else ""


def _years_context(m: re.Match[str], text: str, section: str | None, area: str) -> str:
    """How sure it is that a figure is about the candidate's experience.
    "yes": it is. "likely": counts when the posting has no "yes" figure. "ask": the AI is asked when there is
    neither. "no": it is something else (age, company history, benefits)."""
    before = text[max(0, m.start() - 60): m.start()]
    after = text[m.end(): m.end() + 140]
    if P.YEARS_LEAD_EXCL.search(before) or P.YEARS_AGE_AFTER.match(after) or P.YEARS_AGE_SENTENCE.search(text):
        return "no"
    candidate = P.YEARS_CANDIDATE_VOICE.search(text) is not None
    company = not candidate and P.YEARS_COMPANY_VOICE.search(text) is not None
    # "5+", "3-5", "5 or more" are how requirements are written; "10 years" alone may be anything.
    typical = (_num(m["a"]) <= _MAX_LIKELY_YEARS
               and any(m[g] for g in ("b", "plus1", "plus2", "more1", "more2")))
    attached = bool(m["unit"].lower() == "yoe" or P.EXP_AFTER.match(after) or P.EXP_BEFORE.search(before))
    if company and P.YEARS_BOAST_LEAD.search(before):
        return "ask" if attached and typical else "no"      # "join us as an engineer with 5+ years of experience"
    if attached:
        return "yes"
    if P.YEARS_SOFT_EXCL.search(text):
        return "ask" if section == "required" or area == "candidate" else "no"
    if section == "required" or candidate:
        return "yes"
    if area == "candidate":
        return "likely"
    if area == "other" or not typical:
        return "no"
    return "likely" if P.YEARS_WORK_AFTER.match(after) and not company else "ask"


def _stated_years(s: Sentence, area: str) -> Iterator[tuple[re.Match[str], tuple[int, int | None], str]]:
    """Every years figure of a line, with its context."""
    found = False
    for m in P.YEARS_RE.finditer(s.text):
        found = True
        fig = _year_figure(m)
        if fig is not None:
            yield m, fig, _years_context(m, s.text, s.section, area)
    if found:
        return
    for m in P.YEARS_LABEL_RE.finditer(s.text):
        fig = _year_figure(m)
        if fig is not None:
            yield m, fig, "yes"


def _degree_alternatives(text: str) -> bool:
    levels = sum(1 for rx in P.DEGREE_LEVELS.values() if rx.search(text))
    return levels >= 2 and bool(P.OR_WORD.search(text)) and len(P.NUMBER_TOKEN.findall(text)) >= 2


_REQ_WORD = re.compile(r"\b(?:required|requires?|must|minimum|at\s+least|mandatory)\b", re.I)


def _figure_preference(m: re.Match[str], text: str) -> str:
    """Decide whether one years figure is preferred, using only its own clause (split at ';') instead of the
    whole sentence: "5+ years required; 8+ years preferred" keeps the 5. Without a word like "required", the
    "preferred" must stand in the figure's own part between commas: "5+ years in data analysis, fintech preferred"
    asks for the 5 years ("leaning")."""
    start = text.rfind(";", 0, m.start()) + 1
    end = text.find(";", m.end())
    end = len(text) if end < 0 else end
    clause = text[start:end]
    before = text[max(start, m.start() - 30):m.start()]
    soft = P.PREF_RE.search(clause) is not None or P.IDEALLY_RE.search(before) is not None
    if not soft:
        return "required"
    if _REQ_WORD.search(clause):
        return "mixed"
    left = max(start, text.rfind(",", start, m.start()) + 1)
    right = text.find(",", m.end(), end)
    own = text[left:end if right < 0 else right]
    if P.PREF_RE.search(own) or P.IDEALLY_RE.search(before):
        return "preferred"
    return "leaning"


def _apply_years(facts: Facts, sents: list[Sentence], unsure: set[str]) -> None:
    sure: list[tuple[tuple[int, int | None], str]] = []         # (figure, its sentence)
    likely: list[tuple[tuple[int, int | None], str]] = []
    preferred: list[tuple[tuple[int, int | None], str]] = []
    mixed = leaning = ask = False
    area = ""
    previous: Sentence | None = None
    for s in sents:
        if (previous is not None and len(previous.text) <= _LABEL_MAX and P.YEARS_BARE.match(s.text)
                and P.YEARS_LABEL_END.search(previous.text)):
            # "Minimum Years of Work Experience:" with only "5" on the next line: read the two as one line.
            s = Sentence(f"{previous.text.rstrip(' :=')}: {s.text}", previous.section, False)
        elif s.heading:
            area = _years_area(s)
        previous = s
        has_pref = P.PREF_RE.search(s.text) is not None or P.IDEALLY_RE.search(s.text) is not None
        for m, fig, context in _stated_years(s, area):
            if context == "no":
                continue
            if s.section == "preferred":
                verdict = "preferred"
            else:
                verdict = _figure_preference(m, s.text) if has_pref else "required"
            if verdict == "preferred":
                if context != "ask":
                    preferred.append((fig, s.text))
            elif context == "ask":
                ask = True
            elif context == "yes" and verdict != "leaning":
                sure.append((fig, s.text))
                mixed = mixed or verdict == "mixed"
            else:
                likely.append((fig, s.text))
                leaning = leaning or verdict != "required"
    stated = sure or likely
    if not stated:
        # Figures that may be the requirement are never dropped silently: the AI is asked.
        if ask:
            unsure.update(YEARS_FIELDS)
        if preferred:
            (lo, hi), sentence = preferred[0]
            _set(facts, "min_years", lo, sentence)
            if hi is not None:
                _set(facts, "max_years", hi, sentence)
            facts.years_preferred = True
        return
    if mixed if sure else leaning:
        unsure.update(YEARS_FIELDS)
    evidence = [sentence for _, sentence in stated]
    degree_dependent = any(_degree_alternatives(sentence) for sentence in evidence)
    distinct = {fig for fig, _ in stated}
    lo = min(f[0] for f in distinct)
    hi = None if any(f[1] is None for f in distinct) else max(f[1] for f in distinct if f[1] is not None)
    joined = " | ".join(dict.fromkeys(evidence))
    _set(facts, "min_years", lo, joined)
    if hi is not None:
        _set(facts, "max_years", hi, joined)
    if len(distinct) > 1 or degree_dependent:
        unsure.update(YEARS_FIELDS)


# --------------------------------------------------------------------------------------
# Sponsorship
# --------------------------------------------------------------------------------------

def _apply_sponsorship(facts: Facts, sents: list[Sentence], unsure: set[str]) -> None:
    lows = [s.text.lower() for s in sents]
    stances: dict[str, str] = {}
    ambiguous = False
    for i, s in enumerate(sents):
        low = lows[i]
        if not P.SPONSOR_TRIGGER.search(low) or P.SCREENING_RE.search(low):
            continue
        if "sponsor" in low and not P.VISA_WORDS.search(low) and not P.WORKAUTH_CTX.search(_around(lows, i)):
            continue    # event / executive sponsorship, not work authorisation
        spans = [m.span() for m in P.NOT_OFFERED_RE.finditer(low)]
        offered = [m for m in P.OFFERED_RE.finditer(low)
                   if not any(a < m.end() and m.start() < b for a, b in spans)]
        if P.HEDGE_RE.search(low) or (spans and offered):
            ambiguous = True
        elif spans:
            stances.setdefault("not_offered", s.text)
        elif offered:
            stances.setdefault("offered", s.text)
        else:
            ambiguous = True
    if len(stances) == 1:
        (value, evidence), = stances.items()
        _set(facts, "sponsorship", value, evidence)
    elif len(stances) > 1 or ambiguous:
        unsure.add("sponsorship")


# --------------------------------------------------------------------------------------
# Citizenship and US person
# --------------------------------------------------------------------------------------

_NEGATION_BEFORE = re.compile(r"(?:\b(?:no|not|non|without|neither|nor|never)\b|n't\b)[^.;,]{0,25}$", re.I)


def _negated_before(low: str, pos: int) -> bool:
    """True when a negation word sits in the ~30 characters before a match ("do not need to be a U.S. citizen")."""
    return _NEGATION_BEFORE.search(low[max(0, pos - 30):pos]) is not None


def _apply_citizenship(facts: Facts, sents: list[Sentence], unsure: set[str]) -> None:
    citizen_ev: str | None = None
    person_ev: str | None = None
    ambiguous_c = False
    ambiguous_p = False
    for s in sents:
        text, low = s.text, s.text.lower()
        person_alt = P.US_PERSON_ALT_RE.search(low) is not None
        person_term = P.US_PERSON_TERM_RE.search(low) is not None or P.EAR_RE.search(text) is not None
        us_citizen = P.US_CITIZEN_RE.search(low)
        bare = P.BARE_CITIZEN_RE.search(low)
        if not (person_alt or person_term or bare):
            continue
        if P.EEO_RE.search(low) or P.SCREENING_RE.search(low):
            continue
        hedge = P.HEDGE_RE.search(low) is not None
        skip = (s.section == "preferred" or P.PREF_RE.search(low) is not None
                or P.NEG_REQ_RE.search(low) is not None
                or (us_citizen is not None and _negated_before(low, us_citizen.start())))
        cue = P.LEGAL_CUE_RE.search(low) is not None
        if person_alt or person_term:
            if hedge:
                ambiguous_p = True
            elif skip:
                pass
            elif cue:
                person_ev = person_ev or text
            else:
                ambiguous_p = True
        if person_alt:
            continue                    # "citizen or permanent resident" is US-person, not citizen-only
        if us_citizen is not None:
            if hedge:
                ambiguous_c = True
            elif skip:
                continue
            elif not cue:
                ambiguous_c = True
            elif P.CITIZEN_OR_TAIL.match(low[us_citizen.end(): us_citizen.end() + 60]):
                ambiguous_c = True
            else:
                citizen_ev = citizen_ev or text
        elif bare is not None and not person_term and cue and not hedge and not skip:
            ambiguous_c = True          # "citizenship required" without saying which country
    if citizen_ev is not None:
        _set(facts, "citizen_only", True, citizen_ev)
    elif ambiguous_c:
        unsure.add("citizen_only")
    if person_ev is not None:
        _set(facts, "us_person_only", True, person_ev)
    elif ambiguous_p:
        unsure.add("us_person_only")


# --------------------------------------------------------------------------------------
# Clearance
# --------------------------------------------------------------------------------------

def _apply_clearance(facts: Facts, sents: list[Sentence], unsure: set[str]) -> None:
    levels: dict[str, str] = {}
    ambiguous = False
    for s in sents:
        low = s.text.lower()
        if not P.CLEARANCE_TRIGGER.search(low) or P.CLEARANCE_NON_SECURITY.search(low):
            continue
        if P.CLEARANCE_NEG.search(low):
            if P.CLEARANCE_NEG_BUT.search(low):
                levels.setdefault("required", s.text)      # "without an active clearance will not be considered"
            continue
        if P.HEDGE_RE.search(low):
            ambiguous = True
            continue
        stripped = P.NOT_REQUIRED.sub(" ", low)
        must = P.CLEARANCE_MUST.search(stripped) is not None
        if stripped != low and not must:
            continue                                        # "a clearance is not a requirement / isn't mandatory"
        preferred = (s.section == "preferred" or P.PREF_RE.search(low) is not None
                     or P.IDEALLY_RE.search(low) is not None)
        if preferred and must:
            ambiguous = True
        elif preferred:
            levels.setdefault("preferred", s.text)
        elif P.CLEARANCE_REQ_CUE.search(low) or s.section == "required":
            levels.setdefault("required", s.text)
        else:
            ambiguous = True
    if "required" in levels:
        _set(facts, "clearance", "required", levels["required"])
    elif "preferred" in levels:
        _set(facts, "clearance", "preferred", levels["preferred"])
    elif ambiguous:
        unsure.add("clearance")


# --------------------------------------------------------------------------------------
# Job type and workplace
# --------------------------------------------------------------------------------------

def _hint_key(raw: Any) -> str:
    return "".join(ch for ch in str(raw).lower() if ch.isalpha())


def _stated_terms(
    sents: list[Sentence], stated: dict[str, Any], alone: dict[str, Any],
) -> dict[str, str]:
    """Map each arrangement found in a stating phrase (or a bare metadata line) to its first sentence."""
    found: dict[str, str] = {}
    for s in sents:
        hits = [k for k, rx in stated.items() if rx.search(s.text)]
        if len(s.text) <= 40:
            hits.extend(k for k, rx in alone.items() if rx.match(s.text) and k not in hits)
        if "contract_to_hire" in hits:
            hits = [k for k in hits if k not in ("contract", "temporary")]
        for k in hits:
            found.setdefault(k, s.text)
    return found


def _title_job_type(title: str) -> str | None:
    if P.TITLE_INTERN.search(title):
        return "internship"
    m = P.TITLE_TYPE_DELIMITED.search(title)
    if m is None:
        return None
    word = m["t"]
    for key in ("contract_to_hire", "internship", "part_time", "full_time", "contract", "temporary"):
        if P.TYPE_WHOLE[key].match(word):
            return key
    return None


def _apply_job_type(
    facts: Facts, sents: list[Sentence], title: str, hint: Any, unsure: set[str],
) -> None:
    key = P.EMPLOYMENT_HINT_KEYS.get(_hint_key(hint)) if hint else None
    if key:
        facts.job_type = key
        facts.evidence["job_type"] = f"ATS employment_type: {hint}"
        facts.source["job_type"] = SOURCE_ATS
        return
    from_title = _title_job_type(title)
    if from_title:
        _set(facts, "job_type", from_title, title)
        return
    found = _stated_terms(sents, P.TYPE_STATED, P.TYPE_ALONE)
    if len(found) == 1:
        (value, evidence), = found.items()
        _set(facts, "job_type", value, evidence)
    elif len(found) > 1:
        unsure.add("job_type")


def _apply_workplace(
    facts: Facts, sents: list[Sentence], title: str, hint: Any, unsure: set[str],
) -> None:
    key = P.WORKPLACE_HINT_KEYS.get(_hint_key(hint)) if hint else None
    if key:
        facts.workplace = key
        facts.evidence["workplace"] = f"ATS workplace: {hint}"
        facts.source["workplace"] = SOURCE_ATS
        return
    m = P.TITLE_WORKPLACE.search(title)
    if m:
        _set(facts, "workplace", P.WORKPLACE_HINT_KEYS[_hint_key(m["w"])], title)
        return
    found = _stated_terms(sents, P.WORKPLACE_STATED, P.WORKPLACE_ALONE)
    for s in sents:
        d = P.OFFICE_DAYS_FWD.search(s.text) or P.OFFICE_DAYS_REV.search(s.text)
        if d:
            found.setdefault("hybrid" if _num(d["n"]) < 5 else "onsite", s.text)
    if len(found) == 1:
        (value, evidence), = found.items()
        _set(facts, "workplace", value, evidence)
    elif len(found) > 1:
        unsure.add("workplace")


# --------------------------------------------------------------------------------------
# Public entry point
# --------------------------------------------------------------------------------------

def extract_facts(text: str, *, title: str = "", hints: dict | None = None) -> Facts:
    """Read a plain-text description. hints may carry structured ATS values (employment_type, workplace),
    which win over text and are recorded with source "ats"."""
    hints = hints or {}
    sents = segment(text or "")
    facts = Facts()
    unsure: set[str] = set()
    _apply_years(facts, sents, unsure)
    _apply_sponsorship(facts, sents, unsure)
    _apply_citizenship(facts, sents, unsure)
    _apply_clearance(facts, sents, unsure)
    _apply_job_type(facts, sents, title or "", hints.get("employment_type"), unsure)
    _apply_workplace(facts, sents, title or "", hints.get("workplace"), unsure)
    facts.unsure = [f for f in FACT_FIELDS if f in unsure]
    return facts


def read_years(text: str) -> Facts:
    """Only the years of a description; every other field keeps its default. For take_years."""
    facts = Facts()
    unsure: set[str] = set()
    _apply_years(facts, segment(text or ""), unsure)
    facts.unsure = [f for f in FACT_FIELDS if f in unsure]
    return facts


def take_years(facts: Facts, years: Facts) -> None:
    """Replace the years of `facts` with those of `years`; the other fields, AI answers included, stay."""
    for name in YEARS_FIELDS:
        setattr(facts, name, getattr(years, name))
        for kept, new in ((facts.evidence, years.evidence), (facts.source, years.source)):
            kept.pop(name, None)
            if name in new:
                kept[name] = new[name]
    facts.years_preferred = years.years_preferred
    facts.unsure = [f for f in FACT_FIELDS if f in (years.unsure if f in YEARS_FIELDS else facts.unsure)]
