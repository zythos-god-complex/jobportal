"""Helpers shared by the whole-list JSON adapters (Greenhouse, Lever, Ashby)."""
from __future__ import annotations

import html
import re
from datetime import UTC, datetime
from typing import Any

from bs4 import BeautifulSoup

from ..errors import ParseError
from ..fetch.types import HttpResponse

_BLOCK_TAGS = ("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "tr", "section", "blockquote")
_BLOCK_EDGE = re.compile(r"\s*(</?(?:p|div|h[1-6]|ul|ol|li|tr|section|table|blockquote)\b[^>]*>)\s*", re.IGNORECASE)


def html_to_text(raw: str) -> str:
    """HTML (possibly entity-escaped as a whole, as Greenhouse does) -> plain text with paragraph breaks."""
    if "<" not in raw and "&lt;" in raw:
        raw = html.unescape(raw)
    soup = BeautifulSoup(_BLOCK_EDGE.sub(r"\1", raw), "lxml")
    for text in soup.find_all(string=True):
        if "\n" in text:  # source line wrapping is not a paragraph break
            text.replace_with(text.replace("\n", " "))
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for li in soup.find_all("li"):
        li.insert(0, "- ")
    for tag in soup.find_all(_BLOCK_TAGS):
        if not (tag.name in ("p", "div") and tag.find_parent("li")):  # a bullet is one line, however its markup nests
            tag.append("\n")
    return clean_text(soup.get_text())


def clean_text(text: str) -> str:
    """Normalise whitespace (incl. non-breaking spaces) while keeping paragraph breaks."""
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.replace("\r", "").split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


_COUNTRIES = """AF Afghanistan|AL Albania|DZ Algeria|AD Andorra|AO Angola|AR Argentina|AM Armenia|AU Australia|AT Austria|AZ Azerbaijan
BS Bahamas|BH Bahrain|BD Bangladesh|BB Barbados|BY Belarus|BE Belgium|BZ Belize|BJ Benin|BT Bhutan|BO Bolivia|BA Bosnia and Herzegovina
BW Botswana|BR Brazil|BN Brunei|BG Bulgaria|BF Burkina Faso|BI Burundi|KH Cambodia|CM Cameroon|CA Canada|CV Cape Verde|CF Central African Republic
TD Chad|CL Chile|CN China|CO Colombia|KM Comoros|CG Congo|CD Democratic Republic of the Congo|CR Costa Rica|CI Cote d'Ivoire|HR Croatia|CU Cuba
CY Cyprus|CZ Czech Republic|DK Denmark|DJ Djibouti|DO Dominican Republic|EC Ecuador|EG Egypt|SV El Salvador|GQ Equatorial Guinea|ER Eritrea
EE Estonia|SZ Eswatini|ET Ethiopia|FJ Fiji|FI Finland|FR France|GA Gabon|GM Gambia|DE Germany|GH Ghana|GR Greece|GT Guatemala
GN Guinea|GY Guyana|HT Haiti|HN Honduras|HK Hong Kong|HU Hungary|IS Iceland|IN India|ID Indonesia|IR Iran|IQ Iraq|IE Ireland|IL Israel|IT Italy
JM Jamaica|JP Japan|JO Jordan|KZ Kazakhstan|KE Kenya|KW Kuwait|KG Kyrgyzstan|LA Laos|LV Latvia|LB Lebanon|LS Lesotho|LR Liberia|LY Libya
LI Liechtenstein|LT Lithuania|LU Luxembourg|MO Macau|MG Madagascar|MW Malawi|MY Malaysia|MV Maldives|ML Mali|MT Malta|MR Mauritania|MU Mauritius
MX Mexico|MD Moldova|MC Monaco|MN Mongolia|ME Montenegro|MA Morocco|MZ Mozambique|MM Myanmar|NA Namibia|NP Nepal|NL Netherlands|NZ New Zealand
NI Nicaragua|NE Niger|NG Nigeria|MK North Macedonia|NO Norway|OM Oman|PK Pakistan|PS Palestine|PA Panama|PG Papua New Guinea|PY Paraguay|PE Peru
PH Philippines|PL Poland|PT Portugal|PR Puerto Rico|QA Qatar|RO Romania|RU Russia|RW Rwanda|SA Saudi Arabia|SN Senegal|RS Serbia|SC Seychelles
SL Sierra Leone|SG Singapore|SK Slovakia|SI Slovenia|SO Somalia|ZA South Africa|KR South Korea|SS South Sudan|ES Spain|LK Sri Lanka|SD Sudan
SR Suriname|SE Sweden|CH Switzerland|SY Syria|TW Taiwan|TJ Tajikistan|TZ Tanzania|TH Thailand|TL Timor-Leste|TG Togo|TT Trinidad and Tobago
TN Tunisia|TR Turkey|TM Turkmenistan|UG Uganda|UA Ukraine|AE United Arab Emirates|GB United Kingdom|US United States|UY Uruguay|UZ Uzbekistan
VE Venezuela|VN Vietnam|YE Yemen|ZM Zambia|ZW Zimbabwe"""

_ALIASES = {
    "usa": "US", "u.s.": "US", "u.s.a.": "US", "us": "US", "america": "US", "united states of america": "US",
    "uk": "GB", "u.k.": "GB", "great britain": "GB", "england": "GB", "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "korea": "KR", "republic of korea": "KR", "korea, republic of": "KR", "czechia": "CZ", "turkiye": "TR", "türkiye": "TR",
    "uae": "AE", "russian federation": "RU", "viet nam": "VN", "holland": "NL", "the netherlands": "NL", "ivory coast": "CI",
    "côte d'ivoire": "CI", "hong kong sar": "HK", "people's republic of china": "CN", "taiwan, china": "TW", "macedonia": "MK",
    "burma": "MM", "swaziland": "SZ", "cabo verde": "CV", "east timor": "TL",
}

COUNTRY_TO_ISO2: dict[str, str] = {name.lower(): code for code, name in (e.strip().split(" ", 1) for e in _COUNTRIES.replace("\n", "|").split("|"))}
COUNTRY_TO_ISO2.update(_ALIASES)
_ISO2_CODES = frozenset(COUNTRY_TO_ISO2.values())


def country_to_iso2(value: str | None) -> str | None:
    """Country NAME (or alias, or an ISO2 code) -> ISO-3166 alpha-2; None when unknown."""
    if not value:
        return None
    v = value.strip()
    if len(v) == 2 and v.upper() in _ISO2_CODES:
        return v.upper()
    return COUNTRY_TO_ISO2.get(v.lower())


def country_from_location(location: str) -> str | None:
    """Country named by the last comma-separated part of a location ("London, United Kingdom"), else None.
    A bare "Singapore" counts as well; US state codes such as "San Francisco, CA" deliberately do not."""
    last = location.rsplit(",", 1)[-1].strip()
    if len(last) == 2:
        return None
    return country_to_iso2(last)


def unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def split_locations(raw: str | None) -> list[str]:
    """Split a free-text location on ';' and '|'. Commas and 'or' stay: they belong to a single place name."""
    if not raw:
        return []
    return [p.strip() for p in re.split(r"[;|]", raw) if p.strip()]


_EMPLOYMENT = {
    "fulltime": "full_time", "permanent": "full_time", "regular": "full_time",
    "parttime": "part_time",
    "contract": "contract", "contractor": "contract", "fixedterm": "contract", "freelance": "contract",
    "contracttohire": "contract_to_hire",
    "intern": "internship", "internship": "internship",
    "temporary": "temporary", "temp": "temporary", "seasonal": "temporary",
}


def normalise_employment(value: str | None) -> str | None:
    """'Full-time' / 'FullTime' / 'Intern' ... -> one of models.EMPLOYMENT_TYPES; None when not stated."""
    if not value or not value.strip():
        return None
    return _EMPLOYMENT.get(re.sub(r"[^a-z]", "", value.lower()), "other")


_WORKPLACE = {"onsite": "onsite", "inoffice": "onsite", "hybrid": "hybrid", "remote": "remote"}


def normalise_workplace(value: str | None) -> str | None:
    """'OnSite' / 'onsite' / 'Hybrid' / 'Remote' -> models.WORKPLACES value; 'unspecified' and unknowns -> None."""
    if not value:
        return None
    return _WORKPLACE.get(re.sub(r"[^a-z]", "", value.lower()))


def parse_ats_id(ats_id: str) -> tuple[bool, str]:
    """'eu:token' -> (True, 'token'); 'token' -> (False, 'token')."""
    if ats_id.startswith("eu:"):
        return True, ats_id[3:]
    return False, ats_id


def make_ats_id(token: str, eu: bool) -> str:
    return f"eu:{token}" if eu else token


def parse_iso(value: Any) -> datetime | None:
    """ISO-8601 string -> tz-aware UTC datetime; None for empty. Naive input is taken as UTC."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError as e:
        raise ParseError(f"bad date {value!r}") from e
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def parse_epoch_ms(value: Any) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=UTC)
    except (TypeError, ValueError, OverflowError, OSError) as e:
        raise ParseError(f"bad epoch {value!r}") from e


def load_json(resp: HttpResponse) -> Any:
    """Decode a JSON body or raise ParseError (never a bare ValueError)."""
    try:
        return resp.json()
    except ValueError as e:
        raise ParseError("response is not valid JSON", url=resp.url) from e


def expect(data: Any, kind: type, what: str, url: str | None = None) -> Any:
    if not isinstance(data, kind):
        raise ParseError(f"expected {kind.__name__} for {what}, got {type(data).__name__}", url=url)
    return data


def require(obj: dict[str, Any], key: str, url: str | None = None) -> Any:
    """obj[key], or ParseError when absent / null / empty string."""
    val = obj.get(key)
    if val is None or val == "":
        raise ParseError(f"posting is missing '{key}'", url=url)
    return val
