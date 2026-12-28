"""Workday career sites: the JSON endpoint the site itself calls (POST .../wday/cxs/{tenant}/{site}/jobs).

Newest first, 20 per page, no whole-list request. ats_id is "tenant|wdN|site".
Findings from live checks (salesforce tenant): `total` is only filled on the offset-0 page (later pages say 0),
and the first page carries a `facets` list, including a country facet that can be applied as a filter.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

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
    country_to_iso2,
    expect,
    html_to_text,
    load_json,
    normalise_employment,
    normalise_workplace,
    parse_iso,
    require,
    unique,
)
from .base import Adapter

log = logging.getLogger(__name__)

PAGE_SIZE = 20
# Many sites stop at this many results per query: `total` then says exactly 2000 however many there are, and past
# offset 2000 page one comes again (measured on Walmart, Nvidia and Target, github.com/danielhagever/job-board-apis,
# 2026-10-27). So a total of 2000 or more never counts as a complete list.
RESULT_CAP = 2000

_HOST = re.compile(r"^([a-z0-9][a-z0-9-]*)\.(wd\d+)\.myworkdayjobs\.com$")
_LOCALE = re.compile(r"^[a-z]{2}-[a-z]{2}$", re.IGNORECASE)
_NOT_A_SITE = {"wday", "robots.txt", "favicon.ico", "sitemap.xml"}
_COUNTRY_FACET_DESCRIPTOR = "Country"
_LOCATION_COUNT = re.compile(r"^\d+ locations?$", re.IGNORECASE)
_RELATIVE = re.compile(r"^posted\s+(?:(today)|(yesterday)|(\d+)(\+)?\s+days?\s+ago)$", re.IGNORECASE)


def parse_ats_id(ats_id: str) -> tuple[str, str, str]:
    parts = ats_id.split("|")
    if len(parts) != 3 or not all(parts):
        raise ValueError(f"workday ats_id must be 'tenant|wdN|site', got {ats_id!r}")
    return parts[0], parts[1], parts[2]


def _base(tenant: str, wd: str) -> str:
    return f"https://{tenant}.{wd}.myworkdayjobs.com"


def parse_sites_from_robots(text: str) -> list[str]:
    """Career site names listed by a tenant's robots.txt ("Sitemap: https://host/<site>/siteMap.xml", "Allow: /<site>/")."""
    sites: list[str] = []
    for raw in text.splitlines():
        key, _, value = raw.partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "sitemap":
            path = urlparse(value).path
        elif key == "allow":
            path = value
        else:
            continue
        segments = [s for s in path.split("/") if s]
        if not segments or (key == "allow" and len(segments) != 1):
            continue
        name = segments[0]
        if name.lower() not in _NOT_A_SITE and "." not in name and not _LOCALE.match(name):
            sites.append(name)
    return unique(sites)


def parse_relative_posted(text: str | None, today: date) -> tuple[datetime | None, str | None]:
    """'Posted 3 Days Ago' -> (that date at 00:00 UTC, "day"); '30+' -> (today-30, "30+": at least that old).
    Unrecognised text -> (None, None). The list never has more than day precision; details give the real startDate."""
    m = _RELATIVE.match((text or "").strip())
    if not m:
        return None, None
    today_, yesterday, days, plus = m.groups()
    delta = 0 if today_ else 1 if yesterday else int(days)
    d = today - timedelta(days=delta)
    return datetime(d.year, d.month, d.day, tzinfo=UTC), ("30+" if plus else "day")


def _body(offset: int, limit: int, facets: dict[str, list[str]]) -> dict[str, Any]:
    return {"appliedFacets": facets, "limit": limit, "offset": offset, "searchText": ""}


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"workday {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def country_facet(data: dict[str, Any]) -> tuple[str, list[dict[str, Any]]] | None:
    """(facetParameter, values[{descriptor,id,count}]) of the country facet in a list response, else None."""
    facets = data.get("facets")
    if not isinstance(facets, list):
        return None
    for f in facets:
        if isinstance(f, dict) and f.get("descriptor") == _COUNTRY_FACET_DESCRIPTOR and f.get("facetParameter"):
            values = [v for v in f.get("values") or [] if isinstance(v, dict) and v.get("id") and isinstance(v.get("count"), int)]
            return f["facetParameter"], values
    return None


