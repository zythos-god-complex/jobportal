"""Ashby public posting API (whole list with descriptions inline; NOT the jobs.ashbyhq.com/api/ host, robots disallows it)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from ..errors import FetchError, ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import ConditionalState, JobListing, ListResult, ProbeResult, Source
from . import register
from ._common import (
    clean_text,
    country_to_iso2,
    expect,
    html_to_text,
    load_json,
    normalise_employment,
    normalise_workplace,
    parse_iso,
    require,
    unique,
)
from .base import Adapter


def _url(org: str) -> str:
    return f"https://api.ashbyhq.com/posting-api/job-board/{org}"


def _fetch(fetcher: Fetcher, org: str, etag: str | None = None) -> Any:
    return fetcher.get(_url(org), params={"includeCompensation": "true"}, etag=etag, expect_json=True)


def _check_status(resp: HttpResponse) -> None:
    if resp.status != 200:
        raise FetchError(f"ashby list: HTTP {resp.status}", url=resp.url, status=resp.status)


@register
class AshbyAdapter(Adapter):
    family = "ashby"
    whole_list = True
    newest_first = False
    has_posted_date = True
    description_in_list = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        parts = [s for s in p.path.split("/") if s]
        if host == "jobs.ashbyhq.com":
            return parts[0] if parts and parts[0] != "api" else None
        if host == "api.ashbyhq.com" and parts[:2] == ["posting-api", "job-board"] and len(parts) >= 3:
            return parts[2]
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        resp = await _fetch(fetcher, source.ats_id, state.etag if state else None)
        if resp.not_modified:
            return ListResult(not_modified=True, state=state or ConditionalState(), requests_made=1)
        _check_status(resp)
        raw = _raw_jobs(resp)
        jobs = [_listing(j, resp.url) for j in raw if not (isinstance(j, dict) and j.get("isListed") is False)]
        return ListResult(jobs=jobs, state=ConditionalState(etag=resp.etag), total_reported=len(jobs), requests_made=1)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        resp = await _fetch(fetcher, source.ats_id)
        if resp.status == 404:
            return ProbeResult(ok=False, reason="job board not found")
        try:
            _check_status(resp)
            raw = _raw_jobs(resp)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if not raw:
            return ProbeResult(ok=False, reason="board has no open jobs", job_count=0)
        titles = [j["title"].strip() for j in raw[:5] if isinstance(j, dict) and isinstance(j.get("title"), str)]
        urls = [j["jobUrl"] for j in raw[:3] if isinstance(j, dict) and isinstance(j.get("jobUrl"), str)]
        return ProbeResult(ok=True, job_count=len(raw), sample_titles=titles, evidence=f"{len(raw)} jobs, e.g. {', '.join(urls)}")


def _raw_jobs(resp: HttpResponse) -> list[Any]:
    data = expect(load_json(resp), dict, "board", resp.url)
    return expect(data.get("jobs"), list, "'jobs'", resp.url)


def _listing(j: Any, url: str) -> JobListing:
    expect(j, dict, "job", url)
    places = _places(j)
    return JobListing(
        job_id=str(require(j, "id", url)),
        title=require(j, "title", url).strip(),
        url=require(j, "jobUrl", url),
        locations=unique([name for name, _ in places]),
        countries=unique([c for _, c in places if c]),
        posted_at=parse_iso(j.get("publishedAt")),
        employment_type=normalise_employment(j.get("employmentType")),
        workplace=normalise_workplace(j.get("workplaceType")),
        department=j.get("department") or None,
        description=_description(j),
    )


def _country_of(address: Any) -> str | None:
    postal = address.get("postalAddress") if isinstance(address, dict) else None
    name = postal.get("addressCountry") if isinstance(postal, dict) else None
    return country_to_iso2(name) if isinstance(name, str) else None


def _places(j: dict[str, Any]) -> list[tuple[str, str | None]]:
    """(location text, ISO2 country) for the primary location, then each secondary one."""
    places = [(j["location"], _country_of(j.get("address")))] if j.get("location") else []
    for sec in j.get("secondaryLocations") or []:
        if isinstance(sec, dict) and sec.get("location"):
            places.append((sec["location"], _country_of(sec.get("address"))))
    return places


def _description(j: dict[str, Any]) -> str:
    plain = j.get("descriptionPlain")
    if isinstance(plain, str) and plain.strip():
        return clean_text(plain)
    return html_to_text(j.get("descriptionHtml") or "")
