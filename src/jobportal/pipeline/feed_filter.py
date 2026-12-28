"""The feed's filters, for work that runs without a browser (pipeline.autosend).

What is stored is what the feed itself stores for its filters (feed.js readFilters). A row passes here exactly when
the feed would show it with the same filters on. THE SAME RULES LIVE IN THE BROWSER: failBits, levelOf and
postedTime and postingFor in web/static/feed.js, and places.js. Change both sides together.

Pure functions: no I/O, no clock (the caller passes `now`).
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from jobportal.store import FeedRow
from jobportal.store.db import parse_ts

ROLES = ("product_manager", "business_analyst", "ai_engineer", "software_engineer", "cybersecurity")
LEVELS = ("intern", "junior", "mid", "senior", "staff", "lead")
POSTED_DAYS = ("1", "3", "7")
_MAX_ITEMS = 60
_MAX_TEXT = 200


# --------------------------------------------------------------------------- places (places.js)

NO_STATE = "s:--"
STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "Washington, D.C.", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
_NAME_TO_CODE = {name.lower(): code for code, name in STATES.items()}
_NAME_TO_CODE.update({"district of columbia": "DC", "washington dc": "DC", "washington d c": "DC", "dc": "DC", "d c": "DC"})
# Cities that are often written without their state (places.js CITY_STATE).
_CITY_STATE = {
    "san francisco": "CA", "south san francisco": "CA", "los angeles": "CA", "san diego": "CA", "san jose": "CA",
    "palo alto": "CA", "mountain view": "CA", "sunnyvale": "CA", "menlo park": "CA", "redwood city": "CA",
    "santa clara": "CA", "san mateo": "CA", "santa monica": "CA", "culver city": "CA", "el segundo": "CA",
    "irvine": "CA", "oakland": "CA", "berkeley": "CA", "fremont": "CA", "cupertino": "CA", "sacramento": "CA",
    "long beach": "CA", "costa mesa": "CA", "pleasanton": "CA", "foster city": "CA", "burlingame": "CA",
    "hawthorne": "CA", "pasadena": "CA", "new york": "NY", "new york city": "NY", "brooklyn": "NY",
    "manhattan": "NY", "buffalo": "NY", "seattle": "WA", "bellevue": "WA", "redmond": "WA", "kirkland": "WA",
    "tacoma": "WA", "spokane": "WA", "austin": "TX", "dallas": "TX", "houston": "TX", "san antonio": "TX",
    "plano": "TX", "irving": "TX", "frisco": "TX", "fort worth": "TX", "el paso": "TX", "boston": "MA",
    "somerville": "MA", "waltham": "MA", "chicago": "IL", "denver": "CO", "boulder": "CO", "colorado springs": "CO",
    "atlanta": "GA", "alpharetta": "GA", "miami": "FL", "tampa": "FL", "orlando": "FL", "jacksonville": "FL",
    "fort lauderdale": "FL", "philadelphia": "PA", "pittsburgh": "PA", "phoenix": "AZ", "scottsdale": "AZ",
    "tempe": "AZ", "chandler": "AZ", "tucson": "AZ", "salt lake city": "UT", "lehi": "UT", "raleigh": "NC",
    "durham": "NC", "charlotte": "NC", "nashville": "TN", "memphis": "TN", "minneapolis": "MN", "saint paul": "MN",
    "st paul": "MN", "detroit": "MI", "ann arbor": "MI", "cincinnati": "OH", "cleveland": "OH", "indianapolis": "IN",
    "kansas city": "MO", "st louis": "MO", "saint louis": "MO", "las vegas": "NV", "reno": "NV", "mclean": "VA",
    "reston": "VA", "herndon": "VA", "chantilly": "VA", "tysons": "VA", "tysons corner": "VA", "baltimore": "MD",
    "bethesda": "MD", "fort meade": "MD", "annapolis junction": "MD", "jersey city": "NJ", "newark": "NJ",
    "hoboken": "NJ", "princeton": "NJ", "stamford": "CT", "hartford": "CT", "providence": "RI", "honolulu": "HI",
    "omaha": "NE", "madison": "WI", "milwaukee": "WI", "new orleans": "LA", "oklahoma city": "OK", "tulsa": "OK",
    "albuquerque": "NM", "boise": "ID", "huntsville": "AL", "louisville": "KY", "anchorage": "AK",
    "wilmington": "DE", "sioux falls": "SD", "fargo": "ND", "des moines": "IA", "little rock": "AR",
    "bentonville": "AR",
}
_CITY_ALIAS = {
    "nyc": "new york", "new york city": "new york", "ny metro": "new york", "sf": "san francisco",
    "san francisco bay": "san francisco", "sf bay": "san francisco", "bay": "san francisco",
    "silicon valley": "san jose", "philly": "philadelphia", "st louis": "saint louis", "st paul": "saint paul",
    "salt lake": "salt lake city", "slc": "salt lake city", "vegas": "las vegas",
}
_US_WORDS = frozenset({"united states", "united states of america", "usa", "us", "u s", "u s a", "america", "nationwide"})
_NOISE = re.compile(
    r"\b(remote|hybrid|onsite|on site|in office|office|hq|headquarters|metro|metropolitan|area|greater|region|based|"
    r"anywhere|flexible|virtual|wfh|work from home|eligible|only|first|friendly|preferred|or)\b")
_FOREIGN = frozenset({
    "canada", "india", "united kingdom", "uk", "england", "scotland", "germany", "france", "ireland", "israel",
    "mexico", "brazil", "australia", "singapore", "japan", "china", "spain", "netherlands", "poland", "colombia",
    "argentina", "philippines", "switzerland", "sweden", "italy", "portugal", "korea", "south korea", "taiwan",
    "vietnam", "indonesia", "uae", "united arab emirates", "romania", "ukraine", "turkey", "egypt", "nigeria",
    "south africa", "kenya", "new zealand", "belgium", "denmark", "norway", "finland", "austria", "czech republic",
    "czechia", "hungary", "greece", "chile", "peru", "costa rica", "malaysia", "thailand", "pakistan", "bangladesh",
    "saudi arabia", "qatar", "luxembourg", "serbia", "bulgaria", "croatia", "estonia", "latvia", "lithuania",
    "hong kong", "emea", "apac", "latam", "europe", "asia", "ontario", "quebec", "british columbia", "alberta", "on",
    "bc", "qc", "ab", "toronto", "vancouver", "montreal", "ottawa", "calgary", "waterloo", "bangalore", "bengaluru",
    "hyderabad", "pune", "mumbai", "chennai", "gurgaon", "gurugram", "noida", "delhi", "new delhi", "berlin",
    "munich", "hamburg", "frankfurt", "tel aviv", "london", "dublin", "paris", "amsterdam", "sydney", "melbourne",
    "tokyo", "bogota", "medellin", "sao paulo", "mexico city", "guadalajara", "buenos aires", "warsaw", "krakow",
    "lisbon", "madrid", "barcelona", "zurich", "stockholm",
})
_ALTERNATIVES = re.compile(r"\s*(?:;|\||•|/|\s+or\s+|\s+and\s+|\s&\s)\s*", re.I)
_PIECES = re.compile(r",|\s[-–—]\s|:")
_BRACKETS = re.compile(r"\([^)]*\)")
_US_STATE_CITY = re.compile(r"\b(USA?)-([A-Z]{2})-")          # "USA-CA-San Francisco"
_CITY_THEN_CODE = re.compile(r"^(.*\S)\s+([A-Z]{2})$")        # "Austin TX" written without a comma
_CODE = re.compile(r"^[A-Z]{2}$")


def _fold(text: str) -> str:
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not "\u0300" <= ch <= "\u036f")
    return re.sub(r"[^a-z0-9]+", " ", plain.lower()).strip()


def _read_place(part: str) -> tuple[str, str] | None:
    """One alternative ("Austin, Texas, United States") -> (state code or "", city or ""); None when it is abroad."""
    text = _US_STATE_CITY.sub(r"\1, \2, ", _BRACKETS.sub(" ", part))
    pieces: list[str] = []
    for piece in (p.strip() for p in _PIECES.split(text)):
        if not piece:
            continue
        m = _CITY_THEN_CODE.match(piece)
        if m and m[2] in STATES:
            pieces += [m[1], m[2]]
        else:
            pieces.append(piece)
    tokens: list[tuple[str, str]] = []            # (folded text, state code when it was written as one)
    for original in pieces:
        folded = _fold(original)
        if not folded:
            continue
        if _CODE.match(original) and original in STATES:
            tokens.append((folded, original))
            continue
        if folded in _FOREIGN:
            return None
        if folded in _US_WORDS:
            continue
        cleaned = " ".join(_NOISE.sub(" ", folded).split())
        if not cleaned:
            continue
        if cleaned in _FOREIGN:
            return None
        if cleaned in _US_WORDS:
            continue
        tokens.append((cleaned, ""))
    if not tokens:
        return "", ""

    # 1. an explicit state, read from the end ("City, ST")
    for i in range(len(tokens) - 1, -1, -1):
        name, code = tokens[i]
        state = code
        if not state and name in _NAME_TO_CODE and not (len(tokens) == 1 and name in _CITY_STATE):
            state = _NAME_TO_CODE[name]
        if not state:
            continue
        near = tokens[i - 1] if i > 0 else (tokens[1] if len(tokens) > 1 else None)
        city = ""
        if near is not None:
            if not near[1] and near[0] not in _NAME_TO_CODE and re.search(r"[a-z]", near[0]) and len(near[0]) <= 40:
                city = near[0]
            if near[0] == "new york" and state == "NY":
                city = "new york"
            if near[0] == "washington" and state == "DC":
                city = "washington"
        return state, _CITY_ALIAS.get(city, city)
    # 2. a well-known city written without its state
    for name, _ in tokens:
        known = _CITY_ALIAS.get(name, name)
        if known in _CITY_STATE:
            return _CITY_STATE[known], known
    return "", ""


def places_of(locations: Iterable[str]) -> set[str]:
    """Place keys of a job's locations: "s:CA" for a state, "c:CA:san francisco" for a city, "s:--" when a US location
    names no state (US-wide, remote, or not given)."""
    keys: set[str] = set()
    for location in locations:
        for part in _ALTERNATIVES.split(re.sub(r"[–—]", "-", str(location or ""))):
            if not part.strip():
                continue
            place = _read_place(part)
            if place is None:
                continue
            state, city = place
            if not state:
                keys.add(NO_STATE)
                continue
            keys.add(f"s:{state}")
            if city:
                keys.add(f"c:{state}:{city}")
    return keys or {NO_STATE}


# --------------------------------------------------------------------------- level (feed.js levelOf)

_TECH_STAFF = re.compile(r"\b(member of )?technical staff\b")
_NUMERAL = re.compile(r"(?:^|\s)(I{1,3}|IV|V|[1-5])\s*(?:\Z|[,(/|:–—-])")
_NUMERAL_LEVEL = {"I": "junior", "1": "junior", "III": "senior", "3": "senior", "IV": "staff", "V": "staff",
                  "4": "staff", "5": "staff"}
_INTERN = re.compile(
    r" (intern|interns|internship|co op|coop|apprentice|apprenticeship|trainee|working student|new grad|new graduate|"
    r"graduate|early career|early in career|entry level|university grad) ")
_LEAD = re.compile(r" (director|vp|svp|evp|avp|vice president|head|chief|lead|leader) | group product manager ")
_MANAGER = re.compile(
    r" (?<!product )(?<!program )(?<!project )(?<!account )(?<!community )(?<!case )(?<!category )(?<!brand )managers? ")
_STAFF = re.compile(r" (staff|principal|distinguished) ")
_SENIOR = re.compile(r" (senior|sr|snr) ")
_JUNIOR = re.compile(r" (junior|jr|associate|assoc) ")


def level_of(title: str) -> str:
    """Level from the words of the title. The order matters: "Senior Staff Engineer" is staff."""
    words = " " + _TECH_STAFF.sub(" ", re.sub(r"[^a-z0-9]+", " ", title.lower())) + " "
    if _INTERN.search(words):
        return "intern"
    if _LEAD.search(words) or _MANAGER.search(words):
        return "lead"
    if _STAFF.search(words):
        return "staff"
    if _SENIOR.search(words):
        return "senior"
    if _JUNIOR.search(words):
        return "junior"
    numeral = _NUMERAL.search(title)
    return _NUMERAL_LEVEL.get(numeral[1], "mid") if numeral else "mid"


# --------------------------------------------------------------------------- the filter

def _texts(value: Any) -> list[str]:
    items = value if isinstance(value, (list, tuple)) else ([] if value in (None, "") else [value])
    return list(dict.fromkeys(str(x)[:_MAX_TEXT] for x in items if isinstance(x, (str, int))))[:_MAX_ITEMS]


def _text(value: Any) -> str:
    return "" if value is None or isinstance(value, bool) else str(value)[:_MAX_TEXT].strip()


def _years(value: Any) -> str:
    text = _text(value)
    return text if text.isdigit() and len(text) <= 2 else ""


def clean_filter(raw: Mapping[str, Any]) -> dict[str, Any]:
    """The filter as it is stored: only known keys, each of the expected kind. Same keys as the feed's own."""
    posted = _text(raw.get("posted"))
    return {
        "role": [r for r in _texts(raw.get("role")) if r in ROLES],
        "group": _texts(raw.get("group")),
        "company": _text(raw.get("company")),
        "workplace": _text(raw.get("workplace")),
        "jobtype": _text(raw.get("jobtype")),
        "expmin": _years(raw.get("expmin")), "expmax": _years(raw.get("expmax")),
        "expunstated": raw.get("expunstated", True) is not False,
        "nosponsor": raw.get("nosponsor") is True,
        "us": raw.get("us") is True,
        "search": _text(raw.get("search")),
        "place": _texts(raw.get("place")),
        "posted": posted if posted in POSTED_DAYS else "",
        "level": [x for x in _texts(raw.get("level")) if x in LEVELS],
        "ats": _texts(raw.get("ats")),
        "zy": _text(raw.get("zy")),
    }


