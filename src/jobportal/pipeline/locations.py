"""Decide whether a job's locations are in the US (PLAN.md section 10, "Location").

A job is kept when at least one location is US or unclear; it is dropped only when every
location is positively outside the US.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from jobportal.pipeline import locations_data as d
from jobportal.pipeline.settings_model import FilterSettings

REMOTE_LABEL = "remote, country not stated"
_US, _NON_US = "us", "non_us"


@dataclass(frozen=True)
class LocationJudgement:
    status: str                  # "us" | "non_us" | "unclear"
    us_locations: list[str]      # the locations to show when status is "us"
    label: str | None
    reason: str


@dataclass(frozen=True)
class _Part:
    text: str
    kind: str | None             # "us" | "non_us" | None (unclear)
    remote: bool


def _alternation(words: frozenset[str]) -> str:
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


_US_KEYS = d.US_STATES | d.US_COUNTRY | d.US_CITIES | {a for a in d.US_CITY_ALIASES if len(a) > 2}
_NON_US_KEYS = (d.COUNTRIES | d.NON_US_CITIES | d.REGIONS_NON_US | d.FOREIGN_REGIONS
                | {a for a in d.NON_US_CITY_ALIASES if len(a) > 2})
_KIND_OF = {**dict.fromkeys(_NON_US_KEYS, _NON_US), **dict.fromkeys(_US_KEYS, _US)}
_SCAN = re.compile(rf"(?<![a-z0-9])({_alternation(frozenset(_KIND_OF) - d.AMBIGUOUS_CITIES)})(?![a-z0-9])")
_WORD_STRIP = re.compile(
    rf"(?<![A-Za-z0-9])(?:{_alternation(frozenset(d.REMOTE_WORDS) | frozenset(d.NEUTRAL_WORDS))})(?![A-Za-z0-9])",
    re.IGNORECASE)
_REMOTE_RE = re.compile(rf"(?<![a-z0-9])(?:{_alternation(frozenset(d.REMOTE_WORDS))})(?![a-z0-9])")
_PROTECTED_AND = re.compile(r"(?i)\b(bosnia|trinidad) and ")
_ALTERNATIVES = re.compile(r"\s*(?:;|\||•|/|&|(?<=[^,\s])\s+or\s+(?=\S)|\s+and\s+)\s*", re.IGNORECASE)


def _prepare(text: str) -> str:
    s = re.sub(r"[–—]", "-", text)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().replace(".", "")
    s = re.sub(r"[()\[\]:]", ",", s)
    s = re.sub(r"\s+-+\s+", ", ", s)
    s = re.sub(r"(?i)\b(remote|hybrid)\s*-\s*(?=\S)", r"\1, ", s)
    s = re.sub(r"(?i)\s*-\s*(remote|hybrid|hq|metro)\b", r", \1", s)
    s = re.sub(r"\b(US|USA|UK|[A-Z]{2}|Canada|United States)\s*-\s*(?=\S)", r"\1, ", s)
    return _PROTECTED_AND.sub(r"\1_and_", s.replace("-", " "))


def _classify(token: str, prev_kind: str | None, prev: str | None, has_next: bool) -> str | None:
    """Kind of one comma-separated token. `prev` is the lower-cased token before it, if any."""
    low = token.lower().replace("_and_", " and ")
    if len(token) == 2 and token.isupper():
        return _classify_code(token, prev_kind, prev, has_next)
    if low in d.ALPHA3:
        return _NON_US
    if low in d.AMBIGUOUS_CITIES:
        return None
    if low in d.US_CITY_ALIASES:
        return _US
    if low in d.NON_US_CITY_ALIASES or token in d.FOREIGN_REGION_ABBR:
        return _NON_US
    return _scan(low)


def _scan(low: str) -> str | None:
    kinds = {_KIND_OF[m] for m in _SCAN.findall(low)}
    return _US if _US in kinds else _NON_US if kinds else None


def _classify_code(code: str, prev_kind: str | None, prev: str | None, has_next: bool) -> str | None:
    """Two upper-case letters: a US state, a province, or a country code, told apart by what surrounds them."""
    if code == "US":
        return _US
    if code in d.FOREIGN_REGION_ABBR:
        return _NON_US
    is_state = code in d.US_STATE_ABBR
    is_country = code in d.NON_US_CODES
    if is_state and is_country:
        if prev is None:  # a state never comes first, so "CA, Toronto" and "CA-Remote" lead with a country code
            return _US if code.lower() in d.US_CITY_ALIASES else _NON_US if has_next else None
        return _NON_US if prev_kind == _NON_US and (prev, code) not in d.US_NAMESAKES else _US
    if is_state:
        return _NON_US if code == "WA" and prev in d.AU_WA_CITIES else _US
    return _NON_US if is_country else None


def _judge_part(part: str) -> _Part:
    kinds: list[str | None] = []
    remote = False
    prev: str | None = None
    prev_kind: str | None = None
    tokens = [t.strip() for t in part.split(",") if t.strip()]
    for i, token in enumerate(tokens):
        remote = remote or bool(_REMOTE_RE.search(token.lower()))
        residue = " ".join(_WORD_STRIP.sub(" ", token).split())
        if not residue:
            continue
        kind = _classify(residue, prev_kind, prev, has_next=i + 1 < len(tokens))
        kinds.append(kind)
        prev, prev_kind = residue.lower(), kind
    kind = _US if _US in kinds else _NON_US if _NON_US in kinds else None
    return _Part(re.sub(r"\s*,\s*", ", ", part).strip(" ,"), kind, remote)


def _parts(location: str) -> list[_Part]:
    pieces = [p for p in _ALTERNATIVES.split(_prepare(location)) if p.strip(" ,")]
    parts = [_judge_part(p) for p in pieces]
    if len(parts) == 1:  # keep the text as the ATS wrote it for display
        return [_Part(location.strip(), parts[0].kind, parts[0].remote)]
    return parts


def _from_text(location: str) -> list[_Part]:
    parts = _parts(location)
    return parts or [_Part(location.strip(), None, False)]


def _from_code(code: str, location: str) -> _Part:
    return _Part(location.strip(), _US if code.upper() == "US" else _NON_US, False)


def _gather(locations: list[str], countries: list[str]) -> list[_Part]:
    """Structured country codes (ISO alpha-2) win over parsed text."""
    if locations and len(countries) == len(locations):
        paired = [(c.strip(), loc) for c, loc in zip(countries, locations) if loc.strip()]
        return [p for c, loc in paired for p in ([_from_code(c, loc)] if c else _from_text(loc))]
    parts = [p for loc in locations if loc.strip() for p in _from_text(loc)]
    codes = [c.strip().upper() for c in countries if c.strip()]
    if not codes or any(p.kind == _US for p in parts):
        return parts
    return _apply_codes(parts, codes)


def _apply_codes(parts: list[_Part], codes: list[str]) -> list[_Part]:
    """Codes that do not line up with the locations still decide the country of the locations."""
    kind = _US if "US" in codes else _NON_US
    targets = [p for p in parts if kind == _NON_US or p.kind != _NON_US] or [_Part(c, None, False) for c in codes]
    return [_Part(p.text, kind, p.remote) for p in targets]


def judge_location(locations: list[str], countries: list[str], workplace: str | None,
                   settings: FilterSettings | None = None) -> LocationJudgement:
    """`settings` is accepted for a uniform pipeline signature; no location rule is configurable yet."""
    parts = _gather(locations, countries)
    us = list(dict.fromkeys(p.text for p in parts if p.kind == _US))
    if us:
        return LocationJudgement("us", us, None, "US location: " + "; ".join(us))
    unclear = [p for p in parts if p.kind is None]
    if not parts or unclear:
        remote = workplace == "remote" or any(p.remote for p in unclear)
        reason = "no location given" if not parts else "country not stated"
        return LocationJudgement("unclear", [], REMOTE_LABEL if remote else None, reason)
    return LocationJudgement("non_us", [], None,
                             "all locations outside the US: " + "; ".join(dict.fromkeys(p.text for p in parts)))
