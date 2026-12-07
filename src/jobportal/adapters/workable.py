"""Workable hosted job boards (apply.workable.com/<account>): the JSON API the hosted page itself calls.

ats_id is the account slug, e.g. "acme" for apply.workable.com/acme.

VERIFICATION STATUS: NOT seen live. Workable's host answered the research probe (one POST, on the public "careers"
account) with HTTP 429 "Too many requests for resources that do not exist (404). Access is temporarily blocked" with a
retry-after of about 13 hours, so no response body was read. The endpoint shapes below are from prior knowledge of the
public v3/v2 endpoints and third-party scrapers' descriptions, and must be confirmed against a real account:
  * List:   POST https://apply.workable.com/api/v3/accounts/<account>/jobs
            body {"query": "", "location": [], "department": [], "worktype": [], "remote": [], "token": <nextPage>}
            -> {"total": N, "results": [...], "nextPage": "<token>"}; the first request has no "token", the last
            response has no "nextPage". Results are believed to be newest first (by "published").
            Result fields used: shortcode, title, published (ISO), type, workplace, remote, department (list),
            location {country, countryCode, city, region}, locations (list of the same).
  * Detail: GET  https://apply.workable.com/api/v2/accounts/<account>/jobs/<shortcode>
            -> description / requirements / benefits (HTML) plus the same metadata.
  * Posting URL: https://apply.workable.com/<account>/j/<shortcode>/
robots.txt of apply.workable.com is "Disallow:" (nothing disallowed). Never probe account names by guessing: the host
blocks repeated 404s. Because the newest-first order is unconfirmed, early stopping only happens while every page seen
so far has had non-increasing "published" dates; otherwise the whole board is paged.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import quote, urlparse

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
    normalise_workplace,
    parse_iso,
    require,
    unique,
)
from .base import Adapter

_NOT_ACCOUNTS = {"api", "j", "assets", "static", "robots.txt", "favicon.ico", "sitemap.xml"}
_NOT_SUBDOMAINS = {"www", "apply", "resources", "help", "jobs", "blog", "careers-page"}
_MAX_PAGES = 500
_TYPES = {"full": "full_time", "part": "part_time", "contract": "contract", "temp": "temporary", "temporary": "temporary",
          "intern": "internship", "internship": "internship", "other": "other"}
_BODY = {"query": "", "location": [], "department": [], "worktype": [], "remote": []}


def _list_url(account: str) -> str:
    return f"https://apply.workable.com/api/v3/accounts/{quote(account, safe='')}/jobs"


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"workable {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _employment(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    return _TYPES.get(value.strip().lower()) or normalise_employment(value)


def _place(loc: Any) -> tuple[str | None, str | None]:
    """(display string, iso2) of one Workable location object."""
    if not isinstance(loc, dict):
        return None, None
    parts = [loc.get(k) for k in ("city", "region", "country")]
    text = ", ".join(p for p in parts if isinstance(p, str) and p.strip())
    code = loc.get("countryCode")
    iso = country_to_iso2(code if isinstance(code, str) else None) or country_to_iso2(loc.get("country") if isinstance(loc.get("country"), str) else None)
    return text or None, iso


def _locations(j: dict[str, Any]) -> tuple[list[str], list[str]]:
    raw = j.get("locations")
    objs = [x for x in raw if isinstance(x, dict) and not x.get("hidden")] if isinstance(raw, list) else []
    if not objs and isinstance(j.get("location"), dict):
        objs = [j["location"]]
    texts, isos = [], []
    for o in objs:
        t, iso = _place(o)
        if t:
            texts.append(t)
        if iso:
            isos.append(iso)
    return unique(texts), unique(isos)


def _workplace(j: dict[str, Any]) -> str | None:
    wp = normalise_workplace(j.get("workplace")) if isinstance(j.get("workplace"), str) else None
    if wp:
        return wp
    return "remote" if j.get("remote") is True else None


def _listing(account: str, j: Any, url: str) -> JobListing:
    expect(j, dict, "job", url)
    shortcode = str(require(j, "shortcode", url))
    texts, isos = _locations(j)
    dept = j.get("department")
    department = ", ".join(d for d in dept if isinstance(d, str)) if isinstance(dept, list) else (dept if isinstance(dept, str) else None)
    return JobListing(
        job_id=shortcode,
        title=str(require(j, "title", url)),
        url=f"https://apply.workable.com/{quote(account, safe='')}/j/{shortcode}/",
        locations=texts,
        countries=isos,
        posted_at=parse_iso(j.get("published")),
        employment_type=_employment(j.get("type")),
        workplace=_workplace(j),
        department=department or None,
    )


@register
class WorkableAdapter(Adapter):
    family = "workable"
    whole_list = False
    newest_first = True
    has_posted_date = True
    description_in_list = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        parts = [s for s in p.path.split("/") if s]
        if host == "apply.workable.com":
            if parts[:3] == ["api", "v3", "accounts"] or parts[:3] == ["api", "v2", "accounts"]:
                return parts[3] if len(parts) >= 4 else None
            return parts[0] if parts and parts[0].lower() not in _NOT_ACCOUNTS else None
        if host.endswith(".workable.com"):
            sub = host[: -len(".workable.com")]
            return sub if sub and "." not in sub and sub not in _NOT_SUBDOMAINS else None
        return None

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        account = source.ats_id
        jobs: list[JobListing] = []
        ids: set[str] = set()
        token: str | None = None
        total: int | None = None
        complete, requests, ordered = True, 0, True
        oldest: datetime | None = None
        for _ in range(_MAX_PAGES):
            body = dict(_BODY) if token is None else {**_BODY, "token": token}
            resp = await fetcher.post(_list_url(account), json=body, expect_json=True)
            requests += 1
            _check_status(resp, "list")
            data = expect(load_json(resp), dict, "response", resp.url)
            results = expect(data.get("results"), list, "'results'", resp.url)
            if isinstance(data.get("total"), int) and not isinstance(data.get("total"), bool):
                total = data["total"]
            page = [_listing(account, j, resp.url) for j in results]
            for job in page:
                if job.posted_at is not None:
                    if oldest is not None and job.posted_at > oldest:
                        ordered = False  # not newest first after all: never stop early
                    oldest = job.posted_at if oldest is None else min(oldest, job.posted_at)
                if job.job_id not in ids:
                    ids.add(job.job_id)
                    jobs.append(job)
            nxt = data.get("nextPage")
            if not results or not isinstance(nxt, str) or not nxt:
                break
            if ordered and all(is_seen(j.job_id) for j in page):
                complete = False
                break
            token = nxt
        else:
            complete = False
        return ListResult(jobs=jobs, complete=complete, total_reported=total, requests_made=requests)

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        url = f"https://apply.workable.com/api/v2/accounts/{quote(source.ats_id, safe='')}/jobs/{quote(listing.job_id, safe='')}"
        resp = await fetcher.get(url, expect_json=True)
        _check_status(resp, "details")
        data = expect(load_json(resp), dict, "job", resp.url)
        sections = [data.get(k) for k in ("description", "requirements", "benefits")]
        html = [s for s in sections if isinstance(s, str) and s.strip()]
        if not html:
            raise ParseError("job detail has no description", url=resp.url)
        texts, isos = _locations(data)
        return JobDetails(
            description="\n\n".join(html_to_text(h) for h in html),
            posted_at=parse_iso(data.get("published")),
            locations=texts or None,
            countries=isos or None,
            employment_type=_employment(data.get("type")),
            workplace=_workplace(data),
        )

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        resp = await fetcher.post(_list_url(source.ats_id), json=_BODY, expect_json=True)
        if resp.status == 404:
            return ProbeResult(ok=False, reason="account not found")
        try:
            _check_status(resp, "probe")
            data = expect(load_json(resp), dict, "response", resp.url)
            results = expect(data.get("results"), list, "'results'", resp.url)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        total = data.get("total") if isinstance(data.get("total"), int) else len(results)
        titles = [j["title"] for j in results[:5] if isinstance(j, dict) and isinstance(j.get("title"), str)]
        if total == 0:
            return ProbeResult(ok=False, reason="account has no open jobs", job_count=0)
        return ProbeResult(ok=True, job_count=total, sample_titles=titles, evidence=f"apply.workable.com/{source.ats_id}: {total} jobs")
