"""ATS detection for one company (PLAN.md section 6, steps 1-8).

Every HTTP request goes through the PoliteFetcher passed in (robots.txt, host lanes, block handling). A challenge,
CAPTCHA, 401/403 or robots disallow ends the attempt for that page: the result is status "blocked" with the reason,
never a workaround. Downloaded pages are data only; nothing from them is executed.

Outcomes: verified | blocked | unsupported | needs_review, always with a reason string.
"""
from __future__ import annotations

import asyncio
import html as _html
import logging
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from ..errors import BlockedError, FetchError, ParseError, RobotsDisallowedError
from ..fetch.client import LoginRedirectError
from ..models import ProbeResult, Source
from .evidence import Evidence
from .names import LEGAL_SUFFIXES, compact, domain_label, host_of, name_tokens, normalise_name, registrable_domain, site_url

log = logging.getLogger(__name__)

VERIFIED, BLOCKED, UNSUPPORTED, NEEDS_REVIEW = "verified", "blocked", "unsupported", "needs_review"
STATUSES = (VERIFIED, BLOCKED, UNSUPPORTED, NEEDS_REVIEW)

MAX_PAGE_BYTES = 1_500_000
MAX_URLS_PER_PAGE = 800
MAX_CAREER_CANDIDATES = 6      # careers page candidates fetched per company (home page links + fallbacks)
MAX_DEEPER_LINKS = 5           # "view openings / search jobs" links followed one level deeper
MAX_VERIFY = 4                 # candidates probed per company
MAX_WORKDAY_SITES = 8
COMPANY_BUDGET_SECONDS = 120.0  # wall-clock cap per company: one company can never hold a worker longer than this
MIN_GUESS_NAME_LEN = 5          # a name-as-identifier match is never auto-enabled for shorter names
# Words that are also company names but match unrelated boards ("stage", "target"...). Never auto-enabled by name guess.
COMMON_WORDS = frozenset("""
stage target apple gap visa block square sage base basis bolt bridge bright brave build canvas carbon cargo
circle clear clever cloud coast compass core craft cross crown cycle dash delta digital door drive dust eagle echo edge
element ember engine epic expert fair field first flex flow focus forge fork form forward frame fresh front fuel fusion
gate gather gold grand graph green grid grove growth guide harbor hero high home hub icon impact index insight iron
island jump key kind lane launch lead leaf level light line link live logic loop lucid main map mark market matrix mint
mobile modern motion native next noble north nova oasis open orbit origin pace page palm path peak pilot pine pixel plan
planet point power prime pulse quest rapid reach relay rise river rocket root round route sage scale search shift signal
simple sky smart solid sound source space spark spot spring star steel stone stream strong summit sun swift table task
team tech thread tide titan token tower trace track trade trail true trust union unit upside urban vault venture verde
vertex view vista wave west wild wind wire wise wonder world yield zero zone
about after alpha amber anchor april arrow aspen atlas aurora beacon beyond blue bond boost box branch brand bridge
capital center central chase choice city class club coach common connect context cover credit curve data day deep direct
dream dynamic earth east energy equal even every express fast final fire fit flag flight foundation free future general
global good great ground group happy health heart honest hope human ideal inside joint just keep kite land legend
liberty lift little local lunar magic major master meta metro mission mutual national net new nine noon note nucleus
ocean one onyx optimum orange order pacific paper park partner pearl people phoenix plus polar post practice premier
pro project pure radius range real red regal reliable rest ridge right ring rock royal safe sea secure select sense
service seven silver site six smile snap social solar south speed square stack standard start state step sterling
still story strategy studio style success super sure sweet system talent three tiger total touch town trend triple
twin ultra united unity universal up us value velocity vision vital voice watch water way wealth white wide wing win
winter wolf work yellow young
""".split())
_DECOR_WORDS = frozenset({"careers", "career", "jobs", "job", "board", "openings", "positions", "hiring", "at", "join",
                          "work", "with", "us", "team", "the", "official", "page", "in", "opportunities", "roles", "open"})
GUESS_FAMILIES = ("greenhouse", "lever", "ashby")      # never workable
FRONTEND = frozenset({"phenom", "radancy"})            # sites that sit in front of another ATS
GENERIC_READABLE = frozenset({"radancy"})              # families whose pages carry JobPosting data the generic adapter reads

