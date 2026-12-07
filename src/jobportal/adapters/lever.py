"""Lever public postings API (whole list in one request, descriptions included, own creation time)."""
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
    country_from_location,
    country_to_iso2,
    expect,
    html_to_text,
    load_json,
    make_ats_id,
    normalise_employment,
    normalise_workplace,
    parse_ats_id,
    parse_epoch_ms,
    require,
    unique,
)
from .base import Adapter

_HOSTS = {"jobs.lever.co": False, "jobs.eu.lever.co": True}
_API_HOSTS = {"api.lever.co": False, "api.eu.lever.co": True}


def _api(eu: bool, site: str) -> str:
    return f"https://{'api.eu.lever.co' if eu else 'api.lever.co'}/v0/postings/{site}"


def _fetch(fetcher: Fetcher, eu: bool, site: str, etag: str | None = None) -> Any:
    return fetcher.get(_api(eu, site), params={"mode": "json"}, etag=etag, expect_json=True)


def _check_status(resp: HttpResponse) -> None:
    if resp.status != 200:
        raise FetchError(f"lever list: HTTP {resp.status}", url=resp.url, status=resp.status)


@register
class LeverAdapter(Adapter):
    family = "lever"
    whole_list = True
    newest_first = False
    has_posted_date = True
    description_in_list = True

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        parts = [s for s in p.path.split("/") if s]
        if host in _HOSTS:
            return make_ats_id(parts[0], _HOSTS[host]) if parts else None
        if host in _API_HOSTS and parts[:2] == ["v0", "postings"] and len(parts) >= 3:
            return make_ats_id(parts[2], _API_HOSTS[host])
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        eu, site = parse_ats_id(source.ats_id)
        resp = await _fetch(fetcher, eu, site, state.etag if state else None)
        if resp.not_modified:
            return ListResult(not_modified=True, state=state or ConditionalState(), requests_made=1)
        _check_status(resp)
        raw = expect(load_json(resp), list, "postings", resp.url)
        jobs = [_listing(p, resp.url) for p in raw]
        return ListResult(jobs=jobs, state=ConditionalState(etag=resp.etag), total_reported=len(jobs), requests_made=1)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        eu, site = parse_ats_id(source.ats_id)
        resp = await _fetch(fetcher, eu, site)
        if resp.status == 404:
            return ProbeResult(ok=False, reason="site not found")
        try:
            _check_status(resp)
            raw = expect(load_json(resp), list, "postings", resp.url)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if not raw:
            return ProbeResult(ok=False, reason="site has no open postings", job_count=0)
        titles = [p["text"] for p in raw[:5] if isinstance(p, dict) and isinstance(p.get("text"), str)]
        # Lever exposes no company name; belonging is judged by the caller from the hosted URLs.
        urls = [p["hostedUrl"] for p in raw[:3] if isinstance(p, dict) and isinstance(p.get("hostedUrl"), str)]
        return ProbeResult(ok=True, job_count=len(raw), sample_titles=titles, evidence=f"{len(raw)} postings, e.g. {', '.join(urls)}")


def _listing(p: Any, url: str) -> JobListing:
    expect(p, dict, "posting", url)
    cats = p.get("categories")
    cats = cats if isinstance(cats, dict) else {}
    locations = _locations(cats)
    return JobListing(
        job_id=str(require(p, "id", url)),
        title=require(p, "text", url),
        url=require(p, "hostedUrl", url),
        locations=locations,
        countries=_countries(locations, p.get("country")),
        posted_at=parse_epoch_ms(p.get("createdAt")),
        employment_type=normalise_employment(cats.get("commitment")),
        workplace=normalise_workplace(p.get("workplaceType")),
        department=cats.get("team") or None,
        description=_description(p),
    )


def _locations(cats: dict[str, Any]) -> list[str]:
    everywhere = cats.get("allLocations")
    if isinstance(everywhere, list) and everywhere:
        return unique([str(x) for x in everywhere if x])
    return [cats["location"]] if cats.get("location") else []


def _countries(locations: list[str], country: Any) -> list[str]:
    """The posting-level country is authoritative for the primary location; other locations are read from their names."""
    primary = country_to_iso2(country) if isinstance(country, str) else None
    found = [c for c in (country_from_location(loc) for loc in locations[1:]) if c]
    return unique(([primary] if primary else []) + found)


def _description(p: dict[str, Any]) -> str:
    """Intro + requirement sections (the 'lists') + closing text, so requirement wording is not lost."""
    parts = [clean_text(p.get("descriptionPlain") or "")]
    for sec in p.get("lists") or []:
        if isinstance(sec, dict):
            parts.append(f"{clean_text(sec.get('text') or '')}\n{html_to_text(sec.get('content') or '')}".strip())
    parts.append(clean_text(p.get("additionalPlain") or ""))
    return "\n\n".join(x for x in parts if x)