@register
class WorkdayAdapter(Adapter):
    family = "workday"
    whole_list = False
    newest_first = True
    has_posted_date = True
    list_cap = RESULT_CAP

    def __init__(self, today: Callable[[], date] | None = None):
        self._today = today or (lambda: datetime.now(UTC).date())

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        m = _HOST.match((p.hostname or "").lower())
        if not m:
            return None
        parts = [s for s in p.path.split("/") if s]
        if parts[:2] == ["wday", "cxs"]:
            site = parts[3] if len(parts) >= 4 and parts[2].lower() == m.group(1) else None
        else:
            if parts and _LOCALE.match(parts[0]):
                parts = parts[1:]
            site = parts[0] if parts and parts[0].lower() not in _NOT_A_SITE and "." not in parts[0] else None
        return f"{m.group(1)}|{m.group(2)}|{site}" if site else None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        """Source.params (set by the pipeline, both optional): "stop_before" (YYYY-MM-DD) ends the reading at the
        first page whose postings are all older than that day; "newest_only" reads newest first until a page of
        known jobs, also on a board over the cap. Neither gives a complete list of such a board."""
        tenant, wd, site = parse_ats_id(source.ats_id)
        stop = source.params.get("stop_before")
        run = _Run(fetcher, tenant, wd, site, is_seen, self._today(),
                   stop_before=date.fromisoformat(stop) if stop else None,
                   newest_only=bool(source.params.get("newest_only")))
        await run.read()
        return ListResult(jobs=run.jobs, complete=run.complete, total_reported=run.total, requests_made=run.requests)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        tenant, wd, site = parse_ats_id(source.ats_id)
        resp = await fetcher.post(_jobs_url(tenant, wd, site), json=_body(0, 5, {}), expect_json=True)
        if resp.status in (400, 404, 422):
            return ProbeResult(ok=False, reason=f"site not found (HTTP {resp.status})")
        try:
            _check_status(resp, "probe")
            data = expect(load_json(resp), dict, "response", resp.url)
            postings = expect(data.get("jobPostings"), list, "jobPostings", resp.url)
            total = _total(data, resp.url)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if total == 0:
            return ProbeResult(ok=False, reason="site has no open postings", job_count=0)
        titles = [p["title"] for p in postings[:5] if isinstance(p, dict) and isinstance(p.get("title"), str)]
        return ProbeResult(ok=True, job_count=total, sample_titles=titles, evidence=f"{tenant}.{wd} site {site}: {total} postings")

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        tenant, wd, site = parse_ats_id(source.ats_id)
        path = listing.extra.get("external_path")
        if not path:
            raise ParseError(f"listing {listing.job_id} has no external_path")
        resp = await fetcher.get(f"{_base(tenant, wd)}/wday/cxs/{tenant}/{site}{path}", expect_json=True)
        _check_status(resp, "details")
        data = expect(load_json(resp), dict, "response", resp.url)
        info = expect(data.get("jobPostingInfo"), dict, "jobPostingInfo", resp.url)
        return _details(info, resp.url)


def _jobs_url(tenant: str, wd: str, site: str) -> str:
    return f"{_base(tenant, wd)}/wday/cxs/{tenant}/{site}/jobs"


def _total(data: dict[str, Any], url: str) -> int:
    total = data.get("total")
    if not isinstance(total, int) or isinstance(total, bool):
        raise ParseError("response has no integer 'total'", url=url)
    return total


