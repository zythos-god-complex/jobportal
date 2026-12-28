"""Workable hosted job boards: GET apply.workable.com/api/v1/widget/accounts/<account>?details=true.

ats_id is the account, "acme" for apply.workable.com/acme. One request gives every job with its text, and the account's
real name. (Until 2026-12-28 this reader paged through a different endpoint that nobody had seen working.) Never probe
account names by guessing: the host blocks a visitor for hours after repeated 404s.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from ..fetch.types import HttpResponse
from ..models import JobListing
from . import register
from ._common import expect, html_to_text, load_json, normalise_employment, require, unique
from ._simple import SimpleBoardAdapter, iso2, parts_of, place, soft_date, text

_NOT_ACCOUNTS = {"api", "j", "assets", "static", "robots.txt", "favicon.ico", "sitemap.xml"}
_NOT_SUBDOMAINS = {"www", "apply", "resources", "help", "jobs", "blog", "careers-page"}


@register
class WorkableAdapter(SimpleBoardAdapter):
    family = "workable"
    has_posted_date = True
    description_in_list = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        _p, host, parts = parts_of(url)
        if host == "apply.workable.com":
            if parts[:1] == ["api"]:
                return parts[parts.index("accounts") + 1] if "accounts" in parts[:-1] else None
            return parts[0] if parts and parts[0].lower() not in _NOT_ACCOUNTS else None
        if host.endswith(".workable.com"):
            sub = host[: -len(".workable.com")]
            return sub if sub and "." not in sub and sub not in _NOT_SUBDOMAINS else None
        return None

    def list_url(self, ats_id: str) -> str:
        return f"https://apply.workable.com/api/v1/widget/accounts/{quote(ats_id, safe='')}?details=true"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        data = expect(load_json(resp), dict, "response", resp.url)
        jobs = []
        for r in expect(data.get("jobs"), list, "'jobs'", resp.url):
            expect(r, dict, "job", resp.url)
            code = str(require(r, "shortcode", resp.url))
            places, countries = _places(r)
            body = r.get("description")
            jobs.append(JobListing(
                job_id=code, title=text(require(r, "title", resp.url)),
                url=text(r.get("url")) or f"https://apply.workable.com/{quote(ats_id, safe='')}/j/{code}/",
                locations=places, countries=countries,
                posted_at=soft_date(r.get("published_on")) or soft_date(r.get("created_at")),
                employment_type=normalise_employment(text(r.get("employment_type")) or None),
                workplace="remote" if r.get("telecommuting") is True else None,
                department=text(r.get("department")) or None,
                description=html_to_text(body) or None if isinstance(body, str) else None))
        return jobs, text(data.get("name")) or None


def _places(r: dict[str, Any]) -> tuple[list[str], list[str]]:
    raw = r.get("locations")
    spots = [x for x in raw if isinstance(x, dict) and x.get("hidden") is not True] if isinstance(raw, list) else []
    if spots:
        return (unique([p for p in (place(x.get("city"), x.get("region"), x.get("country")) for x in spots) if p]),
                unique([c for c in (iso2(x.get("countryCode")) or iso2(x.get("country")) for x in spots) if c]))
    where, country = place(r.get("city"), r.get("state"), r.get("country")), iso2(r.get("country"))
    return [where] if where else [], [country] if country else []
