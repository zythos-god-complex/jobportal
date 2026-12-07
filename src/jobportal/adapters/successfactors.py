"""SAP SuccessFactors Recruiting career sites (the "Career Site Builder" / ex-Jobs2Web sites on a company domain).

ats_id is one of
  "<host>"            Career Site Builder site on its own domain, e.g. "jobs.halliburton.com", "jobs.cargill.com".
  "<host>|<company>"  the hosted career flow, e.g. "career8.successfactors.com|ACME" (URL /career?company=ACME).

Career Site Builder (verified live on jobs.halliburton.com and jobs.cargill.com):
  GET /search/?sortColumn=referencedate&sortDirection=desc&startrow=<offset>  -> HTML, 25 rows per page, newest first
  (the date column header says aria-sort="descending"; consecutive pages continue in order). The "q" keyword parameter
  is never sent: some sites' robots.txt (jobs.sap.com) disallow it. Two page templates exist and both are parsed:
    * table: <tr class="data-row"> with td.colTitle a.jobTitle-link, td.colLocation, td.colDate, optional td.colDepartment;
      total in the text "Results 1 to 25 of 596".
    * tiles:  <li class="job-tile"> with a.jobTitle-link and div[id$="-section-location-value" / "-section-date-value" /
      "-section-department-value"]; total in aria-rowcount on ul#job-tile-list.
  Job link /job/<slug>/<digits>/ ; the number is the job_id. Job page: itemprop microdata (description, datePosted as a Java
  date string "Mon Dec 07 08:00:00 UTC 2026", address meta tags with ISO2 country).
  The date shown is SuccessFactors' "reference date"; SAP documents that it is refreshed periodically (about every 29 days)
  for SEO, so it is the portal's own date but not a guarantee of first publication (extra["posted_is_reference_date"]).

Hosted flow on career<N>.successfactors.com: robots.txt there is "Disallow: /" (observed on career8), so the fetcher raises
RobotsDisallowedError (a BlockedError) on the first request; if a custom domain's robots allows the flow, ParseError is
raised because that HTML was never verified. Sites behind a Cloudflare challenge (jobs.sap.com answered "Just a moment...")
surface as BlockedError from the fetcher.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse

from bs4 import BeautifulSoup
from bs4.element import Tag

from ..errors import FetchError, ParseError
from ..fetch.types import Fetcher, HttpResponse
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
    clean_text,
    country_to_iso2,
    html_to_text,
    parse_iso,
    split_locations,
    unique,
)
from .base import Adapter

MAX_PAGES = 400  # safety cap (25 per page = 10,000 jobs); hitting it makes the result incomplete
_HOSTED = re.compile(r"^(?:career|performancemanager|hcm)\d*\.(?:successfactors\.(?:com|eu)|sapsf\.(?:com|eu|cn))$")
_JOB_PATH = re.compile(r"^/job/[^/]+/(\d{8,})/?$")
_GO_PATH = re.compile(r"^/go/[^/]+/\d{6,}")
_JOB_ID = re.compile(r"/(\d{6,})/?$")
_TOTAL_TEXT = re.compile(r"Results\s+\d[\d,]*\s*(?:to|[-–])\s*\d[\d,]*\s+of\s+(\d[\d,]*)", re.IGNORECASE)
_TOTAL_ROWCOUNT = re.compile(r'aria-rowcount="(\d+)"')
_DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d")
_JAVA_DATE = re.compile(r"^[A-Za-z]{3} ([A-Za-z]{3}) (\d{1,2}) (\d{2}):(\d{2}):(\d{2}) ([A-Za-z]+) (\d{4})$")
_ISO2_PIECE = re.compile(r"^([A-Z]{2})(?:\s+\S.*)?$")


def parse_ats_id(ats_id: str) -> tuple[str, str | None]:
    host, sep, company = ats_id.partition("|")
    if not host or (sep and not company):
        raise ValueError(f"successfactors ats_id must be 'host' or 'host|company', got {ats_id!r}")
    return host, (company or None)


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"successfactors {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _text(node: Tag | None) -> str:
    return clean_text(node.get_text(" ")) if node is not None else ""


def _parse_date(text: str) -> datetime | None:
    s = text.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _country_of(location: str) -> str | None:
    """Rows read 'City, Region, IN, 560103' (table) or 'City, Region, HN Honduras, 21103' (tiles): the third piece
    is the country. Only that position is trusted (a region code like CA must not read as Canada)."""
    parts = [p.strip() for p in location.split(",")]
    if len(parts) < 3:
        return None
    m = _ISO2_PIECE.match(parts[2])
    return country_to_iso2(m.group(1)) if m else None


def _first(row: Tag, *selectors: str) -> Tag | None:
    for sel in selectors:
        node = row.select_one(sel)
        if node is not None:
            return node
    return None


def _row_listing(row: Tag, base_url: str, url: str) -> JobListing:
    a = row.select_one("a.jobTitle-link")
    href = a.get("href") if a is not None else None
    if a is None or not isinstance(href, str) or not href:
        raise ParseError("job row has no title link", url=url)
    path = urlparse(href).path
    m = _JOB_ID.search(unquote(path))
    if not m:
        raise ParseError(f"job link has no numeric id: {href!r}", url=url)
    title = _text(a)
    if not title:
        raise ParseError("job row has an empty title", url=url)
    loc_node = _first(row, "td.colLocation .jobLocation", "td.colLocation", '[id$="-section-location-value"]', ".jobLocation")
    location = _text(loc_node)
    locations = unique(split_locations(location)) if location else []
    countries = unique([c for c in (_country_of(x) for x in locations) if c])
    date_node = _first(row, "td.colDate .jobDate", "td.colDate", '[id$="-section-date-value"]', ".jobDate")
    posted = _parse_date(_text(date_node)) if date_node is not None else None
    dept = _text(_first(row, "td.colDepartment", '[id$="-section-department-value"]')) or None
    extra: dict[str, Any] = {}
    if posted:
        extra["posted_precision"] = "day"
        extra["posted_is_reference_date"] = True
    return JobListing(
        job_id=m.group(1),
        title=title,
        url=urljoin(base_url, path),
        locations=locations,
        countries=countries,
        posted_at=posted,
        department=dept,
        extra=extra,
    )


def _parse_page(html: str, base_url: str, url: str) -> tuple[list[JobListing], int | None]:
    soup = BeautifulSoup(html, "lxml")
    rows = soup.select("tr.data-row") or soup.select("li.job-tile")
    jobs = [_row_listing(r, base_url, url) for r in rows]
    total: int | None = None
    m = _TOTAL_TEXT.search(html)  # raw HTML: on the table template the count sits in an attribute (title="Results 1 to 25 of 596")
    if m:
        total = int(m.group(1).replace(",", ""))
    else:
        m2 = _TOTAL_ROWCOUNT.search(html)
        if m2:
            total = int(m2.group(1))
    return jobs, total


async def _hosted_flow(fetcher: Fetcher, host: str, company: str) -> None:
    """The hosted /career?company=... flow. The request itself lets the fetcher enforce robots.txt / challenge detection
    (career<N>.successfactors.com disallows everything); if it is allowed, the HTML is not one we have verified."""
    resp = await fetcher.get(f"https://{host}/career", params={"company": company, "career_ns": "job_listing_summary"})
    raise ParseError(
        f"hosted SuccessFactors career flow (HTTP {resp.status}) is not supported: its list HTML was never verified",
        url=resp.url,
    )


@register
class SuccessFactorsAdapter(Adapter):
    family = "successfactors"
    whole_list = False
    newest_first = True
    has_posted_date = True
    description_in_list = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        if not host:
            return None
        query = {k.lower(): v for k, v in parse_qs(p.query).items()}
        company = (query.get("company") or query.get("career_company") or [""])[0]
        if _HOSTED.match(host):
            return f"{host}|{company}" if company else None
        if "career_job_req_id" in query and company:
            return f"{host}|{company}"
        if host.endswith(".successfactors.com") or host.endswith(".successfactors.eu") or host.endswith(".sapsf.com"):
            return None  # asset / API hosts (rmkcdn, api*, ...) are not a career site
        if _JOB_PATH.match(p.path) or _GO_PATH.match(p.path):
            return host
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        host, company = parse_ats_id(source.ats_id)
        if company:
            await _hosted_flow(fetcher, host, company)
        base_url = f"https://{host}/search/"
        jobs: list[JobListing] = []
        seen_ids: set[str] = set()
        ordered = True
        last_date: datetime | None = None
        start, requests = 0, 0
        total: int | None = None
        for _ in range(MAX_PAGES):
            resp = await fetcher.get(base_url, params={"sortColumn": "referencedate", "sortDirection": "desc", "startrow": start})
            requests += 1
            _check_status(resp, "list")
            page, page_total = _parse_page(resp.text, resp.url, resp.url)
            if page_total is not None:
                total = page_total
            if not page:
                if start == 0 and total != 0:
                    raise ParseError("search page has no job rows (layout changed, or an unexpected page)", url=resp.url)
                # An empty later page is the end only if the reported total is reached (or none was reported).
                done = total is None or start >= total or len(seen_ids) >= total
                return ListResult(jobs=jobs, complete=done, total_reported=total, requests_made=requests)
            new = 0
            for job in page:
                if ordered and job.posted_at:
                    if last_date and job.posted_at > last_date:
                        ordered = False  # not date-descending after all: never stop early
                    last_date = job.posted_at
                if job.job_id not in seen_ids:
                    seen_ids.add(job.job_id)
                    jobs.append(job)
                    new += 1
            start += len(page)
            if total is not None and (start >= total or len(seen_ids) >= total):
                return ListResult(jobs=jobs, complete=True, total_reported=total, requests_made=requests)
            if new == 0:
                # Page added nothing new (clamped/ignored startrow): the list is not provably complete.
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if ordered and all(is_seen(j.job_id) for j in page):
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
        return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        host, company = parse_ats_id(source.ats_id)
        try:
            if company:
                await _hosted_flow(fetcher, host, company)
            resp = await fetcher.get(f"https://{host}/search/", params={"sortColumn": "referencedate", "sortDirection": "desc", "startrow": 0})
            _check_status(resp, "probe")
            page, total = _parse_page(resp.text, resp.url, resp.url)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if not page:
            return ProbeResult(ok=False, reason="search page lists no jobs", job_count=total)
        count = total if total is not None else len(page)
        return ProbeResult(ok=True, job_count=count, sample_titles=[j.title for j in page[:5]], evidence=f"{host}: {count} postings")

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(listing.url)
        _check_status(resp, "details")
        return _details(resp.text, resp.url)


def _meta(soup: BeautifulSoup, prop: str) -> list[str]:
    out = []
    for m in soup.find_all("meta", attrs={"itemprop": prop}):
        v = m.get("content")
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
    return out


def _java_date(value: str) -> datetime | None:
    """'Mon Dec 07 08:00:00 UTC 2026' (java.util.Date.toString) -> UTC datetime. A zone other than UTC/GMT is not
    guessed: only the calendar date is kept (00:00 UTC)."""
    m = _JAVA_DATE.match(value.strip())
    if not m:
        return parse_iso(value) if re.match(r"^\d{4}-\d{2}-\d{2}", value.strip()) else None
    mon, day, hh, mm, ss, zone, year = m.groups()
    try:
        dt = datetime.strptime(f"{mon} {day} {year} {hh}:{mm}:{ss}", "%b %d %Y %H:%M:%S")
    except ValueError:
        return None
    if zone.upper() in ("UTC", "GMT", "Z"):
        return dt.replace(tzinfo=UTC)
    return dt.replace(hour=0, minute=0, second=0, tzinfo=UTC)


def _details(page: str, url: str) -> JobDetails:
    soup = BeautifulSoup(page, "lxml")
    node = soup.select_one('[itemprop="description"]') or soup.select_one(".jobdescription")
    description = html_to_text(node.decode_contents()) if node is not None else ""
    if not description:
        raise ParseError("job page has no description", url=url)
    dates = _meta(soup, "datePosted")
    posted = _java_date(dates[0]) if dates else None
    localities, regions, countries = _meta(soup, "addressLocality"), _meta(soup, "addressRegion"), _meta(soup, "addressCountry")
    locations: list[str] = []
    for i, city in enumerate(localities):
        region = regions[i] if i < len(regions) else ""
        locations.append(", ".join(x for x in (city, region) if x))
    iso = unique([c for c in (country_to_iso2(x) for x in countries) if c])
    return JobDetails(
        description=description,
        posted_at=posted,
        locations=unique(locations) or None,
        countries=iso or None,
    )
