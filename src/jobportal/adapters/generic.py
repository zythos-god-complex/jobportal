"""Generic adapter for custom career sites: sitemap discovery + schema.org JobPosting structured data.

ats_id is the URL of the site whose robots.txt / sitemaps are read (usually the careers site origin, for example
"https://careers.example.com"); when empty, Source.careers_url is used. Optional Source.params:
  job_url_pattern  regex a sitemap URL must match to count as a job page (replaces the built-in heuristic)
  sitemap_urls     explicit list of sitemap URLs (skips robots.txt discovery)

Flow: robots.txt "Sitemap:" lines (else /sitemap.xml) -> follow sitemap indexes (bounded) -> keep job-looking page
URLs with their <lastmod> -> fetch only URLs not seen before, newest lastmod first, and read the page's JSON-LD
JobPosting. No sitemap job URLs: read JobPosting / ItemList structured data on the careers page itself. Nothing
machine-readable: ParseError("no machine-readable job list").

Delayed source: sitemaps refresh slowly, so every listing carries extra["delayed_source"] = True. The posted date is
the JobPosting's own datePosted, never the sitemap lastmod. job_id is a hash of the normalised page URL, so a page
whose URL changes looks like a new job (its datePosted then marks it old when it predates the baseline).

Only unseen pages are returned after the baseline, so such a listing is complete=False; it is complete=True only when
every candidate URL was covered by this one call (this is what lets a baseline finish). detect() never matches:
the registry uses this family only as the fallback for custom sites.
Not verified live against a real sitemap in this build (no testing allowed); the JSON-LD parser was modelled on
real Phenom job pages (HPE, Thermo Fisher), which carry JobPosting JSON-LD.
"""
from __future__ import annotations

import asyncio
import hashlib
import html as _html
import json
import re
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlparse

from bs4 import BeautifulSoup

from ..errors import BlockedError, FetchError, ParseError, RateLimitedError, RobotsDisallowedError
from ..fetch.types import Fetcher
from ..models import (
    ConditionalState,
    JobDetails,
    JobListing,
    ListResult,
    ProbeResult,
    Source,
)
from . import register
from ._common import (
    country_to_iso2,
    html_to_text,
    normalise_employment,
    parse_iso,
    unique,
)
from .base import Adapter

MAX_FETCH = 300            # job pages fetched per list call (newest lastmod first); the rest wait for the next cycle
MAX_SITEMAPS = 15          # sitemap documents fetched per call
MAX_DEPTH = 2              # index -> child index -> urlset
MAX_CANDIDATES = 20000
MAX_XML_BYTES = 50 * 1024 * 1024  # the sitemap protocol's own limit
NO_JOBS = "no machine-readable job list"

_JOB_WORDS = frozenset({
    "job", "jobs", "career", "careers", "position", "positions", "vacancy", "vacancies", "opening", "openings",
    "requisition", "requisitions", "opportunity", "opportunities", "posting", "postings", "role", "roles",
})
_LISTING_WORDS = frozenset({
    "search", "all", "list", "index", "results", "search-results", "categories", "category", "locations", "location",
    "teams", "team", "departments", "department", "page", "alerts", "apply", "login", "saved", "cart",
})
_SITEMAP_JOBISH = re.compile(r"job|career|position|vacanc|opening|requisition|posting", re.IGNORECASE)
_SITEMAP_LINE = re.compile(r"^\s*sitemap\s*:\s*(\S+)", re.IGNORECASE | re.MULTILINE)
_NEXT_PAGE = re.compile(r"""rel=["']next["']|[?&]page=\d""", re.IGNORECASE)
_TRACKING_PREFIX = "utm_"
_TRACKING_EXACT = frozenset({"gclid", "gclsrc", "dclid", "fbclid", "msclkid", "mc_cid", "mc_eid", "ref"})

# url -> lastmod seen when the page turned out not to be a job posting; spares refetching it every cycle (process-local)
_NOT_JOB: dict[str, str | None] = {}
_NOT_JOB_MAX = 50000

