"""Eightfold AI career sites: the "PCSX" JSON endpoints the site itself calls.

ats_id is "host|domain": the host serving the career site API (<company>.eightfold.ai, or the company's own host such
as apply.careers.microsoft.com) and the Eightfold "domain" parameter (usually the company's web domain, e.g.
"nvidia.eightfold.ai|nvidia.com", "apply.careers.microsoft.com|microsoft.com"). A bare host is accepted and the domain
guessed as "<first label>.com"; probe() verifies it.

Verified live (nvidia.eightfold.ai, apply.careers.microsoft.com; robots.txt allows /api/pcsx):
  GET /api/pcsx/search?domain=D&query=&start=N&sort_by=timestamp -> {"data": {"count": total, "positions": [...]}}
  10 positions per page (a num parameter broke the response, so none is sent); newest first by postedTs (epoch seconds,
  day granularity on some tenants). Each position: id, displayJobId, name, locations[], standardizedLocations[]
  ("FR", "Redmond, WA, US"), postedTs, department, workLocationOption (remote_local / onsite / ...), positionUrl.
  GET /api/pcsx/position_details?position_id=ID&domain=D&hl=en -> {"data": {"jobDescription": html, "location",
  "efcustomTextTimeType": ["Full time"], "publicUrl", ...}}.
The older /api/apply/v2/jobs endpoint answered 403 {"message": "Not authorized for PCSX"} on all three tenants tried
(nvidia, starbucks, microsoft), so it is not used. A tenant that disables PCSX gets that 403, which the fetcher raises
as BlockedError.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time
from typing import Any
from urllib.parse import parse_qs, urlparse

from ..errors import FetchError, ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import (
    ConditionalState,
    JobDetails,
    JobListing,
    ListResult,
    ProbeResult,
    Source,
)
from . import register
from ._common import (
    country_to_iso2,
    expect,
    html_to_text,
    load_json,
    normalise_employment,
    parse_epoch_ms,
    require,
    unique,
)
from .base import Adapter

MAX_PAGES = 600  # 6,000 jobs; beyond that the listing is reported incomplete
_API_PREFIXES = ("/api/pcsx", "/api/apply", "/careers")


def parse_ats_id(ats_id: str) -> tuple[str, str]:
    host, sep, domain = ats_id.partition("|")
    host = host.strip().lower()
    if not host:
        raise ValueError(f"eightfold ats_id must be 'host|domain', got {ats_id!r}")
    return host, domain.strip() if sep and domain.strip() else f"{host.split('.')[0]}.com"


def _search_url(host: str) -> str:
    return f"https://{host}/api/pcsx/search"


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"eightfold {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _data(resp: HttpResponse) -> dict[str, Any]:
    body = expect(load_json(resp), dict, "response", resp.url)
    if body.get("status") not in (None, 200):
        raise ParseError(f"eightfold reports status {body.get('status')!r}", url=resp.url)
    return expect(body.get("data"), dict, "'data'", resp.url)


def _page(resp: HttpResponse) -> tuple[list[Any], int]:
    data = _data(resp)
    positions = expect(data.get("positions"), list, "'positions'", resp.url)
    count = data.get("count")
    if not isinstance(count, int):
        raise ParseError("response has no integer 'count'", url=resp.url)
    return positions, count


def _params(domain: str, start: int) -> dict[str, Any]:
    return {"domain": domain, "query": "", "start": start, "sort_by": "timestamp"}


@register
class EightfoldAdapter(Adapter):
    family = "eightfold"
    whole_list = False
    newest_first = True
    has_posted_date = True
    description_in_list = False
    list_cap = MAX_PAGES * 10     # ten a page, and that cannot be raised

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        domain = (parse_qs(p.query).get("domain") or [""])[0].strip().lower()
        if host.endswith(".eightfold.ai") and host != "www.eightfold.ai":
            return f"{host}|{domain}" if domain else host
        if domain and "." in domain and p.path.lower().startswith(_API_PREFIXES):
            return f"{host}|{domain}"
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        """Source.params "stop_before" (YYYY-MM-DD, set by the pipeline for a first look) ends the reading at the
        first page whose postings are all older than that day."""
        host, domain = parse_ats_id(source.ats_id)
        stop = source.params.get("stop_before")
        stop_before = date.fromisoformat(stop) if stop else None
        jobs: list[JobListing] = []
        seen_ids: set[str] = set()
        start, requests = 0, 0
        while True:
            resp = await fetcher.get(_search_url(host), params=_params(domain, start), expect_json=True)
            requests += 1
            _check_status(resp, "list")
            positions, total = _page(resp)
            page = [_listing(r, host, resp.url) for r in positions]
            for job in page:
                if job.job_id not in seen_ids:
                    seen_ids.add(job.job_id)
                    jobs.append(job)
            start += len(page)
            if not page or start >= total:
                return ListResult(jobs=jobs, complete=True, total_reported=total, requests_made=requests)
            if stop_before is not None and all(j.posted_at is not None and j.posted_at.date() < stop_before for j in page):
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if page and all(is_seen(j.job_id) for j in page):
                # Tenants with day-granular timestamps (midnight) leave same-day rows unordered: stop only once the
                # page has left the newest day. Exact timestamps keep the plain stop-at-seen rule.
                stamps = [j.posted_at for j in page if j.posted_at]
                day_granular = bool(stamps) and len(stamps) == len(page) and all(t.time() == time(0) for t in stamps)
                newest = max((j.posted_at.date() for j in jobs if j.posted_at), default=None)
                if not day_granular or newest is None or min(t.date() for t in stamps) < newest:
                    return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if requests >= MAX_PAGES:
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        host, domain = parse_ats_id(source.ats_id)
        resp = await fetcher.get(_search_url(host), params=_params(domain, 0), expect_json=True)
        if resp.status in (400, 404):
            return ProbeResult(ok=False, reason=f"site not found (HTTP {resp.status})")
        try:
            _check_status(resp, "probe")
            positions, total = _page(resp)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if total == 0 or not positions:
            return ProbeResult(ok=False, reason="no open positions for this domain", job_count=0)
        titles = [r["name"] for r in positions[:5] if isinstance(r, dict) and isinstance(r.get("name"), str)]
        return ProbeResult(ok=True, job_count=total, sample_titles=titles, evidence=f"{host} domain {domain}: {total} positions")

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        host, domain = parse_ats_id(source.ats_id)
        params = {"position_id": listing.job_id, "domain": domain, "hl": "en"}
        resp = await fetcher.get(f"https://{host}/api/pcsx/position_details", params=params, expect_json=True)
        _check_status(resp, "details")
        d = _data(resp)
        raw = d.get("jobDescription")
        if not isinstance(raw, str) or not raw.strip():
            raise ParseError("position has no 'jobDescription'", url=resp.url)
        description = html_to_text(raw)
        if not description:
            raise ParseError("position description is empty", url=resp.url)
        locations = unique([x for x in (d.get("locations") or []) if isinstance(x, str) and x]) if isinstance(d.get("locations"), list) else []
        if not locations and isinstance(d.get("location"), str) and d["location"]:
            locations = [d["location"]]
        time_type = d.get("efcustomTextTimeType")
        time_type = time_type[0] if isinstance(time_type, list) and time_type else time_type
        extra = {"public_url": d["publicUrl"]} if isinstance(d.get("publicUrl"), str) and d["publicUrl"] else {}
        return JobDetails(
            description=description,
            posted_at=_posted(d),
            locations=locations or None,
            countries=_countries(d.get("standardizedLocations")) or None,
            employment_type=normalise_employment(time_type) if isinstance(time_type, str) else None,
            workplace=_workplace(d.get("workLocationOption")),
            extra=extra,
        )


def _posted(r: dict[str, Any]) -> datetime | None:
    ts = r.get("postedTs")
    if ts in (None, ""):
        return None
    try:
        return parse_epoch_ms(int(ts) * 1000)
    except (TypeError, ValueError) as e:
        raise ParseError(f"bad postedTs {ts!r}") from e


def _countries(standardized: Any) -> list[str]:
    """'FR', 'SP,BR', 'Redmond, WA, US' -> ISO2 of the last comma-separated part when it is a country."""
    if not isinstance(standardized, list):
        return []
    out = [country_to_iso2(s.rsplit(",", 1)[-1]) for s in standardized if isinstance(s, str) and s.strip()]
    return unique([c for c in out if c])


def _workplace(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    v = value.lower()
    if "remote" in v:
        return "remote"
    if "hybrid" in v:
        return "hybrid"
    if "onsite" in v or "on_site" in v or "office" in v:
        return "onsite"
    return None


def _listing(r: Any, host: str, url: str) -> JobListing:
    expect(r, dict, "position", url)
    job_id = str(require(r, "id", url))
    position_url = r.get("positionUrl")
    locations = r.get("locations")
    extra: dict[str, Any] = {}
    for key in ("displayJobId", "atsJobId"):
        if r.get(key):
            extra[key] = str(r[key])
    return JobListing(
        job_id=job_id,
        title=str(require(r, "name", url)),
        url=f"https://{host}{position_url}" if isinstance(position_url, str) and position_url.startswith("/") else f"https://{host}/careers/job/{job_id}",
        locations=unique([x for x in locations if isinstance(x, str) and x]) if isinstance(locations, list) else [],
        countries=_countries(r.get("standardizedLocations")),
        posted_at=_posted(r),
        workplace=_workplace(r.get("workLocationOption")),
        department=r.get("department") or None,
        extra=extra,
    )