# Families that need extra fingerprints because their adapter may not exist yet. (family, regex over a URL, id group)
# The id group is only informational for families without an adapter.
_FP = [
    ("taleo", r"([a-z0-9-]+)\.taleo\.net/", 1),
    ("successfactors", r"(?:career\d*|performancemanager\d*|jobs)\.successfactors\.(?:com|eu)|rmkcdn\.successfactors\.com", 0),
    ("icims", r"([a-z0-9-]+)\.icims\.com", 1),
    ("smartrecruiters", r"(?:jobs|careers)\.smartrecruiters\.com/([A-Za-z0-9_-]+)", 1),
    ("workable", r"apply\.workable\.com/([a-z0-9-]+)", 1),
    ("jobvite", r"jobs\.jobvite\.com/([a-z0-9_-]+)", 1),
    ("eightfold", r"([a-z0-9-]+)\.eightfold\.ai", 1),
    ("avature", r"([a-z0-9-]+)\.avature\.net", 1),
    ("bamboohr", r"([a-z0-9-]+)\.bamboohr\.com/(?:careers|jobs|hiring)", 1),
    ("rippling", r"ats\.rippling\.com/([a-z0-9-]+)", 1),
    ("gem", r"jobs\.gem\.com/([a-z0-9-]+)", 1),
    ("teamtailor", r"([a-z0-9-]+)\.teamtailor\.com", 1),
    ("recruitee", r"([a-z0-9-]+)\.recruitee\.com", 1),
    ("breezy", r"([a-z0-9-]+)\.breezy\.hr", 1),
    ("personio", r"([a-z0-9-]+)\.jobs\.personio\.(?:de|com)", 1),
    ("pinpoint", r"([a-z0-9-]+)\.pinpointhq\.com", 1),
    ("ukg", r"recruiting\d*\.ultipro\.com/([A-Za-z0-9]+)|[a-z0-9-]+\.ukg\.com/careers", 1),
    ("adp", r"(?:workforcenow|recruiting|myjobs)\.adp\.com", 0),
    ("paylocity", r"recruiting\.paylocity\.com", 0),
    ("dayforce", r"[a-z0-9-]*\.?dayforcehcm\.com", 0),
    ("cornerstone", r"([a-z0-9-]+)\.csod\.com", 1),
    ("jazzhr", r"([a-z0-9-]+)\.applytojob\.com", 1),
    ("radancy", r"tbcdn\.talentbrew\.com|\.talentbrew\.com|radancy\.net", 0),
    ("phenom", r"cdn\.phenompeople\.com|\.phenompeople\.com", 0),
]
FINGERPRINTS = [(fam, re.compile(rx, re.IGNORECASE), grp) for fam, rx, grp in _FP]
# markers that appear inside page source rather than in a URL
TEXT_MARKERS = [("phenom", re.compile(r"phApp\.ddo|cdn\.phenompeople\.com", re.IGNORECASE)),
                ("radancy", re.compile(r"tbcdn\.talentbrew\.com", re.IGNORECASE))]

_URL_RE = re.compile(r"""(?:https?:)?//[A-Za-z0-9][A-Za-z0-9.-]*\.[A-Za-z]{2,}(?::\d+)?(?:/[^\s"'<>\\)\]}]*)?""")
_CAREER_TEXT = re.compile(r"\b(careers?|jobs?|join\s+us|work\s+(?:with|at)\s+us|we(?:'|’)?re\s+hiring|open\s+roles?|opportunities)\b", re.I)
_CAREER_HREF = re.compile(r"(career|/jobs?(?:/|$|\?)|join-?us|work-?with-?us|work-?at|hiring)", re.I)
_OPEN_TEXT = re.compile(
    r"(view|see|search|browse|explore|find)\s+(all\s+)?(open\s+|current\s+|available\s+)?(openings|jobs|positions|roles|opportunities|careers)"
    r"|open\s+(positions|roles|jobs)|current\s+openings|job\s+search|search\s+jobs|all\s+jobs|apply\s+now", re.I)
_SKIP_HOSTS = ("linkedin.com", "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com", "glassdoor.com",
               "indeed.com", "tiktok.com", "wikipedia.org", "play.google.com", "apps.apple.com", "github.com")
_BLOCK_WORDS = ("bot challenge", "access refused", "http 403", "http 401", "robots.txt", "html returned where json",
                "captcha", "challenge")
_WORKDAY_SKIP = re.compile(
    r"(?<![a-z])(internal|test|testing|staging|preview|sandbox|employee|employees|alumni|referral|contingent|contractor|"
    r"agency|vendor|supplier|admin|demo|training|uat|sbx|dev)(?![a-z])", re.I)
_US_STATES = ("AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|"
              "OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY")
_US_LOCATION = re.compile(rf"\bUnited States\b|\bUSA\b|\bU\.S\.|,\s*(?:{_US_STATES})\b|,\s*US\b|\bUS-Remote\b|\bRemote,?\s*US\b")


# ------------------------------------------------------------------------------------------------ adapters

def available_adapters() -> dict[str, Any]:
    """All adapter classes that import cleanly right now. Adapters other agents are still writing are picked up as
    soon as they import; one that fails to import is skipped (and logged) instead of stopping the run."""
    from .. import adapters as pkg
    try:
        return dict(pkg.load_all())
    except Exception as exc:   # an adapter module is broken or half written
        log.warning("load_all failed (%s); importing adapters one by one", exc)
        import importlib
        import pkgutil
        for m in pkgutil.iter_modules(pkg.__path__):
            if m.name == "base":
                continue
            try:
                importlib.import_module(f"{pkg.__name__}.{m.name}")
            except Exception as inner:
                log.warning("adapter module %s skipped: %s", m.name, inner)
        return dict(pkg.ADAPTERS)


def _family_of(url: str, adapters: dict[str, Any]) -> tuple[str, str] | None:
    from .. import adapters as pkg
    try:
        hit = pkg.detect_family(url)
        if hit:
            return hit
    except Exception:
        for fam, cls in adapters.items():
            try:
                ident = cls.detect(url)
            except Exception:
                continue
            if ident:
                return fam, ident
    return None


# ------------------------------------------------------------------------------------------------ pages

@dataclass
class Page:
    url: str
    final_url: str = ""
    status: int = 0
    text: str = ""
    error: str = ""
    blocked: str = ""
    login: str = ""      # set when a redirect led to a login / authentication URL (not followed)
    chain: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.status == 200 and bool(self.text)