# url -> (lastmod, monotonic fetch time, listing) of pages already fetched OK in this process. Wide sweeps (baseline,
# full sweep: is_seen always False) can cover more than MAX_FETCH pages only by remembering earlier cycles' pages.
_FETCHED: dict[str, tuple[str | None, float, JobListing]] = {}
_FETCHED_MAX = 5000
_FETCHED_TTL = 12 * 3600.0


@dataclass
class _Cand:
    url: str
    lastmod: datetime | None
    lastmod_raw: str | None


@dataclass
class _Scan:
    jobs: list[JobListing]
    complete: bool
    total: int | None
    requests: int


# ---------------------------------------------------------------- JSON-LD (shared with the Phenom adapter)

def _is_job_posting(node: Any) -> bool:
    if not isinstance(node, dict):
        return False
    t = node.get("@type")
    types = t if isinstance(t, list) else [t]
    return any(isinstance(x, str) and x.lower().endswith("jobposting") for x in types)


def _walk(node: Any, postings: list[dict[str, Any]], urls: list[str], depth: int = 0) -> None:
    if depth > 8:
        return
    if isinstance(node, list):
        for n in node:
            _walk(n, postings, urls, depth + 1)
    elif isinstance(node, dict):
        if _is_job_posting(node):
            postings.append(node)
            return
        for key in ("@graph", "mainEntity", "hasPart"):
            if key in node:
                _walk(node[key], postings, urls, depth + 1)
        elements = node.get("itemListElement")
        if isinstance(elements, dict):
            elements = [elements]
        for el in elements if isinstance(elements, list) else []:
            item = el.get("item", el) if isinstance(el, dict) else el
            if _is_job_posting(item):
                postings.append(item)
            elif isinstance(item, str) and item.startswith(("http://", "https://", "/")):
                urls.append(item)
            elif isinstance(item, dict):
                url = item.get("url") or item.get("@id") or (el.get("url") if isinstance(el, dict) else None)
                if isinstance(url, str) and url:
                    urls.append(url)


def extract_ld(markup: str) -> tuple[list[dict[str, Any]], list[str]]:
    """(JobPosting dicts, item URLs of ItemLists without inline postings) from every JSON-LD block of a page.
    Tolerant: a block may hold an object, a list or an @graph; unparsable blocks are skipped."""
    soup = BeautifulSoup(markup, "lxml")
    postings: list[dict[str, Any]] = []
    urls: list[str] = []
    for script in soup.find_all("script", type=re.compile(r"ld\+json", re.IGNORECASE)):
        raw = (script.string or script.get_text() or "").strip()
        raw = re.sub(r"^<!--|-->$", "", raw).strip()
        raw = re.sub(r"^//<!\[CDATA\[|//\]\]>$", "", raw).strip()
        if not raw:
            continue
        try:
            data = json.loads(raw, strict=False)
        except ValueError:
            continue
        _walk(data, postings, urls)
    return postings, unique(urls)


def extract_job_postings(markup: str) -> list[dict[str, Any]]:
    return extract_ld(markup)[0]


def _text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return _html.unescape(value).strip()
    if isinstance(value, dict):
        return _text(value.get("name"))
    return None


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def posting_places(p: dict[str, Any]) -> tuple[list[str], list[str]]:
    """(locations, ISO2 countries) from jobLocation (+ applicantLocationRequirements for remote jobs)."""
    locations: list[str] = []
    countries: list[str] = []
    for loc in _as_list(p.get("jobLocation")):
        if isinstance(loc, str):
            if loc.strip():
                locations.append(loc.strip())
            continue
        if not isinstance(loc, dict):
            continue
        addr = loc.get("address", loc)
        if isinstance(addr, str):
            if addr.strip():
                locations.append(addr.strip())
            continue
        if not isinstance(addr, dict):
            name = _text(loc.get("name"))
            if name:
                locations.append(name)
            continue
        country = _text(addr.get("addressCountry"))
        parts = [_text(addr.get("addressLocality")), _text(addr.get("addressRegion")), country]
        place = ", ".join(x for i, x in enumerate(parts) if x and x not in parts[:i])
        if place:
            locations.append(place)
        elif _text(loc.get("name")):
            locations.append(_text(loc.get("name")) or "")
        iso = country_to_iso2(country)
        if iso:
            countries.append(iso)
    for req in _as_list(p.get("applicantLocationRequirements")):
        name = _text(req)
        if not name:
            continue
        iso = country_to_iso2(name)
        if iso:
            countries.append(iso)
        if not locations:
            locations.append(name)
    return unique(locations), unique(countries)