def narrows(f: Mapping[str, Any]) -> bool:
    """False for a filter that would let (nearly) every job through."""
    return bool((f["role"] and len(f["role"]) < len(ROLES)) or f["group"] or f["company"] or f["workplace"] or f["jobtype"]
                or f["expmin"] or f["expmax"] or f["search"] or f["place"] or f["ats"]
                or (f["level"] and len(f["level"]) < len(LEVELS)))


def _posted_time(row: FeedRow) -> datetime | None:
    """When a job counts as posted: its own date, else when the app first saw it. A date without a time of day
    counts as the end of that day."""
    if row.posted_at:
        own = parse_ts(row.posted_at)
        if own is not None:
            return own + timedelta(days=1, seconds=-1) if row.posted_at.endswith("T00:00:00Z") else own
    return parse_ts(row.first_seen_at)


@dataclass(frozen=True)
class RowFilter:
    """A stored filter made ready for many rows."""
    f: Mapping[str, Any]
    now: datetime

    def passes(self, row: FeedRow, sent_to: Collection[str]) -> bool:
        """Would the feed show this row? `sent_to`: the candidate ids the job is waiting for or was sent to."""
        f = self.f
        if row.us_person_hidden and not f["us"]:
            return False
        if f["role"] and len(f["role"]) < len(ROLES) and row.role not in f["role"]:
            return False
        if f["group"] and not set(row.company_groups) & set(f["group"]):
            return False
        if f["company"] and str(row.company_id) != f["company"]:
            return False
        for wanted, value in ((f["workplace"], row.workplace), (f["jobtype"], row.employment_type)):
            if wanted and (bool(value) if wanted == "not_stated" else value != wanted):
                return False
        if f["expmin"] or f["expmax"]:
            if row.min_years is None:
                if not f["expunstated"]:
                    return False
            elif ((f["expmin"] and row.min_years < int(f["expmin"]))
                    or (f["expmax"] and row.min_years > int(f["expmax"]))):
                return False
        if f["nosponsor"] and row.sponsorship == "not_offered":
            return False
        if f["search"]:
            text = f"{row.title} {row.company_name} {' '.join(row.locations)}".lower()
            if not all(word in text for word in f["search"].lower().split()):
                return False
        if f["level"] and len(f["level"]) < len(LEVELS) and level_of(row.title) not in f["level"]:
            return False
        if f["ats"] and (row.ats_type or "") not in f["ats"]:
            return False
        if f["posted"]:
            posted = _posted_time(row)
            if posted is not None and posted < self.now - timedelta(days=int(f["posted"])):
                return False
        zy = f["zy"]
        if (zy == "unsent" and sent_to) or (zy == "sent" and not sent_to) or (zy.startswith("not:") and zy[4:] in sent_to):
            return False
        if f["place"]:
            spots = [*row.locations, *(place for m in row.members for place in m.locations)]
            if not places_of(spots) & set(f["place"]):
                return False
        return True

    def posting_for(self, row: FeedRow) -> int:
        """Which posting of a job in several places is sent (jobs.id): the one in a chosen place, else the row's own.
        The same choice as postingFor in feed.js."""
        wanted = set(self.f["place"])
        if wanted and len(row.members) > 1:
            for member in row.members:
                if member.locations and places_of(member.locations) & wanted:
                    return member.id
        return row.id
