"""Name and domain normalisation used by the registry merge and by the ATS detector. Pure functions, no I/O."""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

# Trailing words that are legal forms or generic corporate decoration, not part of the brand.
LEGAL_SUFFIXES = frozenset({
    "inc", "incorporated", "corp", "corporation", "co", "company", "companies", "llc", "llp", "lp", "ltd", "limited",
    "plc", "holdings", "holding", "group", "sa", "ag", "gmbh", "nv", "bv", "ab", "oy", "spa", "srl", "pte", "pty",
    "kk", "ulc",
})
_LEADING = frozenset({"the"})

# Public suffixes with two labels that matter for the companies in the lists. Everything else uses the last two labels.
_SECOND_LEVEL = frozenset({
    "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au", "org.au", "co.jp", "ne.jp", "co.nz", "co.za", "co.in",
    "com.br", "com.mx", "com.ar", "com.cn", "com.hk", "com.sg", "com.tr", "com.tw", "co.kr", "co.il", "co.id", "com.my",
    "com.ph", "com.vn", "com.co", "com.pe", "com.ng", "co.th", "com.ua", "com.pl", "com.es", "com.de", "co.ke",
})

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def name_tokens(name: str) -> list[str]:
    text = _ascii(name or "").lower().replace("&", " and ")
    return [t for t in _NON_ALNUM.split(text) if t]


def normalise_name(name: str) -> str:
    """Lower case, accents folded, punctuation dropped, a leading 'The' and trailing legal suffixes removed.
    'Exxon Mobil Corporation' -> 'exxon mobil'; 'The Home Depot, Inc.' -> 'home depot'. Never returns an empty
    string for a non-empty name: if everything would be stripped the plain tokens are kept."""
    tokens = name_tokens(name)
    plain = list(tokens)
    while tokens and tokens[0] in _LEADING and len(tokens) > 1:
        tokens.pop(0)
    # ".com" style endings ("1-800-Flowers.com") are not part of the brand
    # (only when written with a dot: "Luma AI" is not "Luma", "Asserts.ai" is "Asserts")
    if len(tokens) > 1 and tokens[-1] in ("com", "io", "ai", "net", "org") and re.search(r"\.(com|io|ai|net|org)\W*$", (name or "").lower()):
        tokens.pop()
    while len(tokens) > 1 and tokens[-1] in LEGAL_SUFFIXES:
        tokens.pop()
    return " ".join(tokens or plain)


def compact(text: str) -> str:
    """Letters and digits only, lower case: 'Exxon Mobil' -> 'exxonmobil'. Used for identifier comparisons."""
    return _NON_ALNUM.sub("", _ascii(text or "").lower())


def host_of(url: str) -> str:
    """Lower-case host without port and without a leading 'www.'; '' for anything unusable."""
    if not url:
        return ""
    raw = url.strip()
    if "//" not in raw:
        raw = "//" + raw
    try:
        host = (urlsplit(raw).hostname or "").lower().rstrip(".")
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def registrable_domain(url: str) -> str:
    """'https://careers.www.example.co.uk/x' -> 'example.co.uk'. '' when there is no usable host."""
    host = host_of(url)
    if not host or "." not in host or re.fullmatch(r"[\d.]+", host):
        return ""
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in _SECOND_LEVEL:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def domain_label(url: str) -> str:
    """The brand label of a registrable domain: 'https://www.stripe.com' -> 'stripe'."""
    dom = registrable_domain(url)
    return dom.split(".")[0] if dom else ""


def site_url(website: str) -> str:
    """Normalise to 'https://host' (keeps the host as given, drops path and query). '' if unusable."""
    host = host_of(website)
    return f"https://{host}" if host else ""