def posting_workplace(p: dict[str, Any]) -> str | None:
    kinds = [str(x).upper() for x in _as_list(p.get("jobLocationType"))]
    return "remote" if "TELECOMMUTE" in kinds else None


def posting_employment(p: dict[str, Any]) -> str | None:
    for v in _as_list(p.get("employmentType")):
        if isinstance(v, str):
            mapped = normalise_employment(v)
            if mapped:
                return mapped
    return None


def posting_posted_at(p: dict[str, Any]) -> datetime | None:
    """The posting's own datePosted; an unparsable value is treated as absent (it is optional, schema.org dates vary)."""
    value = p.get("datePosted")
    if not isinstance(value, str):
        return None
    try:
        return parse_iso(value.strip())
    except ParseError:
        return None


def posting_description(p: dict[str, Any]) -> str | None:
    raw = p.get("description")
    if not isinstance(raw, str) or not raw.strip():
        return None
    text = html_to_text(raw)
    return text or None


def posting_to_details(p: dict[str, Any], url: str) -> JobDetails:
    description = posting_description(p)
    if not description:
        raise ParseError("JobPosting has no description", url=url)
    locations, countries = posting_places(p)
    return JobDetails(
        description=description,
        posted_at=posting_posted_at(p),
        locations=locations or None,
        countries=countries or None,
        employment_type=posting_employment(p),
        workplace=posting_workplace(p),
        extra={"delayed_source": True},
    )


# ---------------------------------------------------------------- URLs

def job_id_for_url(url: str) -> str:
    """Stable id from the page URL: host (no www), path without trailing slash, query minus tracking parameters."""
    p = urlparse(url)
    host = (p.hostname or "").lower().removeprefix("www.")
    query = sorted((k, v) for k, v in parse_qsl(p.query) if not (k.lower().startswith(_TRACKING_PREFIX) or k.lower() in _TRACKING_EXACT))
    norm = f"{host}{p.path.rstrip('/')}?{'&'.join(f'{k}={v}' for k, v in query)}"
    return "u" + hashlib.sha1(norm.encode()).hexdigest()[:16]


def _same_site(a: str, b: str) -> bool:
    def key(host: str) -> str:
        return ".".join(host.lower().removeprefix("www.").split(".")[-2:])
    return key(a) == key(b)


def looks_like_job_url(url: str, pattern: re.Pattern[str] | None = None) -> bool:
    if pattern is not None:
        return bool(pattern.search(url))
    segs = [s.lower() for s in urlparse(url).path.split("/") if s]
    if not any(seg in _JOB_WORDS for seg in segs[:-1]):
        return False
    last = segs[-1]
    return last not in _LISTING_WORDS and (not last.isdigit() or len(last) > 4)


def _start_url(source: Source) -> str:
    raw = (source.ats_id or source.careers_url or "").strip()
    if not raw:
        raise ValueError("generic source needs an ats_id or careers_url")
    return raw if "://" in raw else f"https://{raw}"


def _origin(url: str) -> str:
    p = urlparse(url)
    return f"{p.scheme}://{p.netloc}"


# ---------------------------------------------------------------- sitemaps

def _xml_bytes(content: bytes) -> bytes | None:
    """Decompressed sitemap bytes; None when not a sitemap. Raises ParseError when over the size limit."""
    if content[:2] == b"\x1f\x8b":
        try:
            content = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(content, MAX_XML_BYTES + 1)
        except zlib.error:
            return None
    if len(content) > MAX_XML_BYTES:
        raise ParseError("sitemap is larger than the size limit")
    return content if (b"<urlset" in content or b"<sitemapindex" in content) else None