async def fetch_page(fetcher: Any, url: str) -> Page:
    page = Page(url=url)
    try:
        resp = await fetcher.get(url)
    except LoginRedirectError as exc:
        page.login = exc.reason
    except RobotsDisallowedError as exc:
        page.blocked = f"robots.txt disallows {exc.url or url}"
    except BlockedError as exc:
        page.blocked = exc.reason
    except FetchError as exc:
        page.error = exc.reason
    except Exception as exc:   # never let one company stop the run
        page.error = f"{type(exc).__name__}: {exc}"
    else:
        page.status = resp.status
        page.final_url = resp.url
        page.chain = [url] if resp.url == url else [url, resp.url]
        ctype = resp.headers.get("content-type", "").lower()
        if resp.status == 200 and ("html" in ctype or "xml" in ctype or not ctype):
            page.text = resp.content[:MAX_PAGE_BYTES].decode("utf-8", errors="replace")
        elif resp.status != 200:
            page.error = f"HTTP {resp.status}"
    return page


def extract_urls(text: str) -> list[str]:
    """Absolute URLs found anywhere in the markup, scripts and inline JSON (escaped slashes undone), de-duplicated."""
    flat = text.replace("\\/", "/").replace("\\u002F", "/").replace("&amp;", "&")
    seen: dict[str, None] = {}
    for m in _URL_RE.finditer(flat):
        u = m.group(0).rstrip(".,;:'\"")
        if u.startswith("//"):
            u = "https:" + u
        seen.setdefault(u, None)
        if len(seen) >= MAX_URLS_PER_PAGE:
            break
    return list(seen)


def extract_anchors(text: str, base: str) -> list[tuple[str, str]]:
    """(absolute href, link text) for every <a href>."""
    out: list[tuple[str, str]] = []
    try:
        soup = BeautifulSoup(text, "lxml")
    except Exception:
        return out
    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        try:
            absu = urljoin(base, _html.unescape(href))
        except ValueError:
            continue
        if absu.startswith(("http://", "https://")):
            out.append((absu, " ".join(a.get_text(" ", strip=True).split())[:120]))
    return out


def looks_js_rendered(text: str) -> bool:
    try:
        soup = BeautifulSoup(text, "lxml")
        scripts = len(soup.find_all("script"))
        for t in soup(["script", "style", "noscript"]):
            t.decompose()
        return len(soup.get_text(" ", strip=True)) < 800 and scripts > 3
    except Exception:
        return False


# ------------------------------------------------------------------------------------------------ fingerprints

@dataclass
class Finding:
    family: str
    ats_id: str
    url: str            # the URL (link, iframe, script, final address) that matched
    page: str           # the page it was found on
    pattern: str
    snippet: str
    supported: bool     # an adapter for the family exists right now
    hint: bool = False  # a front-end marker only (no identifier)

    def key(self) -> tuple[str, str]:
        return self.family, self.ats_id


def _snippet(text: str, needle: str) -> str:
    flat = text.replace("\\/", "/").replace("&amp;", "&")
    i = flat.find(needle)
    if i < 0 and needle.startswith("https:"):
        i = flat.find(needle[len("https:"):])
    if i < 0:
        return needle
    return " ".join(flat[max(0, i - 80): i + len(needle) + 80].split())


def scan_page(page_url: str, text: str, adapters: dict[str, Any]) -> list[Finding]:
    """Fingerprints in the final address, links, iframes, script addresses and inline data of one page."""
    found: dict[tuple[str, str], Finding] = {}
    for u in [page_url, *extract_urls(text)]:
        hit = _family_of(u, adapters)
        if hit:
            fam, ident = hit
            found.setdefault((fam, ident), Finding(fam, ident, u, page_url, f"{fam} adapter fingerprint", _snippet(text, u), True))
        for fam, rx, grp in FINGERPRINTS:
            if fam in adapters:
                continue   # the adapter's own detect() is authoritative for families that have one
            m = rx.search(u)
            if m:
                ident = (m.group(grp) if grp and m.groups() else "") or ""
                found.setdefault((fam, ident), Finding(fam, ident, u, page_url, f"{fam}: /{rx.pattern[:60]}/", _snippet(text, u), False,
                                                       hint=not ident and fam in FRONTEND))
    for fam, rx in TEXT_MARKERS:
        m = rx.search(text)
        if m and not any(k[0] == fam for k in found):
            found[(fam, "")] = Finding(fam, "", page_url, page_url, f"{fam} marker: {m.group(0)}", _snippet(text, m.group(0)), fam in adapters, hint=True)
    return list(found.values())


# ------------------------------------------------------------------------------------------------ results

@dataclass
class DetectResult:
    status: str = NEEDS_REVIEW
    reason: str = ""
    family: str = ""                       # the family found (also for unsupported / needs_review)
    website: str = ""
    rows: list[dict[str, str]] = field(default_factory=list)   # name, careers_url, ats_type, ats_id, enabled, notes
    evidence: list[Evidence] = field(default_factory=list)
    foreign_state: str = ""                # "", "ok" (US jobs found), "none", "unchecked"
    us_jobs: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {"status": self.status, "reason": self.reason, "family": self.family, "website": self.website,
                "rows": self.rows, "evidence": [e.to_dict() for e in self.evidence],
                "foreign_state": self.foreign_state, "us_jobs": self.us_jobs}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> DetectResult:
        return cls(d.get("status", NEEDS_REVIEW), d.get("reason", ""), d.get("family", ""), d.get("website", ""),
                   d.get("rows", []), [Evidence.from_dict(e) for e in d.get("evidence", [])],
                   d.get("foreign_state", ""), d.get("us_jobs"))


def _looks_blocked(reason: str) -> bool:
    low = reason.lower()
    return any(w in low for w in _BLOCK_WORDS)


def _decor_free(raw: str) -> str:
    """'Jobs at Stripe, Inc.' -> 'stripe': tokens without careers-page decoration and legal suffixes, joined."""
    toks = [t for t in name_tokens(raw) if t not in _DECOR_WORDS]
    while len(toks) > 1 and toks[-1] in LEGAL_SUFFIXES:
        toks.pop()
    return "".join(toks)


