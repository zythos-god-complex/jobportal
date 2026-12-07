"""Taleo Enterprise career sections: the JSON endpoint the career section's own search page calls.

ats_id is "host|section", e.g. "drhorton.taleo.net|2" (the number or name in /careersection/<section>/jobsearch.ftl).

How it works (observed live on drhorton.taleo.net, section 2):
  1. GET /careersection/<section>/jobsearch.ftl?lang=en returns the page shell. It carries the portal id
     ("portal=<digits>" in the page's queryString) and the sort option ids (<option value="POSTING_DATE" sortid="1">).
  2. POST /careersection/rest/jobboard/searchjobs?lang=en&portal=<portal> with the search JSON (pageNo, sort selection,
     empty filters) answers {"requisitionList": [...], "pagingData": {"currentPageNo", "pageSize": 25, "totalCount"}}.
     A request WITHOUT the "tz"/"tzname" headers answers HTTP 500 "An Error Occurred in TEE"; no cookie is needed.
     Each requisition is {"jobId", "contestNo", "column": [<cell text>...], "linkedColumn": <title cell index>,
     "locationsColumns": [<location cell indexes>]}. Cells are bare strings; the location cell is a JSON array text
     like '["TX-Conroe"]'; the posting date is one more cell ("Dec 7, 2026", day precision). Which cell holds the date is
     found by content, not by position, because section layouts differ.
  3. Newest first with sortBySelectionParam=<POSTING_DATE sortid>, ascendingSortingOrder="false" (verified: descending dates).
  4. Job page: /careersection/<section>/jobdetail.ftl?job=<contestNo>&lang=en. The description is embedded in the page's
     script as percent-encoded HTML strings prefixed "!*!" (verified live).

job_id is the contestNo (the "Job Number", what the job page URL takes).
"""
from __future__ import annotations

import json
import re
import urllib.parse
from collections.abc import Callable
from datetime import UTC, datetime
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
    clean_text,
    country_to_iso2,
    expect,
    html_to_text,
    load_json,
    require,
    split_locations,
    unique,
)
from .base import Adapter

MAX_PAGES = 200  # safety cap (25 per page = 5,000 jobs); hitting it makes the result incomplete
_SEARCH_PATH = "/careersection/rest/jobboard/searchjobs"
# The search endpoint refuses requests without these headers (HTTP 500). Values are the ones the career page sends.
_TZ_HEADERS = {"tz": "GMT-05:00", "tzname": "America/New_York"}
_PORTAL = re.compile(r"portal=(\d+)")
_SORT_ID = re.compile(r'value="POSTING_DATE"[^>]*?\ssortid="(\d+)"')
_DESC_TOKEN = re.compile(r"'(!\*!(?:[^'\\]|\\.)*)'")
_DATE_FORMATS = ("%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%Y-%m-%d")
_NOT_SECTION = {"rest", "static", "images", "themes"}


def parse_ats_id(ats_id: str) -> tuple[str, str]:
    host, sep, section = ats_id.partition("|")
    if not sep or not host or not section:
        raise ValueError(f"taleo ats_id must be 'host|section', got {ats_id!r}")
    return host, section


def _base(host: str, section: str) -> str:
    return f"https://{host}/careersection/{section}"


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"taleo {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _search_body(page_no: int, sort_id: str | None) -> dict[str, Any]:
    def filters(ids: tuple[str, ...]) -> dict[str, Any]:
        return {"searchFilterSelections": [{"id": i, "selectedValues": []} for i in ids]}

    return {
        "multilineEnabled": False,
        "sortingSelection": {"sortBySelectionParam": sort_id or "3", "ascendingSortingOrder": "false"},
        "fieldData": {"fields": {"KEYWORD": "", "LOCATION": ""}, "valid": True},
        "filterSelectionParam": filters(("POSTING_DATE", "LOCATION", "JOB_FIELD", "JOB_TYPE", "JOB_SCHEDULE", "JOB_LEVEL")),
        "advancedSearchFiltersSelectionParam": filters(
            ("ORGANIZATION", "LOCATION", "JOB_FIELD", "JOB_NUMBER", "URGENT_JOBS", "EMPLOYEE_STATUS", "STUDY_LEVEL", "WILL_TRAVEL", "JOB_SHIFT")
        ),
        "pageNo": page_no,
    }