_BLOCK = re.compile(r"<(url|sitemap)\b[^>]*>(.*?)</\1>", re.DOTALL)
_LOC = re.compile(r"<loc\b[^>]*>(.*?)</loc>", re.DOTALL)  # not image:loc and the like
_LASTMOD = re.compile(r"<lastmod\b[^>]*>(.*?)</lastmod>", re.DOTALL)
_CDATA = re.compile(r"^<!\[CDATA\[(.*)\]\]>$", re.DOTALL)


def _xml_text(raw: str) -> str:
    raw = raw.strip()
    m = _CDATA.match(raw)
    return (m.group(1) if m else _html.unescape(raw)).strip()


def _parse_sitemap(data: bytes, keep: Callable[[str], bool] | None) -> tuple[bool, list[tuple[str, str | None]]]:
    """(is_index, [(loc, lastmod)]) by streaming regex (no DOM, so big files stay cheap); runs in a worker thread.
    For a urlset only locs accepted by `keep` are returned, so unrelated pages never become objects."""
    text = data.decode("utf-8", errors="replace")
    is_index = "<sitemapindex" in text[:4096]
    out: list[tuple[str, str | None]] = []
    for m in _BLOCK.finditer(text):
        lm_m = _LOC.search(m.group(2))
        loc = _xml_text(lm_m.group(1)) if lm_m else ""
        if not loc or (not is_index and keep is not None and not keep(loc)):
            continue
        lmm = _LASTMOD.search(m.group(2))
        lastmod = _xml_text(lmm.group(1)) if lmm else ""
        out.append((loc, lastmod or None))
    return is_index, out


def _lastmod(raw: str | None) -> datetime | None:
    try:
        return parse_iso(raw)
    except ParseError:
        return None


async def _sitemap_candidates(
    fetcher: Fetcher, source: Source, start: str, pattern: re.Pattern[str] | None
) -> tuple[list[_Cand], int, bool]:
    """Job-looking page URLs (with lastmod) from the site's sitemaps, the number of requests made, and whether the
    crawl was truncated (sitemap/candidate/depth caps hit, a sitemap skipped, or a sitemap failed to load)."""
    requests = 0
    truncated = False
    explicit = source.params.get("sitemap_urls")
    queue: list[tuple[str, int]]
    if isinstance(explicit, list) and explicit:
        queue = [(str(u), 0) for u in explicit]
    else:
        origin = _origin(start)
        resp = await fetcher.get(f"{origin}/robots.txt")
        requests += 1
        listed = unique(_SITEMAP_LINE.findall(resp.text)) if resp.status == 200 else []
        queue = [(u, 0) for u in listed] or [(f"{origin}/sitemap.xml", 0)]
    host = urlparse(start).hostname or ""

    def keep(loc: str) -> bool:
        return (
            loc.startswith(("http://", "https://"))
            and _same_site(urlparse(loc).hostname or "", host)
            and looks_like_job_url(loc, pattern)
        )

    visited: set[str] = set()
    found: dict[str, _Cand] = {}
    fetched = 0
    capped = False
    while queue and fetched < MAX_SITEMAPS and not capped:
        url, depth = queue.pop(0)
        if url in visited:
            continue
        visited.add(url)
        resp = await fetcher.get(url)
        requests += 1
        fetched += 1
        if resp.status != 200:
            if resp.status not in (404, 410):
                truncated = True
            continue
        try:
            data = _xml_bytes(resp.content)
        except ParseError:
            truncated = True  # oversize: skip this sitemap, the others may still do
            continue
        if data is None:
            continue
        is_index, entries = await asyncio.to_thread(_parse_sitemap, data, keep)
        if is_index:
            if depth >= MAX_DEPTH:
                truncated = True
                continue
            # judge the child by its path: on a careers./jobs. host every URL would match through the hostname
            children = [u for u, _ in entries if u not in visited]
            jobish = [u for u in children if _SITEMAP_JOBISH.search(urlparse(u).path)]
            queue.extend((u, depth + 1) for u in (jobish or children))
            continue
        for loc, lm in entries:
            if loc in found:
                continue
            if len(found) >= MAX_CANDIDATES:
                truncated = capped = True
                break
            found[loc] = _Cand(loc, _lastmod(lm), lm)
    if any(u not in visited for u, _ in queue):
        truncated = True
    return list(found.values()), requests, truncated


