"""Greenhouse public job board API (whole list in one request, own first-published date)."""
from __future__ import annotations

from collections.abc import Callable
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
    expect,
    html_to_text,
    load_json,
    make_ats_id,
    parse_ats_id,
    parse_iso,
    require,
)
from .base import Adapter

_HOSTS = {"boards.greenhouse.io": False, "job-boards.greenhouse.io": False, "boards.eu.greenhouse.io": True, "job-boards.eu.greenhouse.io": True}
_NOT_TOKENS = {"embed", "v1", "api"}


def _api(eu: bool, token: str, tail: str = "") -> str:
    host = "boards-api.eu.greenhouse.io" if eu else "boards-api.greenhouse.io"
    return f"https://{host}/v1/boards/{token}{tail}"


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"{what}: HTTP {resp.status}", url=resp.url, status=resp.status)


@register
class GreenhouseAdapter(Adapter):
    family = "greenhouse"
    whole_list = True
    newest_first = False
    has_posted_date = True
    description_in_list = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        parts = [s for s in p.path.split("/") if s]
        if host in ("boards-api.greenhouse.io", "boards-api.eu.greenhouse.io"):
            token = parts[2] if len(parts) >= 3 and parts[:2] == ["v1", "boards"] else None
            return make_ats_id(token, host == "boards-api.eu.greenhouse.io") if token else None
        if host not in _HOSTS:
            return None
        if parts[:1] == ["embed"]:
            token = (parse_qs(p.query).get("for") or [None])[0]
        else:
            token = parts[0] if parts and parts[0] not in _NOT_TOKENS else None
        return make_ats_id(token, _HOSTS[host]) if token else None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        eu, token = parse_ats_id(source.ats_id)
        resp = await fetcher.get(_api(eu, token, "/jobs"), etag=state.etag if state else None, expect_json=True)
        if resp.not_modified:
            return ListResult(not_modified=True, state=state or ConditionalState(), requests_made=1)
        _check_status(resp, "greenhouse list")
        data = expect(load_json(resp), dict, "board", resp.url)
        jobs = [_listing(j, resp.url) for j in expect(data.get("jobs"), list, "'jobs'", resp.url)]
        meta = data.get("meta")
        total = meta.get("total") if isinstance(meta, dict) and isinstance(meta.get("total"), int) else None
        return ListResult(jobs=jobs, state=ConditionalState(etag=resp.etag), total_reported=total, requests_made=1)

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        eu, token = parse_ats_id(source.ats_id)
        resp = await fetcher.get(_api(eu, token, f"/jobs/{listing.job_id}"), expect_json=True)
        _check_status(resp, "greenhouse detail")
        data = expect(load_json(resp), dict, "job", resp.url)
        content = data.get("content")
        if not isinstance(content, str):
            raise ParseError("job detail has no 'content'", url=resp.url)
        return JobDetails(description=html_to_text(content), posted_at=parse_iso(data.get("first_published")))

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        eu, token = parse_ats_id(source.ats_id)
        resp = await fetcher.get(_api(eu, token, "/jobs"), expect_json=True)
        if resp.status == 404:
            return ProbeResult(ok=False, reason="board not found")
        try:
            _check_status(resp, "greenhouse probe")
            raw = expect(expect(load_json(resp), dict, "board", resp.url).get("jobs"), list, "'jobs'", resp.url)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        titles = [j["title"] for j in raw[:5] if isinstance(j, dict) and isinstance(j.get("title"), str)]
        name = await self._board_name(fetcher, eu, token, raw)
        if not raw:
            return ProbeResult(ok=False, reason="board has no open jobs", job_count=0, board_name=name)
        return ProbeResult(ok=True, job_count=len(raw), sample_titles=titles, board_name=name, evidence=f"{len(raw)} jobs on board '{name}'")

    async def _board_name(self, fetcher: Fetcher, eu: bool, token: str, raw: list[Any]) -> str | None:
        """Per-job company_name when present (free); otherwise the board endpoint (one more request)."""
        for j in raw:
            if isinstance(j, dict) and isinstance(j.get("company_name"), str):
                return j["company_name"]
        resp = await fetcher.get(_api(eu, token), expect_json=True)
        if resp.status != 200:
            return None
        try:
            name = load_json(resp).get("name")
        except (ParseError, AttributeError):
            return None
        return name if isinstance(name, str) else None


def _listing(j: Any, url: str) -> JobListing:
    expect(j, dict, "job", url)
    location = j.get("location")
    loc_name = location.get("name") if isinstance(location, dict) else None
    internal = j.get("internal_job_id")
    return JobListing(
        job_id=str(require(j, "id", url)),
        title=require(j, "title", url),
        url=require(j, "absolute_url", url),
        locations=[loc_name] if loc_name else [],
        posted_at=parse_iso(j.get("first_published")),
        group_key=str(internal) if internal else None,
        extra={k: j[k] for k in ("requisition_id", "updated_at") if j.get(k)},
    )
