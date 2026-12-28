"""Amazon's own career site: GET www.amazon.jobs/en/search.json, 100 postings a page with their text, newest first.

ats_id is "www.amazon.jobs". Only US postings are asked for. The site's robots.txt closes /internal only. Known limits
(measured by github.com/danielhagever/job-board-apis, 2026-10-26): more than 100 a page gives none; `hits` stops at
10,000; at and past offset 10,000 `jobs` is null; posted_date is a sentence ("October 26, 2026").
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from ..errors import FetchError, ParseError
from ..fetch.types import Fetcher
from ..models import ConditionalState, JobDetails, JobListing, ListResult, ProbeResult, Source
from . import register
from ._common import expect, html_to_text, load_json, normalise_employment, require
from ._simple import check_status, iso2, place, text
from .base import Adapter

HOST = "www.amazon.jobs"
PAGE_SIZE = 100
RESULT_CAP = 10_000
_TEXTS = ("description", "basic_qualifications", "preferred_qualifications")
_HEADINGS = {"basic_qualifications": "Basic qualifications", "preferred_qualifications": "Preferred qualifications"}


def _params(offset: int, limit: int, query: str = "") -> dict[str, Any]:
    return {"offset": offset, "result_limit": limit, "sort": "recent", "base_query": query, "normalized_country_code[]": "USA"}


def _date(value: Any) -> datetime | None:
    try:
        return datetime.strptime(" ".join(text(value).split()), "%B %d, %Y").replace(tzinfo=UTC)
    except ValueError:
        return None


@register
class AmazonAdapter(Adapter):
    family = "amazon"
    whole_list = False
    newest_first = True
    has_posted_date = True
    description_in_list = True
    list_cap = RESULT_CAP

    async def _page(self, fetcher: Fetcher, offset: int, limit: int, query: str = "") -> tuple[list[JobListing], int]:
        resp = await fetcher.get(f"https://{HOST}/en/search.json", params=_params(offset, limit, query), expect_json=True)
        check_status(resp, self.family, "list")
        data = expect(load_json(resp), dict, "response", resp.url)
        rows, hits = data.get("jobs"), data.get("hits")
        if rows is None:
            rows = []
        expect(rows, list, "'jobs'", resp.url)
        if isinstance(hits, bool) or not isinstance(hits, int):
            raise ParseError("response has no integer 'hits'", url=resp.url)
        return [_listing(r, resp.url) for r in rows], hits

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
        stop = source.params.get("stop_before")
        stop_before = date.fromisoformat(stop) if stop else None
        jobs: dict[str, JobListing] = {}
        requests, offset, total, complete = 0, 0, 0, False
        while offset < RESULT_CAP:
            page, hits = await self._page(fetcher, offset, PAGE_SIZE)
            requests += 1
            total = max(total, hits)
            for job in page:
                jobs.setdefault(job.job_id, job)
            offset += len(page)
            if not page or offset >= total:
                complete = offset >= total and total < RESULT_CAP
                break
            if stop_before is not None and all(j.posted_at is not None and j.posted_at.date() < stop_before for j in page):
                break
            if all(is_seen(j.job_id) for j in page):
                # The date is a day only, so postings of one day are in no order: stop once a page has left the newest day.
                days = {j.posted_at.date() for j in page if j.posted_at}
                newest = max((j.posted_at.date() for j in jobs.values() if j.posted_at), default=None)
                if not days or newest is None or min(days) < newest:
                    break
        return ListResult(jobs=list(jobs.values()), complete=complete, total_reported=total, requests_made=requests)

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        """The list carries the text; this is for a job whose stored text was dropped."""
        if listing.description is not None:
            return JobDetails(description=listing.description)
        page, _hits = await self._page(fetcher, 0, 10, listing.job_id)
        found = next((j for j in page if j.job_id == listing.job_id and j.description), None)
        if found is None or found.description is None:
            raise ParseError("the search did not give this posting", url=listing.url)
        return JobDetails(description=found.description)

    async def check_open(self, fetcher: Fetcher, source: Source, listing: JobListing) -> bool | None:
        """Is the posting still there? Asked by the background step, from the posting's own page."""
        resp = await fetcher.get(listing.url)
        if resp.status in (404, 410):
            return False
        return True if resp.status == 200 else None

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        try:
            page, hits = await self._page(fetcher, 0, 5)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if not page:
            return ProbeResult(ok=False, reason="no open postings", job_count=0)
        return ProbeResult(ok=True, job_count=hits, sample_titles=[j.title for j in page], board_name="Amazon",
                           evidence=f"{HOST}: {hits} US postings")


def _listing(r: Any, url: str) -> JobListing:
    expect(r, dict, "job", url)
    job_id = str(require(r, "id_icims", url))
    parts = []
    for key in _TEXTS:
        body = html_to_text(r[key]) if isinstance(r.get(key), str) and r[key].strip() else ""
        if body:
            parts.append(f"{_HEADINGS[key]}\n{body}" if key in _HEADINGS else body)
    path = text(r.get("job_path"))
    where = text(r.get("normalized_location")) or place(r.get("city"), r.get("state"), "United States")
    return JobListing(
        job_id=job_id, title=text(require(r, "title", url)),
        url=f"https://{HOST}{path}" if path.startswith("/") else f"https://{HOST}/en/jobs/{job_id}",
        locations=[where] if where else [], countries=[iso2(r.get("country_code")) or "US"],
        posted_at=_date(r.get("posted_date")), employment_type=normalise_employment(text(r.get("job_schedule_type")) or None),
        department=text(r.get("job_category")) or None, description="\n\n".join(parts) or None)