def _parse_date(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    s = text.strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def _country_of(location: str) -> str | None:
    """'US-TX-Houston' / 'United States-Texas-Austin' -> ISO2. A leading 2-letter piece counts only with 3+ pieces
    ('CA-Los Angeles' is California, not Canada)."""
    parts = [p.strip() for p in location.split("-")]
    first = parts[0]
    if len(first) == 2:
        return country_to_iso2(first) if len(parts) >= 3 else None
    return country_to_iso2(first) if len(parts) >= 2 else None


def _cell_locations(raw: Any) -> list[str]:
    """A location cell: JSON array text '["TX-Conroe"]', or plain text."""
    if not isinstance(raw, str) or not raw.strip():
        return []
    s = raw.strip()
    if s.startswith("["):
        try:
            arr = json.loads(s)
        except ValueError:
            arr = None
        if isinstance(arr, list):
            return [x.strip() for x in arr if isinstance(x, str) and x.strip()]
    return split_locations(s)


def _listing(r: Any, host: str, section: str, url: str) -> JobListing:
    expect(r, dict, "requisition", url)
    job_id = str(require(r, "contestNo", url))
    cols = expect(r.get("column"), list, "requisition column", url)
    title_idx = r.get("linkedColumn", 0)
    loc_idx = r.get("locationsColumns") or []
    if not isinstance(title_idx, int) or not 0 <= title_idx < len(cols) or not isinstance(cols[title_idx], str) or not cols[title_idx].strip():
        raise ParseError("requisition has no title cell", url=url)
    locations: list[str] = []
    for i in loc_idx:
        if isinstance(i, int) and 0 <= i < len(cols):
            locations.extend(_cell_locations(cols[i]))
    locations = unique(locations)
    countries = unique([c for c in (_country_of(x) for x in locations) if c])
    posted = None
    for i, cell in enumerate(cols):
        if i == title_idx or i in loc_idx:
            continue
        posted = _parse_date(cell)
        if posted:
            break
    return JobListing(
        job_id=job_id,
        title=cols[title_idx].strip(),
        url=f"{_base(host, section)}/jobdetail.ftl?job={urllib.parse.quote(job_id)}&lang=en",
        locations=locations,
        countries=countries,
        posted_at=posted,
        extra={"posted_precision": "day"} if posted else {},
    )


async def _portal_and_sort(fetcher: Fetcher, host: str, section: str) -> tuple[str, str | None, int]:
    """(portal id, POSTING_DATE sort id or None, requests made) from the career section's page shell."""
    resp = await fetcher.get(f"{_base(host, section)}/jobsearch.ftl", params={"lang": "en"})
    _check_status(resp, "page shell")
    text = resp.text
    m = _PORTAL.search(text)
    if not m:
        raise ParseError("career section page has no portal id", url=resp.url)
    s = _SORT_ID.search(text)
    return m.group(1), (s.group(1) if s else None), 1


async def _search(fetcher: Fetcher, host: str, portal: str, page_no: int, sort_id: str | None) -> tuple[dict[str, Any], str]:
    resp = await fetcher.post(
        f"https://{host}{_SEARCH_PATH}",
        params={"lang": "en", "portal": portal},
        json=_search_body(page_no, sort_id),
        headers=dict(_TZ_HEADERS),
        expect_json=True,
    )
    _check_status(resp, "search")
    data = expect(load_json(resp), dict, "response", resp.url)
    if data.get("careerSectionUnAvailable") is True:
        raise FetchError("taleo career section is unavailable", url=resp.url)
    expect(data.get("requisitionList"), list, "requisitionList", resp.url)
    paging = expect(data.get("pagingData"), dict, "pagingData", resp.url)
    if not isinstance(paging.get("totalCount"), int) or not isinstance(paging.get("pageSize"), int) or paging["pageSize"] <= 0:
        raise ParseError("pagingData lacks totalCount / pageSize", url=resp.url)
    return data, resp.url


@register
class TaleoAdapter(Adapter):
    family = "taleo"
    whole_list = False
    newest_first = True
    has_posted_date = True
    description_in_list = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        if not host.endswith(".taleo.net") or host in ("www.taleo.net", "taleo.net"):
            return None
        parts = [s for s in p.path.split("/") if s]
        lowered = [s.lower() for s in parts]
        if len(parts) >= 2 and lowered[0] == "careersection":
            section = parts[1]
            if section.lower() in _NOT_SECTION or "." in section:
                return None
            return f"{host}|{section}"
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        host, section = parse_ats_id(source.ats_id)
        portal, sort_id, requests = await _portal_and_sort(fetcher, host, section)
        # Without a date sort option we cannot rely on order: scan everything and never stop early.
        ordered = sort_id is not None
        jobs: list[JobListing] = []
        seen_ids: set[str] = set()
        last_date: datetime | None = None
        total = 0
        for page_no in range(1, MAX_PAGES + 1):
            data, url = await _search(fetcher, host, portal, page_no, sort_id)
            requests += 1
            page = [_listing(r, host, section, url) for r in data["requisitionList"]]
            total, size = data["pagingData"]["totalCount"], data["pagingData"]["pageSize"]
            for job in page:
                if ordered and job.posted_at:
                    if last_date and job.posted_at > last_date:
                        ordered = False  # the list is not date-descending after all
                    last_date = job.posted_at
                if job.job_id not in seen_ids:
                    seen_ids.add(job.job_id)
                    jobs.append(job)
            if not page and page_no * size < total and len(seen_ids) < total:
                # Empty page before the reported total: partial list, must not close anything.
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if page_no * size >= total or len(seen_ids) >= total:
                return ListResult(jobs=jobs, complete=True, total_reported=total, requests_made=requests)
            if ordered and all(is_seen(j.job_id) for j in page):
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
        return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        host, section = parse_ats_id(source.ats_id)
        try:
            portal, sort_id, _ = await _portal_and_sort(fetcher, host, section)
            data, _url = await _search(fetcher, host, portal, 1, sort_id)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        total = data["pagingData"]["totalCount"]
        if total == 0:
            return ProbeResult(ok=False, reason="career section has no open postings", job_count=0)
        titles: list[str] = []
        for r in data["requisitionList"][:5]:
            if isinstance(r, dict) and isinstance(r.get("column"), list):
                i = r.get("linkedColumn", 0)
                if isinstance(i, int) and 0 <= i < len(r["column"]) and isinstance(r["column"][i], str):
                    titles.append(r["column"][i])
        return ProbeResult(ok=True, job_count=total, sample_titles=titles, evidence=f"{host} section {section}: {total} postings")

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        host, section = parse_ats_id(source.ats_id)
        resp = await fetcher.get(f"{_base(host, section)}/jobdetail.ftl", params={"job": listing.job_id, "lang": "en"})
        _check_status(resp, "details")
        return _details(resp.text, resp.url)


def _details(page: str, url: str) -> JobDetails:
    """The job page embeds its text blocks as '!*!'-prefixed percent-encoded HTML strings inside script calls."""
    blocks: list[str] = []
    for tok in _DESC_TOKEN.findall(page):
        text = html_to_text(urllib.parse.unquote(tok[3:].replace("\\'", "'")))
        if text and text not in blocks:
            blocks.append(text)
    description = clean_text("\n\n".join(blocks))
    if not description:
        raise ParseError("job page has no description block", url=url)
    return JobDetails(description=description)