def _newest_first(cands: list[_Cand]) -> list[_Cand]:
    floor = datetime.min.replace(tzinfo=UTC)

    def key(c: _Cand) -> tuple[datetime, bool]:
        last = urlparse(c.url).path.rstrip("/").rsplit("/", 1)[-1]
        return c.lastmod or floor, any(ch.isdigit() for ch in last)
    return sorted(cands, key=key, reverse=True)


# ---------------------------------------------------------------- listings

def listing_from_posting(p: dict[str, Any], url: str, lastmod_raw: str | None = None, job_id: str | None = None) -> JobListing:
    title = _text(p.get("title")) or _text(p.get("name"))
    if not title:
        raise ParseError("JobPosting has no title", url=url)
    locations, countries = posting_places(p)
    extra: dict[str, Any] = {"delayed_source": True}
    if lastmod_raw:
        extra["sitemap_lastmod"] = lastmod_raw
    ident = p.get("identifier")
    ident = ident.get("value") if isinstance(ident, dict) else ident
    if isinstance(ident, (str, int)) and str(ident).strip():
        extra["identifier"] = str(ident).strip()
    return JobListing(
        job_id=job_id or job_id_for_url(url),
        title=title,
        url=url,
        locations=locations,
        countries=countries,
        posted_at=posting_posted_at(p),
        employment_type=posting_employment(p),
        workplace=posting_workplace(p),
        department=_text(p.get("occupationalCategory")) or _text(p.get("department")),
        description=posting_description(p),
        extra=extra,
    )