def _name_trusted(name: str) -> tuple[bool, str]:
    """May a name-as-identifier match for this company be enabled without a human looking at it?"""
    key = compact(normalise_name(name))
    if len(key) < MIN_GUESS_NAME_LEN:
        return False, f"company name '{name}' is shorter than {MIN_GUESS_NAME_LEN} characters; a name match is not trusted"
    if key in COMMON_WORDS or normalise_name(name) in COMMON_WORDS:
        return False, f"company name '{name}' is a common word; a name match is not trusted"
    return True, ""


def _board_equals(name: str, website: str, probe: ProbeResult, page_title: str) -> tuple[bool, str]:
    """The board name (else the page title) equals the company name or its domain label after removing decoration."""
    key = compact(normalise_name(name))
    wanted = {w for w in (key, domain_label(website)) if len(w) >= 4}
    for source_label, raw in (("board name", probe.board_name or ""), ("page title", page_title)):
        if not compact(raw):
            continue
        parts = [p for p in re.split(r"\s+[|\u2013\u2014-]\s+", raw) if p.strip()] or [raw]
        if any(_decor_free(p) in wanted for p in [raw, *parts] if _decor_free(p)):
            return True, f"{source_label} '{raw}' equals the company name"
        return False, f"{source_label} '{raw}' does not equal '{name}'"
    return False, "no board name or page title to confirm"


def _board_ok(name: str, website: str, probe: ProbeResult, ats_id: str, strict: bool, page_title: str = "") -> tuple[bool, str]:
    """Does the probed board belong to this company?

    strict (name-as-identifier guesses): the board name / page title must EQUAL the company's normalised name (or its
    domain label) once careers-page decoration is removed: no substring, no short-token matches. Names shorter than
    MIN_GUESS_NAME_LEN or that are common English words are never accepted here (the caller turns that into
    needs_review). Not strict (identifier found on the company's own page): the older, more lenient comparison."""
    key = compact(normalise_name(name))
    label = domain_label(website)
    if strict:
        trusted, why = _name_trusted(name)
        if not trusted:
            return False, why
        return _board_equals(name, website, probe, page_title)

    wanted_l = [c for c in {key, label} if len(c) >= 3]
    sig = [t for t in name_tokens(normalise_name(name)) if len(t) >= 4]

    def near(a: str, b: str) -> bool:
        return bool(a and b and min(len(a), len(b)) >= 3 and (a in b or b in a))

    c = compact(probe.board_name or "")
    if c:
        if any(near(w, c) for w in wanted_l) or any(t in c for t in sig):
            return True, f"board name '{probe.board_name}' matches"
        return False, f"board name '{probe.board_name}' does not match '{name}'"
    ident = compact(ats_id.split("|")[0].replace("eu:", ""))
    if any(w == ident or (len(w) >= 5 and near(w, ident)) for w in wanted_l):
        return True, "identifier resembles the company name"
    return True, "no board name to compare"


async def _probe(fetcher: Any, adapters: dict[str, Any], family: str, ats_id: str, name: str, careers_url: str) -> tuple[ProbeResult | None, str, bool]:
    """(probe result, error text, blocked?). Never raises."""
    cls = adapters.get(family)
    if cls is None:
        return None, f"no adapter for {family}", False
    try:
        pr = await cls().probe(fetcher, Source(company=name, ats_id=ats_id, careers_url=careers_url))
    except BlockedError as exc:
        return None, exc.reason, True
    except (FetchError, ParseError) as exc:
        return None, exc.reason, _looks_blocked(exc.reason)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}", False
    if not pr.ok:
        return pr, pr.reason, _looks_blocked(pr.reason)
    return pr, "", False


def _probe_text(pr: ProbeResult | None, err: str) -> str:
    if pr is not None and pr.ok:
        return f"ok: {pr.evidence or pr.job_count}; sample: {'; '.join(pr.sample_titles[:3])}"[:300]
    return f"failed: {err}"[:300]


# ------------------------------------------------------------------------------------------------ workday

async def _workday_rows(fetcher: Any, adapters: dict[str, Any], name: str, ats_id: str, probe0: ProbeResult | None,
                        evid: list[Evidence], page_url: str) -> tuple[list[dict[str, str]], str]:
    """One row per real external career site on the tenant (primary first)."""
    from ..adapters.workday import parse_sites_from_robots
    tenant, wd, site = ats_id.split("|")
    base = f"https://{tenant}.{wd}.myworkdayjobs.com"
    rows = [{"name": name, "careers_url": f"{base}/{site}", "ats_type": "workday", "ats_id": ats_id, "enabled": "yes",
             "notes": f"{probe0.job_count} postings" if probe0 and probe0.job_count is not None else ""}]
    listed: list[str] = []
    try:
        resp = await fetcher.get(f"{base}/robots.txt")
        if resp.status == 200:
            listed = parse_sites_from_robots(resp.text)
    except FetchError as exc:
        return rows, f"tenant robots.txt not read ({exc.reason})"
    except Exception as exc:
        return rows, f"tenant robots.txt not read ({type(exc).__name__})"
    extra: list[str] = []
    seen = {site.lower()}
    for s in listed:
        if s.lower() in seen or _WORKDAY_SKIP.search(s):
            continue
        seen.add(s.lower())
        extra.append(s)
    kept = 0
    for s in extra[: MAX_WORKDAY_SITES - 1]:
        sid = f"{tenant}|{wd}|{s}"
        pr, err, _blocked = await _probe(fetcher, adapters, "workday", sid, name, f"{base}/{s}")
        evid.append(Evidence(name, page_url, "", f"workday tenant robots.txt lists site '{s}'", "", _probe_text(pr, err)))
        if pr is not None and pr.ok:
            rows.append({"name": f"{name} ({s})", "careers_url": f"{base}/{s}", "ats_type": "workday", "ats_id": sid,
                         "enabled": "yes", "notes": f"{pr.job_count} postings; second career site of tenant {tenant}"})
            kept += 1
    note = f"workday tenant lists {len(listed)} sites; {len(rows)} emitted ({kept} besides the detected one)"
    return rows, note


