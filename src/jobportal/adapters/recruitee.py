"""Recruitee career sites: GET <company>.recruitee.com/api/offers/.

ats_id is the subdomain. One request gives every published offer with its text and publication time
("2026-10-03 09:12:33 UTC").
"""
from __future__ import annotations

from typing import Any

from ..fetch.types import HttpResponse
from ..models import JobListing
from . import register
from ._common import expect, html_to_text, load_json, require, unique
from ._simple import SimpleBoardAdapter, iso2, parts_of, place, soft_date, subdomain, text

_NOT_COMPANIES = frozenset({"www", "app", "api", "docs", "help", "support", "careers", "assets", "cdn", "status", "jobs"})
_TYPES = (("fulltime", "full_time"), ("parttime", "part_time"), ("intern", "internship"), ("trainee", "internship"),
          ("freelance", "contract"), ("contract", "contract"), ("temporary", "temporary"))


def _employment(code: Any) -> str | None:
    """"fulltime_permanent" and the like."""
    low = text(code).lower().replace("_", "").replace("-", "").replace(" ", "")
    return next((kind for start, kind in _TYPES if low.startswith(start)), None)


@register
class RecruiteeAdapter(SimpleBoardAdapter):
    family = "recruitee"
    has_posted_date = True
    description_in_list = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        return subdomain(parts_of(url)[1], "recruitee.com", _NOT_COMPANIES)

    def list_url(self, ats_id: str) -> str:
        return f"https://{ats_id}.recruitee.com/api/offers/"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        data = expect(load_json(resp), dict, "response", resp.url)
        jobs, name = [], None
        for r in expect(data.get("offers"), list, "'offers'", resp.url):
            expect(r, dict, "offer", resp.url)
            if text(r.get("status")) not in ("", "published"):
                continue
            name = name or text(r.get("company_name")) or None
            raw = r.get("locations")
            spots = [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []
            places = [place(x.get("city"), x.get("state"), x.get("country")) for x in spots] or \
                [text(r.get("location")) or place(r.get("city"), r.get("country"))]
            codes = [iso2(x.get("country_code")) or iso2(x.get("country")) for x in spots] or \
                [iso2(r.get("country_code")) or iso2(r.get("country"))]
            offer_id = str(require(r, "id", resp.url))
            parts = [html_to_text(r[k]) for k in ("description", "requirements") if isinstance(r.get(k), str) and r[k].strip()]
            jobs.append(JobListing(
                job_id=offer_id, title=text(require(r, "title", resp.url)),
                url=text(r.get("careers_url")) or f"https://{ats_id}.recruitee.com/o/{text(r.get('slug')) or offer_id}",
                locations=unique([p for p in places if p]), countries=unique([c for c in codes if c]),
                posted_at=soft_date(r.get("published_at")) or soft_date(r.get("created_at")),
                employment_type=_employment(r.get("employment_type_code")),
                workplace="hybrid" if r.get("hybrid") is True else "remote" if r.get("remote") is True else None,
                department=text(r.get("department")) or None, description="\n\n".join(p for p in parts if p) or None))
        return jobs, name
