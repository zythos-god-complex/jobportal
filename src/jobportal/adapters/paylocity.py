"""Paylocity boards: recruiting.paylocity.com/recruiting/jobs/All/<guid>, a page that carries every job in one object
(`window.pageData = {"ModuleTitle": ..., "Jobs": [...]};`).

ats_id is the guid. A retired board still answers 200, only without that object: that is reported as "not found".
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..errors import FetchError, ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import JobDetails, JobListing, Source
from . import register
from ._common import expect, html_to_text, require
from ._simple import SimpleBoardAdapter, check_status, iso2, parts_of, place, soft_date, text
from .generic import extract_job_postings, posting_description

_HOST = "recruiting.paylocity.com"
_GUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)
_PAGE_DATA = re.compile(r"window\.pageData\s*=\s*(?=\{)")


@register
class PaylocityAdapter(SimpleBoardAdapter):
    family = "paylocity"
    has_posted_date = True
    expect_json = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        p, host, segs = parts_of(url)
        found = _GUID.search(p.path) if host == _HOST and "all" in [s.lower() for s in segs] else None
        return found.group(0).lower() if found else None

    def list_url(self, ats_id: str) -> str:
        return f"https://{_HOST}/recruiting/jobs/All/{ats_id}"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        markup = resp.text
        found = _PAGE_DATA.search(markup)
        if found is None:
            raise FetchError("paylocity: the board is gone (page without job data)", url=resp.url, status=404)
        try:
            data, _end = json.JSONDecoder().raw_decode(markup, found.end())
        except ValueError as e:
            raise ParseError("the page's job data is not valid JSON", url=resp.url) from e
        expect(data, dict, "pageData", resp.url)
        jobs = []
        for r in expect(data.get("Jobs"), list, "'Jobs'", resp.url):
            expect(r, dict, "job", resp.url)
            if r.get("IsInternal") is True:
                continue
            job_id = str(require(r, "JobId", resp.url))
            raw: Any = r.get("JobLocation")
            address = raw if isinstance(raw, dict) else {}
            # LocationName is whatever the employer calls the site ("Public Works"), not a place.
            where, country = place(address.get("City"), address.get("State"), address.get("Country")), iso2(address.get("Country"))
            body = r.get("Description") or r.get("JobDescription")
            jobs.append(JobListing(
                job_id=job_id, title=text(require(r, "JobTitle", resp.url)),
                url=f"https://{_HOST}/Recruiting/Jobs/Details/{job_id}",
                locations=[where] if where else [], countries=[country] if country else [],
                posted_at=soft_date(r.get("PublishedDate")), workplace="remote" if r.get("IsRemote") is True else None,
                department=text(r.get("HiringDepartment")) or None,
                description=html_to_text(body) or None if isinstance(body, str) else None))
        return jobs, text(data.get("ModuleTitle")) or None

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(listing.url)
        check_status(resp, self.family, "details")
        postings = extract_job_postings(resp.text)
        description = posting_description(postings[0]) if postings else None
        if not description:
            raise ParseError("job page has no JobPosting structured data", url=resp.url)
        return JobDetails(description=description)      # date and place are already known from the list