# ------------------------------------------------------------------------------------------------ foreign unicorns

async def count_us_jobs(fetcher: Any, adapters: dict[str, Any], family: str, ats_id: str, name: str, careers_url: str) -> int | None:
    """Number of listed jobs with a US location; None when the adapter cannot list cheaply or the call failed."""
    cls = adapters.get(family)
    if cls is None or not getattr(cls, "whole_list", False):
        return None
    try:
        lr = await cls().list_jobs(fetcher, Source(company=name, ats_id=ats_id, careers_url=careers_url))
    except Exception as exc:
        log.info("US job check failed for %s: %s", name, exc)
        return None
    n = 0
    for j in lr.jobs:
        if "US" in (j.countries or []) or any(_US_LOCATION.search(loc or "") for loc in j.locations):
            n += 1
    return n


# ------------------------------------------------------------------------------------------------ guess (step 6)

async def _board_title(fetcher: Any, family: str, token: str) -> str:
    url = {"lever": f"https://jobs.lever.co/{token}", "ashby": f"https://jobs.ashbyhq.com/{token}",
           "greenhouse": f"https://boards.greenhouse.io/{token}"}.get(family)
    if not url:
        return ""
    page = await fetch_page(fetcher, url)
    if not page.ok:
        return ""
    parts = []
    m = re.search(r"<title[^>]*>(.*?)</title>", page.text, re.I | re.S)
    if m:
        parts.append(_html.unescape(m.group(1)))
    for prop in ("og:title", "og:site_name"):
        m = re.search(rf'<meta[^>]+property=["\']{prop}["\'][^>]+content=["\']([^"\']*)', page.text, re.I)
        if m:
            parts.append(_html.unescape(m.group(1)))
    return " | ".join(p.strip() for p in parts if p.strip())


async def guess_ats(fetcher: Any, adapters: dict[str, Any], name: str, website: str, evid: list[Evidence]) -> tuple[str, str, ProbeResult, str, bool] | None:
    """Name-as-identifier guess against Greenhouse, Lever and Ashby ONLY. A board counts only when its name or page
    title EQUALS the company's normalised name (no substring match). Returns (family, ats_id, probe, why, auto) or
    None; auto is False when the board matches but the name is too short / a common word to enable without a human."""
    trusted, trust_why = _name_trusted(name)
    review: tuple[str, str, ProbeResult, str, bool] | None = None
    key = compact(normalise_name(name))
    tokens: list[str] = []
    for t in (key, "-".join(name_tokens(normalise_name(name))), domain_label(website)):
        if len(t) >= 3 and t not in tokens:
            tokens.append(t)
    for token in tokens[:3]:
        for fam in GUESS_FAMILIES:
            if fam not in adapters:
                continue
            pr, err, blocked = await _probe(fetcher, adapters, fam, token, name, "")
            if blocked:
                evid.append(Evidence(name, "", "", f"guess {fam}:{token}", "", _probe_text(pr, err)))
                continue
            if pr is None or not pr.ok:
                continue
            title = "" if pr.board_name else await _board_title(fetcher, fam, token)
            ok, why = _board_equals(name, website, pr, title)
            if ok and not trusted:
                why = f"{why}, but {trust_why}"
            evid.append(Evidence(name, "", "", f"name-as-identifier guess {fam}:{token}", why, _probe_text(pr, err)))
            if ok and trusted:
                return fam, token, pr, why, True
            if ok and review is None:
                review = (fam, token, pr, why, False)
    return review


# ------------------------------------------------------------------------------------------------ main entry

def _own_domain(url: str, website: str) -> bool:
    a, b = registrable_domain(url), registrable_domain(website)
    return bool(a and a == b)


def _rank_links(anchors: list[tuple[str, str]], website: str, adapters: dict[str, Any], pattern: re.Pattern[str], use_href: bool) -> list[str]:
    scored: list[tuple[int, str]] = []
    seen: set[str] = set()
    for href, text in anchors:
        host = host_of(href)
        if any(host == s or host.endswith("." + s) for s in _SKIP_HOSTS):
            continue
        path = urlsplit(href).path + ("?" + urlsplit(href).query if urlsplit(href).query else "")
        by_text = bool(pattern.search(text))
        by_href = use_href and bool(_CAREER_HREF.search(host.split(".")[0] + path))
        if not (by_text or by_href):
            continue
        key = href.split("#")[0]
        if key in seen:
            continue
        seen.add(key)
        score = 0
        score += 4 if _family_of(href, adapters) else 0
        score += 3 if _own_domain(href, website) else 0
        score += 2 if by_text and by_href else 0
        score += 1 if re.fullmatch(r"(careers?|jobs?)", text.strip(), re.I) else 0
        scored.append((-score, key))
    scored.sort(key=lambda t: t[0])
    return [u for _, u in scored]


