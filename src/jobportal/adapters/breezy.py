"""Breezy HR career sites: GET <company>.breezy.hr/json.

ats_id is the subdomain. One request gives every posting with its date, without the text; the posting's own page
carries it as schema.org JobPosting data on most boards.
"""
from __future__ import annotations

from ..errors import ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import JobDetails, JobListing, Source
from . import register
from ._common import expect, load_json, normalise_employment, require, unique
from ._simple import SimpleBoardAdapter, check_status, iso2, parts_of, place, soft_date, subdomain, text
from .generic import extract_job_postings, posting_description, posting_to_details

_NOT_COMPANIES = frozenset({"www", "app", "api", "help", "support", "assets", "assets-cdn", "cdn", "gallery", "status", "developer"})


@register
class BreezyAdapter(SimpleBoardAdapter):
    family = "breezy"
    has_posted_date = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        return subdomain(parts_of(url)[1], "breezy.hr", _NOT_COMPANIES)

    def list_url(self, ats_id: str) -> str:
        return f"https://{ats_id}.breezy.hr/json"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        jobs, name = [], None
        for r in expect(load_json(resp), list, "postings", resp.url):
            expect(r, dict, "posting", resp.url)
            name = name or text(r.get("company")) or None
            raw = r.get("locations")
            spots = [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) and raw else \
                [r["location"]] if isinstance(r.get("location"), dict) else []
            places = [place(x.get("city"), x.get("state"), x.get("country")) or text(x) for x in spots]
            codes = [iso2(x["country"].get("id")) or iso2(x["country"]) for x in spots if isinstance(x.get("country"), dict)]
            job_id = str(require(r, "id", resp.url))
            jobs.append(JobListing(
                job_id=job_id, title=text(require(r, "name", resp.url)),
                url=text(r.get("url")) or f"https://{ats_id}.breezy.hr/p/{text(r.get('friendly_id')) or job_id}",
                locations=unique([p for p in places if p]), countries=unique([c for c in codes if c]),
                posted_at=soft_date(r.get("published_date")),
                employment_type=normalise_employment(text(r.get("type")) or None),
                workplace="remote" if any(x.get("is_remote") is True for x in spots) else None,
                department=text(r.get("department")) or None))
        return jobs, name

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(listing.url)
        check_status(resp, self.family, "details")
        postings = extract_job_postings(resp.text)
        if not postings or not posting_description(postings[0]):
            raise ParseError("job page has no JobPosting structured data", url=resp.url)
        details = posting_to_details(postings[0], resp.url)
        details.extra.pop("delayed_source", None)      # that mark is for sitemap sources; this list is current
        return details
