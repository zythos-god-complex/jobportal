"""Oracle Recruiting Cloud (Candidate Experience): the public REST endpoint the career site calls.

Newest first via sortBy=POSTING_DATES_DESC, paged with offset/limit. ats_id is "host|siteNumber".
Verified live on jpmc.fa.oraclecloud.com: limit=25 and limit=50 both work; the total is items[0].TotalJobsCount; the
top-level hasMore/count/limit describe the single search row, not the requisitions, and are not used.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any
from urllib.parse import parse_qs, urlparse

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

PAGE_SIZE = 100        # the endpoint gives up to 200 a page
RESULT_CAP = 10_000    # nothing is served past the 10,000th posting of a query (a grocery chain's board can report more)
_REST = "/hcmRestApi/resources/latest"


def parse_ats_id(ats_id: str) -> tuple[str, str]:
    host, sep, site = ats_id.partition("|")
    if not sep or not host or not site:
        raise ValueError(f"oracle ats_id must be 'host|siteNumber', got {ats_id!r}")
    return host, site


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"oracle {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _list_params(site: str, offset: int, limit: int) -> dict[str, str]:
    return {
        "onlyData": "true",
        "expand": "requisitionList.secondaryLocations",
        "finder": f"findReqs;siteNumber={site},limit={limit},offset={offset},sortBy=POSTING_DATES_DESC",
    }


def _search_row(resp: HttpResponse) -> dict[str, Any]:
    """The single search row (items[0]) that holds TotalJobsCount and requisitionList."""
    data = expect(load_json(resp), dict, "response", resp.url)
    items = expect(data.get("items"), list, "items", resp.url)
    if not items:
        raise ParseError("response has no search row (items is empty)", url=resp.url)
    row = expect(items[0], dict, "search row", resp.url)
    if not isinstance(row.get("TotalJobsCount"), int) or not isinstance(row.get("requisitionList"), list):
        raise ParseError("search row lacks TotalJobsCount / requisitionList", url=resp.url)
    return row


@register
class OracleAdapter(Adapter):
    family = "oracle"
    whole_list = False
    newest_first = True
    has_posted_date = True
    list_cap = RESULT_CAP

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        if not host.endswith(".oraclecloud.com"):
            return None
        parts = [s for s in p.path.split("/") if s]
        lowered = [s.lower() for s in parts]
        if lowered[:2] == ["hcmui", "candidateexperience"] and "sites" in lowered[2:]:
            i = lowered.index("sites", 2)
            return f"{host}|{parts[i + 1]}" if i + 1 < len(parts) else None
        if p.path.lower().startswith(_REST.lower() + "/recruitingce"):
            m = parse_qs(p.query.replace(",", "&").replace(";", "&")).get("siteNumber")
            return f"{host}|{m[0]}" if m else None
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        """Source.params "stop_before" (YYYY-MM-DD, set by the pipeline for a first look) ends the reading at the
        first page whose postings are all older than that day."""
        host, site = parse_ats_id(source.ats_id)
        stop = source.params.get("stop_before")
        stop_before = date.fromisoformat(stop) if stop else None
        jobs: list[JobListing] = []
        seen_ids: set[str] = set()
        offset, requests = 0, 0
        while True:
            resp = await fetcher.get(f"https://{host}{_REST}/recruitingCEJobRequisitions", params=_list_params(site, offset, PAGE_SIZE), expect_json=True)
            requests += 1
            _check_status(resp, "list")
            row = _search_row(resp)
            total, page = row["TotalJobsCount"], [_listing(r, host, site, resp.url) for r in row["requisitionList"]]
            known = len(jobs)
            for job in page:
                if job.job_id not in seen_ids:
                    seen_ids.add(job.job_id)
                    jobs.append(job)
            offset += len(page)
            if offset >= total:
                return ListResult(jobs=jobs, complete=True, total_reported=total, requests_made=requests)
            if not page or len(jobs) == known:
                # Ended before the reported total: incomplete, so the pipeline does not close the rest. (A page that
                # is merely short is not the end: some boards leave a posting out here and there.)
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if offset >= RESULT_CAP or (stop_before is not None and all(
                    j.posted_at is not None and j.posted_at.date() < stop_before for j in page)):
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if all(is_seen(j.job_id) for j in page):
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        host, site = parse_ats_id(source.ats_id)
        resp = await fetcher.get(f"https://{host}{_REST}/recruitingCEJobRequisitions", params=_list_params(site, 0, 5), expect_json=True)
        if resp.status in (400, 404):
            return ProbeResult(ok=False, reason=f"site not found (HTTP {resp.status})")
        try:
            _check_status(resp, "probe")
            row = _search_row(resp)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        total = row["TotalJobsCount"]
        if total == 0:
            return ProbeResult(ok=False, reason="site has no open postings", job_count=0)
        titles = [r["Title"] for r in row["requisitionList"][:5] if isinstance(r, dict) and isinstance(r.get("Title"), str)]
        return ProbeResult(ok=True, job_count=total, sample_titles=titles, evidence=f"{host} site {site}: {total} postings")

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        host, site = parse_ats_id(source.ats_id)
        params = {"expand": "all", "onlyData": "true", "finder": f'ById;Id="{listing.job_id}",siteNumber={site}'}
        resp = await fetcher.get(f"https://{host}{_REST}/recruitingCEJobRequisitionDetails", params=params, expect_json=True)
        _check_status(resp, "details")
        data = expect(load_json(resp), dict, "response", resp.url)
        items = expect(data.get("items"), list, "items", resp.url)
        if not items:
            raise FetchError("oracle details: requisition not found", url=resp.url, status=404)
        return _details(expect(items[0], dict, "requisition", resp.url), resp.url)


def _listing(r: Any, host: str, site: str, url: str) -> JobListing:
    expect(r, dict, "requisition", url)
    job_id = str(require(r, "Id", url))
    locations, countries = _places(r)
    extra: dict[str, Any] = {}
    posted = parse_iso(r.get("PostedDate"))
    if posted:
        extra["posted_precision"] = "day"
    return JobListing(
        job_id=job_id,
        title=str(require(r, "Title", url)),
        url=f"https://{host}/hcmUI/CandidateExperience/en/sites/{site}/job/{job_id}",
        locations=locations,
        countries=countries,
        posted_at=posted,
        employment_type=normalise_employment(r.get("JobType")),
        workplace=_workplace(r),
        department=r.get("JobFamily") or None,
        extra=extra,
    )


def _places(r: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Primary location first, then secondary ones; countries as ISO2 in the same order, deduplicated."""
    secondary = r.get("secondaryLocations")
    secondary = [s for s in secondary if isinstance(s, dict)] if isinstance(secondary, list) else []
    names = [r.get("PrimaryLocation"), *(s.get("Name") for s in secondary)]
    codes = [r.get("PrimaryLocationCountry"), *(s.get("CountryCode") for s in secondary)]
    locations = unique([n for n in names if isinstance(n, str) and n])
    countries = unique([c for c in (country_to_iso2(x) for x in codes if isinstance(x, str)) if c])
    return locations, countries


def _workplace(r: dict[str, Any]) -> str | None:
    code = r.get("WorkplaceTypeCode")
    return normalise_workplace(code.removeprefix("ORA_")) if isinstance(code, str) else None


def _details(r: dict[str, Any], url: str) -> JobDetails:
    parts = [r.get("ExternalDescriptionStr"), r.get("ExternalResponsibilitiesStr"), r.get("ExternalQualificationsStr")]
    description = clean_text("\n\n".join(html_to_text(p) for p in parts if isinstance(p, str) and p.strip()))
    if not description:
        raise ParseError("requisition has no description", url=url)
    locations, countries = _places(r)
    return JobDetails(
        description=description,
        posted_at=parse_iso(r.get("ExternalPostedStartDate")),
        locations=locations or None,
        countries=countries or None,
        employment_type=normalise_employment(r.get("JobSchedule") or r.get("JobType")),
        workplace=_workplace(r),
    )