def _fallback_urls(website: str) -> list[str]:
    dom = registrable_domain(website)
    base = site_url(website)
    out = [f"{base}/careers", f"{base}/jobs"]
    if dom:
        out += [f"https://careers.{dom}", f"https://jobs.{dom}"]
    return out


async def detect_company(fetcher: Any, name: str, website: str, *, careers_url: str = "", pinned: list[dict[str, str]] | None = None,
                         foreign: bool = False) -> DetectResult:
    """Run PLAN.md section 6 for one company. Never raises."""
    try:
        async with asyncio.timeout(COMPANY_BUDGET_SECONDS):
            return await _detect(fetcher, name, website, careers_url, pinned or [], foreign)
    except TimeoutError:
        log.warning("detect for %s exceeded its %.0fs budget", name, COMPANY_BUDGET_SECONDS)
        res = DetectResult(NEEDS_REVIEW, f"timed out after {COMPANY_BUDGET_SECONDS:.0f}s", website=website)
        res.rows = [{"name": name, "careers_url": "", "ats_type": "", "ats_id": "", "enabled": "no", "notes": ""}]
        res.evidence = [Evidence(name, website, "", "", "", "", status=res.status, reason=res.reason)]
        return res
    except Exception as exc:   # last-resort guard: record and move on
        log.exception("detect failed for %s", name)
        res = DetectResult(NEEDS_REVIEW, f"detector error: {type(exc).__name__}: {exc}", website=website)
        res.rows = [{"name": name, "careers_url": "", "ats_type": "", "ats_id": "", "enabled": "no", "notes": ""}]
        res.evidence = [Evidence(name, website, "", "", "", "", status=res.status, reason=res.reason)]
        return res


def _finish(res: DetectResult, name: str, status: str, reason: str, *, page: Page | None = None, careers_url: str = "",
            pattern: str = "", snippet: str = "", probe: str = "", family: str = "") -> DetectResult:
    res.status, res.reason = status, reason
    if family:
        res.family = family
    if not res.rows:
        res.rows = [{"name": name, "careers_url": careers_url or (page.final_url if page else ""), "ats_type": "", "ats_id": "",
                     "enabled": "no", "notes": ""}]
    res.evidence.append(Evidence(name, (page.final_url or page.url) if page else careers_url, " -> ".join(page.chain) if page else "",
                                 pattern, snippet, probe, status=status, reason=reason))
    return res


async def _detect(fetcher: Any, name: str, website: str, careers_url: str, pinned: list[dict[str, str]], foreign: bool) -> DetectResult:
    adapters = available_adapters()
    res = DetectResult(website=website)

    # ---- rows that already carry ats_type + ats_id win; they are only verified ----------------------------------
    if pinned:
        return await _verify_pinned(fetcher, adapters, name, website, pinned, res)

    pages: list[Page] = []
    findings: list[Finding] = []
    problems: list[str] = []          # blocked / unreachable reasons
    blocked_any = False
    best: Page | None = None
    js_note = ""

    def take(page: Page) -> list[Finding]:
        nonlocal best, blocked_any, js_note
        if page.login:
            problems.append(f"{page.url}: {page.login}")
            return []
        if page.blocked:
            blocked_any = True
            problems.append(f"{page.url}: {page.blocked}")
            return []
        if not page.ok:
            problems.append(f"{page.url}: {page.error or 'no content'}")
            return []
        pages.append(page)
        if best is None and page.url != website:
            best = page
        if looks_js_rendered(page.text):
            js_note = "js-rendered, not examined"
        return scan_page(page.final_url or page.url, page.text, adapters)

    def real(fs: list[Finding]) -> list[Finding]:
        return [f for f in fs if not f.hint]

    if website:
        # 1. find the careers page --------------------------------------------------------------------------
        first: list[str] = [careers_url] if careers_url else []
        home: Page | None = None
        if not careers_url:
            home = await fetch_page(fetcher, website)
            fs = take(home)
            findings += fs
            if real(fs):
                best = best or home
            anchors = extract_anchors(home.text, home.final_url or website) if home.ok else []
            first = _rank_links(anchors, website, adapters, _CAREER_TEXT, True)[:3]
        todo = list(dict.fromkeys(first + ([] if careers_url else _fallback_urls(website))))
        if home is not None:
            todo = [u for u in todo if u not in (home.url, home.final_url)]
        # 2/3. fetch, follow redirects, scan --------------------------------------------------------------------
        for u in todo[:MAX_CAREER_CANDIDATES]:
            if real(findings):
                break
            if home is not None and (home.blocked and registrable_domain(u) == registrable_domain(website)) and u.startswith(site_url(website)):
                continue   # the site refused us; do not hammer its other paths
            findings += take(await fetch_page(fetcher, u))
        # 4. one level deeper -------------------------------------------------------------------------------------
        if not real(findings) and best is not None:
            links = _rank_links(extract_anchors(best.text, best.final_url or best.url), website, adapters, _OPEN_TEXT, False)
            seen_urls = {p.url for p in pages} | {p.final_url for p in pages}
            for u in [l for l in links if l not in seen_urls][:MAX_DEEPER_LINKS]:
                findings += take(await fetch_page(fetcher, u))
                if real(findings):
                    break
        # 8. front-end over another ATS: look at one job page's apply links ----------------------------------------
        if findings and not [f for f in real(findings) if f.family not in FRONTEND]:
            front = next((p for p in pages if any(f.family in FRONTEND and f.page in (p.final_url, p.url) for f in findings)), best)
            if front is not None:
                jobs = [a for a, _t in extract_anchors(front.text, front.final_url or front.url) if re.search(r"/job/|/jobs?/\d|/requisition", a, re.I)]
                for u in jobs[:1]:
                    findings += take(await fetch_page(fetcher, u))

    # 5. headless rendering is deliberately not performed (it would bypass PoliteFetcher's robots and lanes)
    careers_best = best.final_url if best else ""

    return await _decide(fetcher, adapters, name, website, careers_best, findings, pages, problems, blocked_any, js_note, foreign, res)


