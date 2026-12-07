"""SmartRecruiters hosted career sites (HTML). The api.smartrecruiters.com API is NOT used: its robots.txt says
"Disallow: /" for everyone except LinkedInBot (checked 2026-12-07).

ats_id is the company identifier exactly as it appears in the hosted URL, e.g. "Equinox" for
careers.smartrecruiters.com/Equinox (the case is kept; SmartRecruiters accepts either).

How it works (read live on the Equinox site, 2026-12-07):
  * careers.smartrecruiters.com/<Company> is a server-rendered page; the "load more" script of that page calls
    GET /<Company>/api/more?page=N, which answers an HTML fragment of <li class="opening-job"> items. Page 0 holds
    about 50 items, later pages about 25, ids come newest first, and a page past the end is an empty body (200).
    Each item links to the posting on jobs.smartrecruiters.com/<Company>/<numeric id>-<slug> and carries the title and
    a "City, Country" location text. No date in the list.
  * A posting page has schema.org microdata (itemprop title, datePosted, employmentType, jobLocation/address,
    description) plus a <spl-job-location workplaceType="on_site|hybrid|remote"> element. No JSON-LD.
  * Neither careers.* nor jobs.smartrecruiters.com serves a robots.txt (404 / redirect to the home page), so nothing is
    disallowed there; the fetcher's own robots handling still applies and a refusal surfaces as RobotsDisallowedError.
  * An unknown company gets the generic "SmartRecruiters Job Search" shell (HTTP 200, no openings section), which
    probe() reports as not found. list_jobs() cannot tell that from an empty company; the registry runs probe() first.
Not verified: companies that serve a custom front end under their own domain (e.g. Bosch) are not on these pages.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from urllib.parse import quote, urlparse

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
    normalise_workplace,
    parse_iso,
    unique,
)
from .base import Adapter

_HOSTS = ("careers.smartrecruiters.com", "jobs.smartrecruiters.com")
_NOT_COMPANIES = {"oneclick-ui", "api", "static", "search", "jobs", "company", "robots.txt", "favicon.ico", "sitemap.xml"}
_MAX_PAGES = 400  # about 10,000 postings; beyond that the list is reported incomplete


def _base(company: str) -> str:
    return f"https://careers.smartrecruiters.com/{quote(company, safe='')}"


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"smartrecruiters {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _soup(resp: HttpResponse) -> BeautifulSoup:
    return BeautifulSoup(resp.text, "lxml")


def _text(el: Tag | None) -> str:
    return clean_text(el.get_text(" ")) if el else ""


@register
class SmartRecruitersAdapter(Adapter):
    family = "smartrecruiters"
    whole_list = False
    newest_first = True
    has_posted_date = True  # on the posting page (details), not in the list
    description_in_list = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        parts = [s for s in p.path.split("/") if s]
        if host == "api.smartrecruiters.com":  # recognised for registry building only; the API itself is never called
            return parts[2] if len(parts) >= 3 and parts[:2] == ["v1", "companies"] else None
        if host not in _HOSTS or not parts:
            return None
        if parts[0].lower() == "oneclick-ui":
            return parts[2] if len(parts) >= 3 and parts[1].lower() == "company" else None
        return None if parts[0].lower() in _NOT_COMPANIES else parts[0]

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        company = source.ats_id
        jobs: list[JobListing] = []
        ids: set[str] = set()
        complete, requests = True, 0
        for page in range(_MAX_PAGES):
            resp = await fetcher.get(f"{_base(company)}/api/more?page={page}")
            requests += 1
            _check_status(resp, "list")
            if not resp.text.strip():
                break  # past the last page
            items = _parse_items(resp.text, company, resp.url)
            for job in items:
                if job.job_id not in ids:
                    ids.add(job.job_id)
                    jobs.append(job)
            if all(is_seen(j.job_id) for j in items):
                complete = False  # newest first: everything older is already known
                break
        else:
            complete = False
        return ListResult(jobs=jobs, complete=complete, requests_made=requests)

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(listing.url)
        _check_status(resp, "details")
        return _parse_details(_soup(resp), resp.url)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        resp = await fetcher.get(_base(source.ats_id))
        if resp.status == 404:
            return ProbeResult(ok=False, reason="company not found")
        try:
            _check_status(resp, "probe")
        except FetchError as e:
            return ProbeResult(ok=False, reason=e.reason)
        soup = _soup(resp)
        if soup.find(id="st-openings") is None:
            return ProbeResult(ok=False, reason="no SmartRecruiters career site for this identifier (generic search shell)")
        meta = soup.find("meta", attrs={"property": "og:site_name"})
        name = meta.get("content") if isinstance(meta, Tag) and isinstance(meta.get("content"), str) else None
        titles = [_text(h) for h in soup.select("li.opening-job h4.job-title")[:5]]
        groups = soup.select("section.opening[data-qty]")
        try:
            count = sum(int(g["data-qty"]) for g in groups) if groups else len(soup.select("li.opening-job"))
        except ValueError as e:
            raise ParseError("non-numeric data-qty on an openings group", url=resp.url) from e
        if count == 0:
            return ProbeResult(ok=False, reason="career site has no open postings", job_count=0, board_name=name)
        return ProbeResult(ok=True, job_count=count, sample_titles=titles, board_name=name,
                           evidence=f"careers.smartrecruiters.com/{source.ats_id}: {count} postings")


def _parse_items(fragment: str, company: str, url: str) -> list[JobListing]:
    soup = BeautifulSoup(fragment, "lxml")
    lis = soup.select("li.opening-job")
    if not lis:
        raise ParseError("openings fragment has no li.opening-job items", url=url)
    out: list[JobListing] = []
    for li in lis:
        a = li.find("a", href=True)
        if not isinstance(a, Tag):
            raise ParseError("opening has no link", url=url)
        href = str(a["href"])
        segment = urlparse(href).path.rstrip("/").rsplit("/", 1)[-1]
        job_id = segment.split("-", 1)[0]
        title = _text(a.select_one(".job-title"))
        if not job_id or not title:
            raise ParseError(f"opening without id or title: {href!r}", url=url)
        loc = _text(a.select_one(".job-desc"))
        iso = country_from_location(loc) if loc else None
        out.append(JobListing(
            job_id=job_id,
            title=title,
            url=href if href.startswith("http") else f"https://jobs.smartrecruiters.com{href}",
            locations=[loc] if loc else [],
            countries=[iso] if iso else [],
        ))
    return out


def _parse_details(soup: BeautifulSoup, url: str) -> JobDetails:
    main = soup.find(attrs={"itemtype": re.compile(r"schema\.org/JobPosting$")})
    if not isinstance(main, Tag):
        raise ParseError("posting page has no schema.org JobPosting block", url=url)
    desc = main.find(attrs={"itemprop": "description"})
    if not isinstance(desc, Tag):
        raise ParseError("posting page has no description", url=url)
    description = html_to_text(str(desc))
    if not description:
        raise ParseError("posting description is empty", url=url)

    def meta(scope: Tag, prop: str) -> str:
        el = scope.find("meta", attrs={"itemprop": prop})
        c = el.get("content") if isinstance(el, Tag) else None
        return c.strip() if isinstance(c, str) else ""

    locations: list[str] = []
    countries: list[str] = []
    workplace: str | None = None
    for place in main.find_all(attrs={"itemprop": "jobLocation"}):
        widget = place.find("spl-job-location")
        formatted = str(widget.get("formattedaddress") or "").strip() if isinstance(widget, Tag) else ""
        if isinstance(widget, Tag) and workplace is None:
            workplace = normalise_workplace(str(widget.get("workplacetype") or ""))
        city, region, country = meta(place, "addressLocality"), meta(place, "addressRegion"), meta(place, "addressCountry")
        loc = formatted or ", ".join(x for x in (city, region, country) if x)
        if loc:
            locations.append(loc)
        iso = country_to_iso2(country)
        if iso:
            countries.append(iso)
    emp = main.find(attrs={"itemprop": "employmentType"})
    extra = {}
    industry = meta(main, "industry")
    if industry:
        extra["industry"] = industry
    return JobDetails(
        description=description,
        posted_at=parse_iso(meta(main, "datePosted")),
        locations=unique(locations) or None,
        countries=unique(countries) or None,
        employment_type=normalise_employment(_text(emp)) if isinstance(emp, Tag) else None,
        workplace=workplace,
        extra=extra,
    )
