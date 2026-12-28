"""Gem job boards: GET api.gem.com/job_board/v0/<board>/job_posts/ (documented: api.gem.com/job_board/v0/reference).

ats_id is the board, "acme" for jobs.gem.com/acme. One request gives every post with its text and first publication.
"""
from __future__ import annotations

from urllib.parse import quote

from ..fetch.types import HttpResponse
from ..models import JobListing
from . import register
from ._common import (
    clean_text,
    country_from_location,
    expect,
    html_to_text,
    load_json,
    normalise_employment,
    normalise_workplace,
    require,
    unique,
)
from ._simple import SimpleBoardAdapter, parts_of, soft_date, text


@register
class GemAdapter(SimpleBoardAdapter):
    family = "gem"
    has_posted_date = True
    description_in_list = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        _p, host, segs = parts_of(url)
        if host == "jobs.gem.com":
            return segs[0] if segs and "." not in segs[0] and segs[0] not in ("api", "static", "assets", "_next") else None
        if host == "api.gem.com" and segs[:2] == ["job_board", "v0"] and len(segs) > 2 and "." not in segs[2]:
            return segs[2] if segs[2] != "reference" else None
        return None

    def list_url(self, ats_id: str) -> str:
        return f"https://api.gem.com/job_board/v0/{quote(ats_id, safe='')}/job_posts/"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        jobs = []
        for r in expect(load_json(resp), list, "job posts", resp.url):
            expect(r, dict, "job post", resp.url)
            offices = r.get("offices")
            places = unique([p for p in [text(r.get("location")),
                                         *(text(o) for o in (offices if isinstance(offices, list) else []))] if p])
            depts = r.get("departments")
            plain, html = r.get("content_plain"), r.get("content")
            description = clean_text(plain) if isinstance(plain, str) and plain.strip() else \
                html_to_text(html) if isinstance(html, str) and html.strip() else None
            post_id = str(require(r, "id", resp.url))
            jobs.append(JobListing(
                job_id=post_id, title=text(require(r, "title", resp.url)),
                url=text(r.get("absolute_url")) or f"https://jobs.gem.com/{ats_id}/{post_id}",
                locations=places, countries=unique([c for c in (country_from_location(p) for p in places) if c]),
                posted_at=soft_date(r.get("first_published_at")) or soft_date(r.get("created_at")),
                group_key=text(r.get("internal_job_id")) or None,
                employment_type=normalise_employment(text(r.get("employment_type")) or None),
                workplace=normalise_workplace(text(r.get("location_type")) or None),
                department=text(depts[0]) or None if isinstance(depts, list) and depts else None,
                description=description or None))
        return jobs, None
