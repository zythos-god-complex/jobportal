"""Pinpoint career sites: GET <company>.pinpointhq.com/postings.json (documented: developers.pinpointhq.com).

ats_id is the subdomain. One request gives every posting with its text. It gives no date, so new postings are known only
by their id.
"""
from __future__ import annotations

from ..fetch.types import HttpResponse
from ..models import JobListing
from . import register
from ._common import country_from_location, expect, html_to_text, load_json, normalise_employment, normalise_workplace, require
from ._simple import SimpleBoardAdapter, parts_of, place, subdomain, text

_NOT_COMPANIES = frozenset({"www", "app", "api", "help", "developers", "cdn", "assets", "status", "support"})
_TEXTS = ("description", "key_responsibilities", "skills_knowledge_expertise", "benefits")


@register
class PinpointAdapter(SimpleBoardAdapter):
    family = "pinpoint"
    has_posted_date = False
    description_in_list = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        return subdomain(parts_of(url)[1], "pinpointhq.com", _NOT_COMPANIES)

    def list_url(self, ats_id: str) -> str:
        return f"https://{ats_id}.pinpointhq.com/postings.json"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        data = expect(load_json(resp), dict, "response", resp.url)
        jobs = []
        for r in expect(data.get("data"), list, "'data'", resp.url):
            expect(r, dict, "posting", resp.url)
            loc = r.get("location") if isinstance(r.get("location"), dict) else {}
            where = place(loc.get("city"), loc.get("province")) or text(loc)
            country = country_from_location(where) if where else None
            job = r.get("job") if isinstance(r.get("job"), dict) else {}
            parts = [html_to_text(r[k]) for k in _TEXTS if isinstance(r.get(k), str) and r[k].strip()]
            posting_id = str(require(r, "id", resp.url))
            url, path = text(r.get("url")), text(r.get("path"))
            if not url.startswith("https://"):
                url = f"https://{ats_id}.pinpointhq.com" + (path if path.startswith("/") else f"/en/postings/{posting_id}")
            jobs.append(JobListing(
                job_id=posting_id, title=text(require(r, "title", resp.url)), url=url,
                locations=[where] if where else [], countries=[country] if country else [],
                employment_type=normalise_employment(text(r.get("employment_type")) or None),
                workplace=normalise_workplace(text(r.get("workplace_type")) or None),
                department=text(job.get("department")) or None, description="\n\n".join(p for p in parts if p) or None))
        return jobs, None