async def _decide(fetcher: Any, adapters: dict[str, Any], name: str, website: str, careers_best: str, findings: list[Finding],
                  pages: list[Page], problems: list[str], blocked_any: bool, js_note: str, foreign: bool, res: DetectResult) -> DetectResult:
    page_of = {p.final_url or p.url: p for p in pages}
    uniq: dict[tuple[str, str], Finding] = {}
    for f in findings:
        uniq.setdefault(f.key(), f)
    cands = list(uniq.values())
    real = [f for f in cands if f.family not in FRONTEND and not f.hint]
    # a front-end with an identifier (phenom host|cc/lang) is only used when nothing underlying was revealed
    fronts = [f for f in cands if f.family in FRONTEND and f.ats_id]
    own_page = lambda f: page_of.get(f.page)                                           # noqa: E731
    cu = lambda f: (f.url if not _own_domain(f.url, website) else f.page)              # noqa: E731

    supported = [f for f in real if f.supported]
    unsupported = [f for f in real if not f.supported]
    # rule 8: when the apply links revealed an underlying ATS, that one is used and the front-end is ignored
    ordered = supported if supported else [f for f in fronts if f.supported]
    verified_ok: list[tuple[Finding, ProbeResult]] = []
    fail_notes: list[str] = []
    blocked_probe = False
    mismatch: list[str] = []

    for f in ordered[:MAX_VERIFY]:
        pr, err, blk = await _probe(fetcher, adapters, f.family, f.ats_id, name, cu(f))
        page = own_page(f)
        ev = Evidence(name, f.page, " -> ".join(page.chain) if page else "", f.pattern, f.snippet, _probe_text(pr, err))
        if pr is not None and pr.ok:
            ok, why = _board_ok(name, website, pr, f.ats_id, False)
            ev.probe_result += f"; {why}"
            if ok:
                ev.status, ev.reason = VERIFIED, why
                res.evidence.append(ev)
                verified_ok.append((f, pr))
                continue
            ev.status, ev.reason = NEEDS_REVIEW, f"name mismatch: {why}"
            mismatch.append(f"{f.family}:{f.ats_id} ({why})")
        else:
            blocked_probe = blocked_probe or blk
            ev.status, ev.reason = (BLOCKED if blk else NEEDS_REVIEW), f"probe failed: {err}"
            fail_notes.append(f"{f.family}:{f.ats_id} {err}")
        res.evidence.append(ev)

    # workday: several ids of one tenant are sites of one company, not competing candidates
    groups: dict[str, list[tuple[Finding, ProbeResult]]] = {}
    for f, pr in verified_ok:
        groups.setdefault(f"workday:{f.ats_id.split('|')[0]}" if f.family == "workday" else f"{f.family}:{f.ats_id}", []).append((f, pr))

    if len(groups) == 1:
        (f, pr) = next(iter(groups.values()))[0]
        res.family = f.family
        if f.family == "workday":
            rows, wnote = await _workday_rows(fetcher, adapters, name, f.ats_id, pr, res.evidence, f.page)
            # sites found directly on the page besides the first
            res.rows = rows
            reason = f"workday verified; {wnote}"
        else:
            rows = [{"name": name, "careers_url": cu(f), "ats_type": f.family, "ats_id": f.ats_id, "enabled": "yes",
                     "notes": (pr.evidence or (f"{pr.job_count} jobs" if pr.job_count is not None else ""))[:160]}]
            res.rows = rows
            reason = f"{f.family} verified: {pr.evidence or pr.job_count}"
        await _foreign_check(fetcher, adapters, res, name, foreign)
        res.status, res.reason = VERIFIED, reason
        return res
    if len(groups) > 1:
        listing = ", ".join(sorted(groups))
        return _finish(res, name, NEEDS_REVIEW, f"several candidates verified: {listing}", careers_url=careers_best,
                       family="|".join(sorted({k.split(':')[0] for k in groups})), probe="several probes ok")

    # ---- nothing verified from the pages ----------------------------------------------------------------------------
    if mismatch:
        return _finish(res, name, NEEDS_REVIEW, "name mismatch: " + "; ".join(mismatch), careers_url=careers_best, family=ordered[0].family)
    if fail_notes and blocked_probe and not blocked_any:
        return _finish(res, name, BLOCKED, "ATS refused the probe: " + "; ".join(fail_notes), careers_url=careers_best, family=ordered[0].family)
    if fail_notes:
        return _finish(res, name, NEEDS_REVIEW, "probe failed: " + "; ".join(fail_notes), careers_url=careers_best, family=ordered[0].family)

    # unsupported families, or a front-end the generic adapter can read
    if unsupported or [f for f in cands if f.family in FRONTEND and not f.supported]:
        f = (unsupported or [f for f in cands if f.family in FRONTEND])[0]
        if f.family in GENERIC_READABLE and "generic" in adapters:
            origin = site_url(f.page)
            pr, err, blk = await _probe(fetcher, adapters, "generic", origin, name, f.page)
            res.evidence.append(Evidence(name, f.page, "", f.pattern, f.snippet, _probe_text(pr, err),
                                         status=VERIFIED if pr and pr.ok else NEEDS_REVIEW, reason=f"{f.family} read through the generic adapter"))
            if pr is not None and pr.ok:
                res.family = f.family
                res.rows = [{"name": name, "careers_url": f.page, "ats_type": "generic", "ats_id": origin, "enabled": "yes",
                             "notes": f"{f.family} front-end read via generic adapter; {pr.evidence}"[:200]}]
                res.status, res.reason = VERIFIED, f"{f.family} site read by the generic adapter"
                return res
        fams = sorted({x.family for x in (unsupported or [f])})
        return _finish(res, name, UNSUPPORTED, f"no adapter for {', '.join(fams)}", careers_url=cu(f),
                       pattern=f.pattern, snippet=f.snippet, family=fams[0])
    hints = [f for f in cands if f.hint]
    if hints:
        h = hints[0]
        return _finish(res, name, NEEDS_REVIEW, f"{h.family} front-end found but the underlying ATS was not revealed",
                       careers_url=careers_best, pattern=h.pattern, snippet=h.snippet, family=h.family)

    # ---- step 6: name-as-identifier guess ---------------------------------------------------------------------------
    guess = await guess_ats(fetcher, adapters, name, website, res.evidence)
    if guess and not website:
        # Without a website the only evidence is the name itself, so a board is never enabled automatically.
        fam, token, pr, why, _auto = guess
        return _finish(res, name, NEEDS_REVIEW, f"no website known; possible {fam} board '{token}' ({why}) - not enabled, "
                       "confirm by hand", family=fam)
    if guess and not guess[4]:
        fam, token, pr, why, _auto = guess
        return _finish(res, name, NEEDS_REVIEW, f"possible {fam} board '{token}' found by name only ({why}) - not enabled, "
                       "confirm by hand", family=fam, careers_url=careers_best)
    if guess:
        fam, token, pr, why, _auto = guess
        res.family = fam
        res.rows = [{"name": name, "careers_url": careers_best, "ats_type": fam, "ats_id": token, "enabled": "yes",
                     "notes": f"found by name-as-identifier guess ({why}); {pr.evidence or pr.job_count}"[:200]}]
        await _foreign_check(fetcher, adapters, res, name, foreign)
        res.status, res.reason = VERIFIED, f"{fam} verified by name guess: {why}"
        res.evidence.append(Evidence(name, careers_best, "", f"guess {fam}:{token}", why, _probe_text(pr, ""), status=VERIFIED, reason=res.reason))
        return res

    # ---- no result: blocked, unreachable, or simply unclear -----------------------------------------------------------
    if not website:
        return _finish(res, name, NEEDS_REVIEW, "no website known and no Greenhouse/Lever/Ashby board named like the company")
    tail = f"; {js_note}" if js_note else ""
    if blocked_any and not pages:
        return _finish(res, name, BLOCKED, "; ".join(problems)[:300], careers_url=careers_best)
    if not pages and any("requires login" in p for p in problems):
        return _finish(res, name, NEEDS_REVIEW, "careers page requires login: " + "; ".join(problems)[:250], careers_url=careers_best)
    if not pages:
        return _finish(res, name, NEEDS_REVIEW, "site unreachable: " + "; ".join(problems)[:250])
    return _finish(res, name, NEEDS_REVIEW,
                   "no ATS fingerprint found on the careers page" + tail + (f" ({'; '.join(problems)[:150]})" if problems else ""),
                   page=pages[-1] if careers_best == "" else page_of.get(careers_best, pages[-1]), careers_url=careers_best,
                   probe="not probed")


