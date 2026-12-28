"""Teamtailor career sites: GET <host>/jobs.json, a JSON Feed with 100 items a page and a next_url.

ats_id is the host: "acme.teamtailor.com", "acme.na.teamtailor.com", or the company's own career domain. Every item
carries the text and a schema.org JobPosting under _jobposting; the feed's title is the company's name.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin, urlsplit

from ..errors import FetchError, ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import ConditionalState, JobListing, ListResult, ProbeResult, Source
from . import register
from ._common import expect, html_to_text, load_json, require
from ._simple import SimpleBoardAdapter, check_status, merged, parts_of, soft_date, text
from .generic import posting_employment, posting_places, posting_workplace

MAX_PAGES = 40
_NOT_COMPANIES = ("www.", "app.", "api.", "docs.", "support.", "help.", "status.", "career.", "scripts.", "assets.",
                  "images.", "media.", "tracking.", "email.", "go.", "partners.")


@register
class TeamtailorAdapter(SimpleBoardAdapter):
    family = "teamtailor"
    has_posted_date = True
    description_in_list = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        _p, host, _segs = parts_of(url)
        if not host.endswith(".teamtailor.com") or host.startswith(_NOT_COMPANIES) or "cdn" in host:
            return None
        return host if host.count(".") <= 3 else None

    def list_url(self, ats_id: str) -> str:
        return f"https://{ats_id}/jobs.json"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        data = expect(load_json(resp), dict, "feed", resp.url)
        items = expect(data.get("items"), list, "'items'", resp.url)
        return [_listing(r, resp.url) for r in items], text(data.get("title")) or None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        # No validators: "not modified" on the first page would say nothing about the others.
        jobs: list[JobListing] = []
        url, requests, complete = self.list_url(source.ats_id), 0, False
        while requests < MAX_PAGES:
            resp = await fetcher.get(url, expect_json=True)
            requests += 1
            check_status(resp, self.family, "list")
            page, _name = self.parse(resp, source.ats_id)
            jobs += page
            following = _next_url(resp)
            if following is None or not page:
                complete = following is None
                break
            url = following
        jobs = merged(jobs)
        return ListResult(jobs=jobs, complete=complete, total_reported=len(jobs) if complete else None, requests_made=requests)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        resp = await fetcher.get(self.list_url(source.ats_id), expect_json=True)
        if resp.status in (404, 410):
            return ProbeResult(ok=False, reason="career site has no job feed")
        try:
            check_status(resp, self.family, "probe")
            jobs, name = self.parse(resp, source.ats_id)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if not jobs:
            return ProbeResult(ok=False, reason="career site has no open jobs", job_count=0)
        return ProbeResult(ok=True, job_count=len(jobs), sample_titles=[j.title for j in jobs[:5]], board_name=name,
                           evidence=f"{source.ats_id}: {len(jobs)} jobs on the first page")


def _next_url(resp: HttpResponse) -> str | None:
    """The feed's next page, only on the same host."""
    raw = load_json(resp).get("next_url")
    if not isinstance(raw, str) or not raw.strip():
        return None
    url = urljoin(resp.url, raw.strip())
    here, there = urlsplit(resp.url), urlsplit(url)
    return url if there.scheme == "https" and there.hostname == here.hostname and url != resp.url else None


def _listing(r: Any, url: str) -> JobListing:
    expect(r, dict, "item", url)
    link = text(r.get("url")) or text(r.get("id"))
    raw = r.get("_jobposting")
    posting: dict[str, Any] = raw if isinstance(raw, dict) else {}
    locations, countries = posting_places(posting)
    html = r.get("content_html") or posting.get("description")
    return JobListing(
        job_id=str(require(r, "id", url)), title=text(require(r, "title", url)), url=link,
        locations=locations, countries=countries,
        posted_at=soft_date(r.get("date_published")) or soft_date(posting.get("datePosted")),
        employment_type=posting_employment(posting), workplace=posting_workplace(posting),
        description=html_to_text(html) or None if isinstance(html, str) else None)