class _Run:
    """One list_jobs call: pages the whole tenant, or country slices when it is over the cap."""

    def __init__(self, fetcher: Fetcher, tenant: str, wd: str, site: str, is_seen: Callable[[str], bool], today: date,
                 *, stop_before: date | None = None, newest_only: bool = False):
        self.stop_before, self.newest_only = stop_before, newest_only
        self.fetcher, self.tenant, self.wd, self.site, self.is_seen, self.today = fetcher, tenant, wd, site, is_seen, today
        self.jobs: list[JobListing] = []
        self.ids: set[str] = set()
        self.complete = True
        self.total: int | None = None
        self.requests = 0

    async def read(self) -> None:
        first = await self._fetch(0, {})
        self.total = _total(first, self.url)
        if self.total < RESULT_CAP:
            await self._page_through({}, first)
            return
        if self.stop_before is not None or self.newest_only:
            self.complete = False
            await self._page_through({}, first)
            return
        facet = country_facet(first)
        if facet is None:
            log.warning("workday %s|%s|%s: total %d over the %d cap and no country facet; reading newest %d only",
                        self.tenant, self.wd, self.site, self.total, RESULT_CAP, RESULT_CAP)
            self.complete = False
            await self._page_through({}, first)
            return
        await self._read_slices(*facet)

    @property
    def url(self) -> str:
        return _jobs_url(self.tenant, self.wd, self.site)

    async def _fetch(self, offset: int, facets: dict[str, list[str]]) -> dict[str, Any]:
        resp = await self.fetcher.post(self.url, json=_body(offset, PAGE_SIZE, facets), expect_json=True)
        self.requests += 1
        _check_status(resp, "list")
        return expect(load_json(resp), dict, "response", resp.url)

    async def _read_slices(self, param: str, values: list[dict[str, Any]]) -> None:
        if sum(v["count"] for v in values) < (self.total or 0):
            self.complete = False  # some postings carry no country: no slice can reach them
        for v in values:
            if v["count"]:
                await self._page_through({param: [v["id"]]}, None, slice_total=v["count"])

    async def _page_through(self, facets: dict[str, list[str]], page: dict[str, Any] | None, slice_total: int | None = None) -> None:
        """Newest-first paging of one query. Stops (complete=False) at a page where every id was already seen."""
        offset, limit_total = 0, slice_total if slice_total is not None else self.total
        while True:
            page = page if page is not None else await self._fetch(offset, facets)
            postings = expect(page.get("jobPostings"), list, "jobPostings", self.url)
            # A posting without its own page address cannot be shown or opened: skip it, do not fail the whole list.
            listings = [_listing(p, self.tenant, self.wd, self.site, self.today, self.url) for p in postings
                        if isinstance(p, dict) and p.get("externalPath")]
            for job in listings:
                if job.job_id not in self.ids:
                    self.ids.add(job.job_id)
                    self.jobs.append(job)
            offset += len(postings)
            if offset >= (limit_total or 0):
                return
            if not postings or len(postings) < PAGE_SIZE:
                self.complete = False  # ended before the reported total: do not let the pipeline close the rest
                return
            if offset >= RESULT_CAP:
                self.complete = False
                return
            if self.stop_before is not None and listings and all(
                    j.posted_at is not None and j.posted_at.date() < self.stop_before for j in listings):
                self.complete = False
                return
            if listings and all(self.is_seen(j.job_id) for j in listings):
                self.complete = False
                return
            page = None


def _listing(p: Any, tenant: str, wd: str, site: str, today: date, url: str) -> JobListing:
    expect(p, dict, "posting", url)
    path = str(require(p, "externalPath", url))
    bullets = p.get("bulletFields")
    req_id = bullets[0] if isinstance(bullets, list) and bullets and isinstance(bullets[0], str) and bullets[0] else None
    if req_id is not None and not any(ch.isdigit() for ch in req_id):
        # Some sites put something else in the first bullet ("Regular Employee", a state): the same text for many
        # jobs. The requisition number is then only at the end of the address.
        req_id = None
    job_id = req_id or path.rsplit("/", 1)[-1]
    text = p.get("locationsText")
    named = isinstance(text, str) and text.strip() and not _LOCATION_COUNT.match(text.strip())
    posted_at, precision = parse_relative_posted(p.get("postedOn"), today)
    extra: dict[str, Any] = {"external_path": path}
    if precision:
        extra["posted_precision"] = precision
    if isinstance(text, str) and not named:
        extra["locations_text"] = text
    return JobListing(
        job_id=job_id,
        title=str(require(p, "title", url)),
        url=f"{_base(tenant, wd)}/{site}{path}",
        locations=[text.strip()] if named else [],
        posted_at=posted_at,
        group_key=req_id,
        extra=extra,
    )


def _details(info: dict[str, Any], url: str) -> JobDetails:
    description = html_to_text(str(require(info, "jobDescription", url)))
    main = info.get("location")
    more = info.get("additionalLocations")
    locations = unique([x for x in [main, *(more if isinstance(more, list) else [])] if isinstance(x, str) and x])
    country = info.get("country") if isinstance(info.get("country"), dict) else {}
    req_loc = info.get("jobRequisitionLocation") if isinstance(info.get("jobRequisitionLocation"), dict) else {}
    req_country = req_loc.get("country") if isinstance(req_loc.get("country"), dict) else {}
    iso = country_to_iso2(req_country.get("alpha2Code")) or country_to_iso2(country.get("descriptor"))
    extra = {k: info[k] for k in ("externalUrl", "jobReqId", "remoteType") if info.get(k)}
    return JobDetails(
        description=description,
        posted_at=parse_iso(info.get("startDate")),
        locations=locations or None,
        countries=[iso] if iso else None,
        employment_type=normalise_employment(info.get("timeType")),
        workplace=normalise_workplace(info.get("remoteType")),
        extra=extra,
    )