async def _foreign_check(fetcher: Any, adapters: dict[str, Any], res: DetectResult, name: str, foreign: bool) -> None:
    if not foreign or not res.rows:
        return
    r0 = res.rows[0]
    n = await count_us_jobs(fetcher, adapters, r0["ats_type"], r0["ats_id"], name, r0["careers_url"])
    res.us_jobs = n
    if n is None:
        res.foreign_state = "unchecked"
        for r in res.rows:
            r["enabled"] = "no"
    elif n >= 1:
        res.foreign_state = "ok"
    else:
        res.foreign_state = "none"
        for r in res.rows:
            r["enabled"] = "no"


async def _verify_pinned(fetcher: Any, adapters: dict[str, Any], name: str, website: str, pinned: list[dict[str, str]], res: DetectResult) -> DetectResult:
    res.family = pinned[0]["ats_type"]
    ok_all = True
    reasons: list[str] = []
    for row in pinned:
        fam, ident = row["ats_type"].strip(), row["ats_id"].strip()
        out = dict(row)
        if fam not in adapters:
            out["enabled"] = "no"
            ok_all = False
            reasons.append(f"no adapter for {fam}")
            res.evidence.append(Evidence(name, row.get("careers_url", ""), "", "pinned row", "", f"no adapter for {fam}", status=UNSUPPORTED, reason=f"no adapter for {fam}"))
        else:
            pr, err, blk = await _probe(fetcher, adapters, fam, ident, name, row.get("careers_url", ""))
            good = pr is not None and pr.ok
            if not good:
                out["enabled"] = "no"
                ok_all = False
                reasons.append(f"{fam}:{ident} {err}")
            res.evidence.append(Evidence(name, row.get("careers_url", ""), "", "pinned row (ats_type/ats_id filled in)", "", _probe_text(pr, err),
                                         status=VERIFIED if good else (BLOCKED if blk else NEEDS_REVIEW), reason=err))
        res.rows.append(out)
    res.status = VERIFIED if ok_all else (UNSUPPORTED if all(r.startswith("no adapter") for r in reasons) else NEEDS_REVIEW)
    res.reason = "pinned row verified" if ok_all else "pinned row not verified: " + "; ".join(reasons)
    return res
