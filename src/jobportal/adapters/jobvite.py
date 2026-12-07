"""Jobvite hosted career sites (HTML): jobs.jobvite.com/<company>/jobs lists every open job on one page.

ats_id is the path of the hosted site, normally just the company slug ("internetbrands"); a few customers live under
"careers/<slug>" and that two-part form is kept as the ats_id then.

Read live on internetbrands, 2026-12-07 (robots.txt of jobs.jobvite.com is a 404, so nothing is disallowed):
  * List page: <body class="... jv-page-jobs ...">, jobs grouped by category: <h3 class="h2">Department</h3> followed by
    <table class="jv-job-list"> rows <td class="jv-job-list-name"><a href="/<company>/job/<id>">Title</a></td> and
    <td class="jv-job-list-location">text</td> (a multi-location job shows "N Locations" instead of a place).
    No dates in the list.
  * Posting page /<company>/job/<id>: one <script type="application/ld+json"> JobPosting with datePosted (a date),
    employmentType, jobLocation (list of Place/PostalAddress with country NAMES), description (HTML) and identifier.
Not verified: customers that use a custom domain in front of Jobvite are not covered (they would need their own ats_id
resolution); the "careers/<slug>" form is known only from a search result, not read.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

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
    country_from_location,
    country_to_iso2,
    html_to_text,
    normalise_employment,
    parse_iso,
    unique,
)
from .base import Adapter

_HOST = "jobs.jobvite.com"
_NOT_COMPANIES = {"job", "jobs", "robots.txt", "favicon.ico", "sitemap.xml", "api", "static"}


def _site(ats_id: str) -> str:
    path = "/".join(quote(s, safe="") for s in ats_id.strip("/").split("/"))
    return f"https://{_HOST}/{path}"


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"jobvite {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _soup(resp: HttpResponse) -> BeautifulSoup:
    return BeautifulSoup(resp.text, "lxml")


def _is_list_page(soup: BeautifulSoup) -> bool:
    body = soup.body
    classes = body.get("class") if isinstance(body, Tag) else None
    return isinstance(classes, list) and "jv-page-jobs" in classes


def _parse_list(soup: BeautifulSoup, url: str) -> list[JobListing]:
    if not _is_list_page(soup):
        raise ParseError("page is not a Jobvite job list (no jv-page-jobs body class)", url=url)
    out: dict[str, JobListing] = {}
    for table in soup.select("table.jv-job-list"):
        heading = table.find_previous_sibling(["h2", "h3", "h4"])
        department = clean_text(heading.get_text(" ")) if isinstance(heading, Tag) else None
        if department == "Open Positions":
            department = None
        for row in table.select("tr"):
            a = row.select_one("td.jv-job-list-name a[href]")
            if not isinstance(a, Tag):
                continue  # header row
            href = str(a["href"])
            job_id = urlparse(href).path.rstrip("/").rsplit("/", 1)[-1]
            title = clean_text(a.get_text(" "))
            if not job_id or not title:
                raise ParseError(f"job row without id or title: {href!r}", url=url)
            if job_id in out:
                continue
            loc_cell = row.select_one("td.jv-job-list-location")
            loc = clean_text(loc_cell.get_text(" ")) if isinstance(loc_cell, Tag) else ""
            multi = bool(loc) and loc.lower().rstrip("s").rsplit(" ", 1)[-1] == "location" and loc.split(" ", 1)[0].isdigit()
            iso = country_from_location(loc) if loc and not multi else None
            out[job_id] = JobListing(
                job_id=job_id,
                title=title,
                url=urljoin(url, href),
                locations=[loc] if loc and not multi else [],
                countries=[iso] if iso else [],
                department=department or None,
                extra={"locations_text": loc} if multi else {},
            )
    return list(out.values())


def _jsonld_posting(soup: BeautifulSoup, url: str) -> dict[str, Any]:
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "", strict=False)
        except ValueError as e:
            raise ParseError("invalid JSON-LD on posting page", url=url) from e
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    raise ParseError("posting page has no JobPosting JSON-LD", url=url)


@register
class JobviteAdapter(Adapter):
    family = "jobvite"
    whole_list = True
    newest_first = False
    has_posted_date = True  # on the posting page (details), not in the list
    description_in_list = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        if (p.hostname or "").lower() != _HOST:
            return None
        parts = [s for s in p.path.split("/") if s]
        if not parts:
            return None
        if parts[0].lower() == "careers":
            return f"careers/{parts[1]}" if len(parts) >= 2 and parts[1].lower() not in _NOT_COMPANIES else None
        return None if parts[0].lower() in _NOT_COMPANIES else parts[0]

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        resp = await fetcher.get(f"{_site(source.ats_id)}/jobs")
        _check_status(resp, "list")
        jobs = _parse_list(_soup(resp), resp.url)
        return ListResult(jobs=jobs, total_reported=len(jobs), requests_made=1)

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(listing.url)
        _check_status(resp, "details")
        data = _jsonld_posting(_soup(resp), resp.url)
        raw = data.get("description")
        if not isinstance(raw, str) or not raw.strip():
            raise ParseError("JobPosting has no description", url=resp.url)
        places = data.get("jobLocation")
        locations: list[str] = []
        countries: list[str] = []
        for place in places if isinstance(places, list) else [places]:
            addr = place.get("address") if isinstance(place, dict) else None
            if not isinstance(addr, dict):
                continue
            city, region, country = (addr.get(k) for k in ("addressLocality", "addressRegion", "addressCountry"))
            text = ", ".join(x.strip() for x in (city, region, country) if isinstance(x, str) and x.strip())
            if text:
                locations.append(text)
            iso = country_to_iso2(country) if isinstance(country, str) else None
            if iso:
                countries.append(iso)
        emp = data.get("employmentType")
        if isinstance(emp, list):
            emp = emp[0] if emp else None
        industry = data.get("industry")
        return JobDetails(
            description=html_to_text(raw),
            posted_at=parse_iso(data.get("datePosted")),
            locations=unique(locations) or None,
            countries=unique(countries) or None,
            employment_type=normalise_employment(emp) if isinstance(emp, str) else None,
            extra={"industry": industry} if isinstance(industry, str) and industry else {},
        )

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        resp = await fetcher.get(f"{_site(source.ats_id)}/jobs")
        if resp.status in (404, 410):
            return ProbeResult(ok=False, reason=f"site not found (HTTP {resp.status})")
        try:
            _check_status(resp, "probe")
            jobs = _parse_list(_soup(resp), resp.url)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        name = _soup(resp).title
        board = clean_text(name.get_text()) if isinstance(name, Tag) else None
        if not jobs:
            return ProbeResult(ok=False, reason="site has no open jobs", job_count=0, board_name=board)
        return ProbeResult(ok=True, job_count=len(jobs), sample_titles=[j.title for j in jobs[:5]], board_name=board,
                           evidence=f"jobs.jobvite.com/{source.ats_id}: {len(jobs)} jobs")