@register
class GenericAdapter(Adapter):
    family = "generic"
    whole_list = False
    newest_first = True          # by sitemap <lastmod> when the sitemap has it
    has_posted_date = True       # JSON-LD datePosted when the page states one
    description_in_list = True   # JSON-LD carries the description; listings without one fall back to get_details

    @classmethod
    def detect(cls, url: str) -> str | None:
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        scan = await self._scan(fetcher, source, is_seen, MAX_FETCH)
        return ListResult(jobs=scan.jobs, complete=scan.complete, total_reported=scan.total, requests_made=scan.requests)

    async def _scan(self, fetcher: Fetcher, source: Source, is_seen: Callable[[str], bool], max_fetch: int) -> _Scan:
        start = _start_url(source)
        raw_pattern = source.params.get("job_url_pattern")
        pattern = re.compile(raw_pattern) if isinstance(raw_pattern, str) and raw_pattern else None
        cands, requests, truncated = await _sitemap_candidates(fetcher, source, start, pattern)
        jobs: list[JobListing] = []
        paginated = False
        if cands:
            total: int | None = len(cands)
        else:
            page_url = source.careers_url or start
            resp = await fetcher.get(page_url)
            requests += 1
            if resp.status != 200:
                raise FetchError(f"generic careers page: HTTP {resp.status}", url=resp.url, status=resp.status)
            postings, item_urls = extract_ld(resp.text)
            for p in postings:
                link = p.get("url")
                if isinstance(link, str) and link:
                    jobs.append(listing_from_posting(p, urljoin(page_url, link)))
                else:  # no per-job URL: identify by title + location on the careers page
                    key = job_id_for_url(page_url) + (_text(p.get("title")) or "") + "|".join(posting_places(p)[0])
                    jobs.append(listing_from_posting(p, page_url, job_id="p" + hashlib.sha1(key.encode()).hexdigest()[:16]))
            host = urlparse(page_url).hostname or ""
            cands = [_Cand(u, None, None) for u in (urljoin(page_url, i) for i in item_urls) if _same_site(urlparse(u).hostname or "", host)]
            if not jobs and not cands:
                raise ParseError(NO_JOBS, url=page_url)
            total = len(jobs) + len(cands)
            paginated = bool(_NEXT_PAGE.search(resp.text))

        unseen: list[_Cand] = []
        cached: list[JobListing] = []
        skipped_seen = 0
        cache_skipped = 0
        now = time.monotonic()
        for c in _newest_first(cands):
            if is_seen(job_id_for_url(c.url)):
                skipped_seen += 1
                continue
            if c.url in _NOT_JOB and _NOT_JOB[c.url] == c.lastmod_raw:
                cache_skipped += 1
                continue
            hit = _FETCHED.get(c.url)
            if hit is not None and hit[0] == c.lastmod_raw and now - hit[1] < _FETCHED_TTL:
                cached.append(hit[2])  # fetched by an earlier call of a wide sweep: no new request, still listed
            else:
                unseen.append(c)
        jobs.extend(cached)
        batch = unseen[:max_fetch]
        fetched = 0
        failed = 0
        last_error: Exception | None = None
        for c in batch:
            fetched += 1
            try:
                resp = await fetcher.get(c.url)
                requests += 1
                if resp.status in (404, 410):
                    _remember_not_job(c)
                    continue
                if resp.status != 200:
                    raise FetchError(f"generic job page: HTTP {resp.status}", url=resp.url, status=resp.status)
                postings = extract_job_postings(resp.text)
                if not postings:
                    _remember_not_job(c)
                    continue
                listing = listing_from_posting(postings[0], c.url, c.lastmod_raw)
            except RobotsDisallowedError as e:  # this page only; permanent, so do not retry it every cycle
                failed += 1
                last_error = e
                _remember_not_job(c)
                continue
            except (BlockedError, RateLimitedError):
                raise
            except ParseError as e:  # e.g. JobPosting without a title: skip the page, keep the rest
                failed += 1
                last_error = e
                _remember_not_job(c)
                continue
            except FetchError as e:  # transient or per-page: skip it, the listing is then incomplete
                failed += 1
                last_error = e
                continue
            jobs.append(listing)
            _remember_fetched(c, listing)
        if last_error is not None and failed == fetched and not jobs and skipped_seen == 0:
            raise last_error
        if not jobs and skipped_seen == 0 and (fetched or cache_skipped):
            raise ParseError(NO_JOBS, url=start)
        complete = skipped_seen == 0 and len(batch) == len(unseen) and failed == 0 and not paginated and not truncated
        return _Scan(jobs=jobs, complete=complete, total=total, requests=requests)

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        if listing.description:
            return JobDetails(description=listing.description, extra={"delayed_source": True})
        resp = await fetcher.get(listing.url)
        if resp.status != 200:
            raise FetchError(f"generic job page: HTTP {resp.status}", url=resp.url, status=resp.status)
        postings = extract_job_postings(resp.text)
        if not postings:
            raise ParseError("page has no JobPosting structured data", url=resp.url)
        return posting_to_details(postings[0], resp.url)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        try:
            scan = await self._scan(fetcher, source, lambda _id: False, 5)
        except ParseError as e:
            return ProbeResult(ok=False, reason=e.reason)
        except FetchError as e:
            return ProbeResult(ok=False, reason=e.reason)
        if not scan.jobs:
            return ProbeResult(ok=False, reason=NO_JOBS, job_count=0)
        count = scan.total if scan.total is not None else len(scan.jobs)
        return ProbeResult(
            ok=True,
            job_count=count,
            sample_titles=[j.title for j in scan.jobs[:5]],
            evidence=f"{count} job page URLs found; JobPosting structured data read from {len(scan.jobs)} sampled pages",
        )


def _remember_not_job(c: _Cand) -> None:
    if len(_NOT_JOB) >= _NOT_JOB_MAX:
        _NOT_JOB.clear()
    _NOT_JOB[c.url] = c.lastmod_raw


def _remember_fetched(c: _Cand, listing: JobListing) -> None:
    if len(_FETCHED) >= _FETCHED_MAX:
        for key in list(_FETCHED)[: _FETCHED_MAX // 10]:
            del _FETCHED[key]
    _FETCHED[c.url] = (c.lastmod_raw, time.monotonic(), listing)
