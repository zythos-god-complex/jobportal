"""Rippling ATS job boards: GET api.rippling.com/platform/api/ats/v1/board/<board>/jobs.

ats_id is the board, "acme" for ats.rippling.com/acme/jobs. The list has five fields (uuid, name, department, url,
workLocation) and one entry per place, so entries are merged by uuid. It gives no date; the job's own record
(.../jobs/<uuid>) has createdOn, the description in two parts (company, role), workLocations and employmentType.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..errors import ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import JobDetails, JobListing, Source
from . import register
from ._common import country_from_location, expect, html_to_text, load_json, normalise_employment, require, unique
from ._simple import SimpleBoardAdapter, check_status, parts_of, soft_date, text, without_locale


def _workplace(label: str) -> str | None:
    low = label.lower()
    return "remote" if "remote" in low else "hybrid" if "hybrid" in low else None


@register
class RipplingAdapter(SimpleBoardAdapter):
    family = "rippling"
    has_posted_date = False          # only in the details

    @classmethod
    def detect(cls, url: str) -> str | None:
        _p, host, segs = parts_of(url)
        if host == "api.rippling.com" and segs[:5] == ["platform", "api", "ats", "v1", "board"] and len(segs) > 5:
            return segs[5]
        if host != "ats.rippling.com":
            return None
        if segs[:1] == ["api"]:
            return segs[3] if len(segs) > 3 and segs[2] == "board" else None
        segs = without_locale(segs)
        return segs[0] if segs and segs[0] not in ("_next", "static", "assets") and "." not in segs[0] else None

    def list_url(self, ats_id: str) -> str:
        return f"https://api.rippling.com/platform/api/ats/v1/board/{quote(ats_id, safe='')}/jobs"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        jobs = []
        for r in expect(load_json(resp), list, "jobs", resp.url):
            expect(r, dict, "job", resp.url)
            where = text(r.get("workLocation"))
            country = country_from_location(where) if where else None
            uuid = str(require(r, "uuid", resp.url))
            jobs.append(JobListing(
                job_id=uuid, title=text(require(r, "name", resp.url)),
                url=text(r.get("url")) or f"https://ats.rippling.com/{ats_id}/jobs/{uuid}",
                locations=[where] if where else [], countries=[country] if country else [],
                workplace=_workplace(where), department=text(r.get("department")) or None))
        return jobs, None

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(f"{self.list_url(source.ats_id)}/{quote(listing.job_id, safe='')}", expect_json=True)
        check_status(resp, self.family, "details")
        data = expect(load_json(resp), dict, "job", resp.url)
        raw: Any = data.get("description")
        parts = [raw.get("role"), raw.get("company")] if isinstance(raw, dict) else [raw]
        description = "\n\n".join(html_to_text(p) for p in parts if isinstance(p, str) and p.strip())
        if not description:
            raise ParseError("job record has no description", url=resp.url)
        places = data.get("workLocations")
        names = unique([n for n in (text(p) for p in places) if n]) if isinstance(places, list) else []
        return JobDetails(description=description, posted_at=soft_date(data.get("createdOn")), locations=names or None,
                          employment_type=normalise_employment(text(data.get("employmentType")) or None))
