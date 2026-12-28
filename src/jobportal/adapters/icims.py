"""iCIMS: two public front-ends, selected by the ats_id prefix.

ats_id formats
  "classic:<host>"  classic portal, e.g. "classic:careers-patternenergy.icims.com" (a bare "<host>" means classic).
  "jibe:<host>"     iCIMS "Career Site" (Jibe platform), e.g. "jibe:careers.icims.com"; the host may also be a company
                    domain that serves /api/jobs. "jibe:<host>/<path>" when the job pages are not under /careers-home:
                    "jibe:jobs.acme.com/main" for /main/jobs/<n>, "jibe:jobs.acme.com/." for /jobs/<n>.

Classic portal (verified live on careers-patternenergy.icims.com): server-rendered HTML.
  GET /jobs/search?ss=1&in_iframe=1&pr=<page, 0-based>&schemaId=$T{Job}.$T{JobPost}.$F{PostedDateTime}&o=A
  The schemaId/o pair is the portal's own "Posted Date (Descending)" sort option; it works statelessly (no cookie) and gives
  newest first across pages (20 cards per page; "Page 1 of 3" in the header). The page's sort <select> lists the real option
  values; if the default pair does not produce descending dates the adapter retries once with the values the page offers, and
  if the list still is not date-descending it scans every page and never stops early.
  Card: li.iCIMS_JobCardItem with a.iCIMS_Anchor (/jobs/<id>/<slug>/job), div.header.left (locations, "US-TX-Houston | ..."),
  div.header.right span[title="12/3/2026 1:01 PM"] (day precision, month/day/year), optional dl.iCIMS_JobHeaderGroup pairs.
  Job page: JSON-LD JobPosting (description HTML, datePosted ISO, jobLocation[], employmentType).

Jibe career site (verified live on careers.icims.com): JSON.
  GET /api/jobs?page=<1-based>&limit=20&sortBy=posted_date&descending=true -> {"jobs": [{"data": {...}}], "totalCount": N}
  data has slug (= job_id, = req_id), title, description / responsibilities / qualifications (the full text, so listings
  carry the description), posted_date, employment_type (FULL_TIME), tags2 ("Remote", "Hybrid (Remote / On Site)", free text per
  customer), city/state/country/full_location/location_name. A job may appear once per language; duplicates are dropped.
  Job URL https://<host>/careers-home/jobs/<slug> (the page's own canonical link).
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlparse, urljoin

from bs4 import BeautifulSoup
from bs4.element import Tag

from ..errors import BlockedError, FetchError, ParseError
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
    expect,
    html_to_text,
    load_json,
    normalise_employment,
    parse_iso,
    require,
    split_locations,
    unique,
)
from .base import Adapter

MAX_PAGES = 300
JIBE_PAGE_SIZE = 100       # more is refused (HTTP 422); the sites ask for five seconds between two pages
_SORT_SCHEMA = "$T{Job}.$T{JobPost}.$F{PostedDateTime}"
_SORT_ORDER = "A"
_NON_PORTAL_HOSTS = {"www.icims.com", "icims.com", "community.icims.com", "help.icims.com", "developer.icims.com", "app.icims.com"}
_JOB_HREF = re.compile(r"/jobs/(\d+)/")
_PAGE_OF = re.compile(r"Page\s+\d+\s+of\s+(\d+)", re.IGNORECASE)
_US_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")
_SORT_OPTION = re.compile(r'<option value="([^"]*)" orderby="(\w)"\s*>\s*Posted Date\s*<span[^>]*>\(Descending\)', re.IGNORECASE)
_ISO_OFFSET = re.compile(r"([+-]\d{2})(\d{2})$")


def parse_ats_id(ats_id: str) -> tuple[str, str]:
    """-> (flavor, host); flavor is 'classic' or 'jibe'."""
    flavor, sep, host = ats_id.partition(":")
    if not sep:
        flavor, host = "classic", ats_id
    if flavor not in ("classic", "jibe") or not host or ("/" in host and flavor != "jibe"):
        raise ValueError(f"icims ats_id must be 'classic:host', 'jibe:host' or 'jibe:host/path', got {ats_id!r}")
    return flavor, host


def _jibe_site(site: str) -> tuple[str, str]:
    """-> (host, first part of the job pages' path). "careers.acme.com" shows its jobs under /careers-home/jobs/<n>;
    a site that uses another path says so in the ats_id: "jibe:jobs.acme.com/main" for /main/jobs/<n>, and
    "jibe:jobs.acme.com/." for /jobs/<n>."""
    host, _, path = site.partition("/")
    path = path.strip("/") or "careers-home"
    return host, "" if path == "." else f"/{path}"


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"icims {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _country_of(location: str) -> str | None:
    """'US-TX-Houston' -> US (2-letter first piece only with 3+ pieces; 'CA-Toronto' could be California)."""
    parts = [p.strip() for p in location.split("-")]
    first = parts[0]
    if len(first) == 2:
        return country_to_iso2(first) if len(parts) >= 3 else None
    return country_to_iso2(first) if len(parts) >= 2 else None


# ---------------------------------------------------------------- classic portal

def _classic_date(text: str) -> datetime | None:
    m = _US_DATE.search(text)
    if not m:
        return None
    a, b, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    month, day = (b, a) if a > 12 else (a, b)  # month/day/year unless the first number cannot be a month
    try:
        return datetime(year, month, day, tzinfo=UTC)
    except ValueError:
        return None


def _card(li: Tag, host: str, url: str) -> JobListing:
    a = li.select_one("a.iCIMS_Anchor")
    href = a.get("href") if a is not None else None
    if a is None or not isinstance(href, str):
        raise ParseError("job card has no title link", url=url)
    abs_href = urljoin(f"https://{host}/", href)
    m = _JOB_HREF.search(urlparse(abs_href).path)
    if not m:
        raise ParseError(f"job link has no numeric id: {href!r}", url=url)
    h3 = a.select_one("h3")
    title = clean_text((h3 or a).get_text(" "))
    if not title:
        raise ParseError("job card has an empty title", url=url)
    loc_span = li.select_one("div.header.left span:not(.sr-only)")
    locations = unique(split_locations(clean_text(loc_span.get_text(" ")))) if loc_span is not None else []
    countries = unique([c for c in (_country_of(x) for x in locations) if c])
    date_span = li.select_one("div.header.right span[title]")
    title_attr = date_span.get("title") if date_span is not None else None
    posted = _classic_date(title_attr) if isinstance(title_attr, str) else None
    department = employment = None
    for tag in li.select("div.iCIMS_JobHeaderTag"):
        label = clean_text(tag.select_one(".iCIMS_JobHeaderField").get_text(" ")).lower() if tag.select_one(".iCIMS_JobHeaderField") else ""
        data = tag.select_one(".iCIMS_JobHeaderData")
        value = clean_text(data.get_text(" ")) if data is not None else ""
        if not value:
            continue
        if "categor" in label or "department" in label:
            department = value
        elif label in ("type", "job type", "employment type", "position type", "schedule"):
            et = normalise_employment(value)
            employment = et if et != "other" else employment
    path = urlparse(abs_href).path
    return JobListing(
        job_id=m.group(1),
        title=title,
        url=urljoin(f"https://{host}/", path),
        locations=locations,
        countries=countries,
        posted_at=posted,
        employment_type=employment,
        department=department,
        extra={"posted_precision": "day"} if posted else {},
    )


def _classic_page(html: str, host: str, url: str) -> tuple[list[JobListing], int | None]:
    soup = BeautifulSoup(html, "lxml")
    jobs = [_card(li, host, url) for li in soup.select("li.iCIMS_JobCardItem")]
    m = _PAGE_OF.search(soup.get_text(" "))
    return jobs, (int(m.group(1)) if m else None)


def _is_desc(jobs: list[JobListing]) -> bool:
    dates = [j.posted_at for j in jobs if j.posted_at]
    return all(b <= a for a, b in zip(dates, dates[1:]))


async def _classic_get(fetcher: Fetcher, host: str, pr: int, schema: str, order: str) -> HttpResponse:
    resp = await fetcher.get(
        f"https://{host}/jobs/search",
        params={"ss": "1", "in_iframe": "1", "pr": str(pr), "schemaId": schema, "o": order},
    )
    _check_status(resp, "list")
    return resp


async def _classic_list(fetcher: Fetcher, host: str, is_seen: Callable[[str], bool]) -> ListResult:
    schema, order = _SORT_SCHEMA, _SORT_ORDER
    jobs: list[JobListing] = []
    seen_ids: set[str] = set()
    requests = 0
    pages: int | None = None
    ordered = True
    last_date: datetime | None = None
    for pr in range(MAX_PAGES):
        resp = await _classic_get(fetcher, host, pr, schema, order)
        requests += 1
        page, page_count = _classic_page(resp.text, host, resp.url)
        if pr == 0:
            if not page and "iCIMS_SearchResultsHeader" not in resp.text:
                raise ParseError("search page has no job cards (layout changed, or not a classic iCIMS portal)", url=resp.url)
            if page and not _is_desc(page):
                m = _SORT_OPTION.search(resp.text)
                if m and (m.group(1), m.group(2)) != (schema, order):
                    schema, order = m.group(1), m.group(2)
                    resp = await _classic_get(fetcher, host, 0, schema, order)
                    requests += 1
                    page, page_count = _classic_page(resp.text, host, resp.url)
                if not _is_desc(page):
                    ordered = False
        if page_count is not None:
            pages = page_count
        if not page:
            return ListResult(jobs=jobs, complete=True, requests_made=requests)
        new = 0
        for job in page:
            if ordered and job.posted_at:
                if last_date and job.posted_at > last_date:
                    ordered = False
                last_date = job.posted_at
            if job.job_id not in seen_ids:
                seen_ids.add(job.job_id)
                jobs.append(job)
                new += 1
        if (pages is not None and pr + 1 >= pages) or new == 0:
            return ListResult(jobs=jobs, complete=True, requests_made=requests)
        if ordered and all(is_seen(j.job_id) for j in page):
            return ListResult(jobs=jobs, complete=False, requests_made=requests)
    return ListResult(jobs=jobs, complete=False, requests_made=requests)


def _json_ld_posting(html: str) -> dict[str, Any] | None:
    soup = BeautifulSoup(html, "lxml")
    for s in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            data = json.loads(s.string or "")
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                return item
    return None


def _classic_details(html: str, url: str) -> JobDetails:
    jp = _json_ld_posting(html)
    if jp is None:
        raise ParseError("job page has no JobPosting JSON-LD", url=url)
    raw = jp.get("description")
    description = html_to_text(raw) if isinstance(raw, str) else ""
    if not description:
        raise ParseError("job page has no description", url=url)
    locations: list[str] = []
    countries: list[str] = []
    places = jp.get("jobLocation")
    for place in places if isinstance(places, list) else [places]:
        addr = place.get("address") if isinstance(place, dict) else None
        if not isinstance(addr, dict):
            continue
        name = ", ".join(str(addr[k]) for k in ("addressLocality", "addressRegion") if isinstance(addr.get(k), str) and addr[k].strip())
        if name:
            locations.append(name)
        c = country_to_iso2(addr.get("addressCountry")) if isinstance(addr.get("addressCountry"), str) else None
        if c:
            countries.append(c)
    emp = jp.get("employmentType")
    emp = emp[0] if isinstance(emp, list) and emp else emp
    employment = normalise_employment(emp) if isinstance(emp, str) else None
    return JobDetails(
        description=description,
        posted_at=parse_iso(jp.get("datePosted")) if isinstance(jp.get("datePosted"), str) else None,
        locations=unique(locations) or None,
        countries=unique(countries) or None,
        employment_type=employment if employment != "other" else None,  # iCIMS sends OTHER when the field is unset
        workplace="remote" if jp.get("jobLocationType") == "TELECOMMUTE" else None,
    )


# ---------------------------------------------------------------- Jibe career site

def _jibe_workplace(tags: Any) -> str | None:
    if not isinstance(tags, list):
        return None
    joined = " ".join(t.lower() for t in tags if isinstance(t, str))
    if "hybrid" in joined:
        return "hybrid"
    if "remote" in joined:
        return "remote"
    if "on site" in joined or "onsite" in joined or "on-site" in joined:
        return "onsite"
    return None


def _jibe_date(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    return parse_iso(_ISO_OFFSET.sub(r"\1:\2", value))  # "+0000" -> "+00:00"


def _jibe_listing(item: Any, host: str, url: str) -> JobListing | None:
    expect(item, dict, "job", url)
    d = expect(item.get("data"), dict, "job data", url)
    if d.get("internal") is True:
        return None
    slug = str(require(d, "slug", url))
    parts = [d.get(k) for k in ("description", "responsibilities", "qualifications")]
    description = clean_text("\n\n".join(html_to_text(p) for p in parts if isinstance(p, str) and p.strip())) or None
    names = [d.get("full_location"), d.get("location_name")]
    loc = next((n for n in names if isinstance(n, str) and n.strip()), None)
    if loc is None:
        loc = ", ".join(str(d[k]) for k in ("city", "state", "country") if isinstance(d.get(k), str) and d[k].strip()) or None
    locations = unique(split_locations(loc)) if loc else []
    country = country_to_iso2(d["country"]) if isinstance(d.get("country"), str) else None
    cats = d.get("categories")
    dept = cats[0].get("name") if isinstance(cats, list) and cats and isinstance(cats[0], dict) else None
    emp = d.get("employment_type")
    employment = normalise_employment(emp) if isinstance(emp, str) else None
    posted = _jibe_date(d.get("posted_date"))
    name, path = _jibe_site(host)
    meta = d.get("meta_data")
    own = meta.get("canonical_url") if isinstance(meta, dict) else None     # the page's own address, when it is given
    return JobListing(
        job_id=slug,
        title=str(require(d, "title", url)),
        url=own if isinstance(own, str) and own.startswith("https://") else f"https://{name}{path}/jobs/{slug}",
        locations=locations,
        countries=[country] if country else [],
        posted_at=posted,
        employment_type=employment,
        workplace=_jibe_workplace(d.get("tags2")),
        department=dept.strip() if isinstance(dept, str) and dept.strip() else None,
        description=description,
        extra={"req_id": d["req_id"]} if d.get("req_id") else {},
    )


async def _jibe_fetch(fetcher: Fetcher, host: str, page: int, limit: int) -> tuple[list[Any], int, str]:
    resp = await fetcher.get(
        f"https://{_jibe_site(host)[0]}/api/jobs",
        params={"page": page, "limit": limit, "sortBy": "posted_date", "descending": "true"},
        expect_json=True,
    )
    _check_status(resp, "list")
    data = expect(load_json(resp), dict, "response", resp.url)
    jobs = expect(data.get("jobs"), list, "jobs", resp.url)
    total = data.get("totalCount")
    if not isinstance(total, int):
        raise ParseError("response lacks totalCount", url=resp.url)
    return jobs, total, resp.url


async def _jibe_list(fetcher: Fetcher, host: str, is_seen: Callable[[str], bool],
                     stop_before: date | None = None) -> ListResult:
    jobs: list[JobListing] = []
    seen_ids: set[str] = set()
    requests = collected = 0
    ordered = True
    last_date: datetime | None = None
    total = 0
    for page_no in range(1, MAX_PAGES + 1):
        raw, total, url = await _jibe_fetch(fetcher, host, page_no, JIBE_PAGE_SIZE)
        requests += 1
        page = [j for j in (_jibe_listing(x, host, url) for x in raw) if j is not None]
        collected += len(raw)
        for job in page:
            if ordered and job.posted_at:
                if last_date and job.posted_at > last_date:
                    ordered = False
                last_date = job.posted_at
            if job.job_id not in seen_ids:
                seen_ids.add(job.job_id)
                jobs.append(job)
        if not raw or collected >= total:
            return ListResult(jobs=jobs, complete=True, total_reported=total, requests_made=requests)
        if stop_before is not None and page and all(
                j.posted_at is not None and j.posted_at.date() < stop_before for j in page):
            return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
        if ordered and page and all(is_seen(j.job_id) for j in page):
            return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
    return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)


@register
class IcimsAdapter(Adapter):
    family = "icims"
    whole_list = False
    newest_first = True
    has_posted_date = True
    list_cap = 10_000            # FedEx reports 136,000: hours of reading at the pace its site asks for
    description_in_list = False  # True for the Jibe flavor only; get_details reuses listing.description when present

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        if not host.endswith(".icims.com") or host in _NON_PORTAL_HOSTS or host.startswith(("cdn", "images.", "api.")):
            return None
        path = p.path.lower()
        if path.startswith(("/careers-home", "/api/jobs")):
            return f"jibe:{host}"
        if host == "careers.icims.com":
            return f"jibe:{host}"  # iCIMS' own site (Jibe)
        return f"classic:{host}"

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        flavor, host = parse_ats_id(source.ats_id)
        if flavor == "jibe":
            stop = source.params.get("stop_before")      # set by the pipeline for a first look
            return await _jibe_list(fetcher, host, is_seen, date.fromisoformat(stop) if stop else None)
        return await _classic_list(fetcher, host, is_seen)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        flavor, host = parse_ats_id(source.ats_id)
        try:
            if flavor == "jibe":
                raw, total, url = await _jibe_fetch(fetcher, host, 1, 5)
                jobs = [j for j in (_jibe_listing(x, host, url) for x in raw) if j is not None]
                if total == 0 or not jobs:
                    return ProbeResult(ok=False, reason="career site has no open postings", job_count=total)
                return ProbeResult(ok=True, job_count=total, sample_titles=[j.title for j in jobs[:5]], evidence=f"{host} (Jibe): {total} postings")
            resp = await _classic_get(fetcher, host, 0, _SORT_SCHEMA, _SORT_ORDER)
            page, pages = _classic_page(resp.text, host, resp.url)
        except (ParseError, FetchError) as e:
            if flavor == "classic" and not isinstance(e, BlockedError):
                hint = await self._jibe_hint(fetcher, host)
                if hint:
                    return ProbeResult(ok=False, reason=f"{e.reason}; {hint}")
            return ProbeResult(ok=False, reason=e.reason)
        if not page:
            return ProbeResult(ok=False, reason="search page lists no jobs")
        return ProbeResult(ok=True, job_count=None, sample_titles=[j.title for j in page[:5]], evidence=f"{host} (classic): {len(page)} cards on page 1 of {pages or '?'}")

    @staticmethod
    async def _jibe_hint(fetcher: Fetcher, host: str) -> str:
        """After a failed classic probe: does the host answer the Jibe JSON endpoint instead?"""
        try:
            raw, total, _ = await _jibe_fetch(fetcher, host, 1, 1)
        except (ParseError, FetchError):
            return ""
        return f"host serves the Jibe career-site API ({total} jobs): use ats_id 'jibe:{host}'"

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        if listing.description is not None:
            return JobDetails(description=listing.description)
        flavor, host = parse_ats_id(source.ats_id)
        if flavor == "jibe":
            raise ParseError("jibe listing carries no description", url=listing.url)
        resp = await fetcher.get(listing.url, params={"in_iframe": "1"})
        _check_status(resp, "details")
        return _classic_details(resp.text, resp.url)
