"""Phenom career sites: the public "widgets" search endpoint the site itself calls (POST https://<host>/widgets).

Use only when the site exposes no underlying ATS: Phenom sites usually put the real ATS in each job's applyUrl (both
sites checked pointed at Workday), and the registry should then prefer that ATS. Every listing carries the applyUrl as
extra["apply_url"] so the registry can see it.

ats_id is "host|country/lang" taken from the site's search path, e.g. "jobs.thermofisher.com|global/en" or
"careers.hpe.com|us/en"; the request locale is "<lang>_<country>" (en_global, en_us).

Verified live on jobs.thermofisher.com and careers.hpe.com (robots.txt does not disallow /widgets or /job/):
  POST /widgets {"lang","country","ddoKey":"refineSearch","sortBy":"Most recent",
                 "sort":{"order":"desc","field":"postedDate"},"from":N,"size":20,"jobs":true,"counts":true,
                 "siteType":"external","keywords":"","selected_fields":{}}
  works with no cookie, session or CSRF token (a first attempt without "sort" returned relevance order, so "sort" is
  required for newest-first). Response: {"refineSearch": {"status": 200, "totalHits": N, "data": {"jobs": [...]}}};
  size=20 returned 20 rows. postedDate is day-granular ("2026-12-07T00:00:00.000+0000").
  Job fields: jobId, title, location, multi_location[], country (a name), category, type ("Full time"), postedDate,
  applyUrl, reqId.
  GET /<country>/<lang>/job/<jobId> returns a page with JSON-LD JobPosting (description is entity-escaped HTML).
If a tenant starts requiring a session token the POST will fail with an HTML/403 answer, which the fetcher raises as
BlockedError; nothing here scripts tokens or cookies.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import Any
from urllib.parse import urlparse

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
    country_from_location,
    country_to_iso2,
    expect,
    html_to_text,
    load_json,
    normalise_employment,
    parse_iso,
    require,
    unique,
)
from .base import Adapter
from .generic import extract_job_postings, posting_description, posting_to_details

PAGE_SIZE = 100            # the endpoint gives up to 500 a page
RESULT_CAP = 10_000        # from + size must stay under this: past it the answer is an empty page with a total of 0
_LOCALE_SEG = ("global", "uk")


def parse_ats_id(ats_id: str) -> tuple[str, str, str]:
    host, sep, locale = ats_id.partition("|")
    country, _, lang = locale.strip("/").partition("/")
    if not sep or not host or not country or not lang:
        raise ValueError(f"phenom ats_id must be 'host|country/lang', got {ats_id!r}")
    return host.lower(), country.lower(), lang.lower()


def _check_status(resp: HttpResponse, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"phenom {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def _body(country: str, lang: str, offset: int, size: int) -> dict[str, Any]:
    return {
        "lang": f"{lang}_{country}",
        "country": country,
        "ddoKey": "refineSearch",
        "sortBy": "Most recent",
        "sort": {"order": "desc", "field": "postedDate"},
        "from": offset,
        "size": size,
        "jobs": True,
        "counts": True,
        "siteType": "external",
        "keywords": "",
        "selected_fields": {},
    }


def _search_page(resp: HttpResponse) -> tuple[list[Any], int]:
    body = expect(load_json(resp), dict, "response", resp.url)
    search = expect(body.get("refineSearch"), dict, "'refineSearch'", resp.url)
    if search.get("status") != 200:
        raise ParseError(f"phenom search status {search.get('status')!r}", url=resp.url)
    total = search.get("totalHits")
    data = expect(search.get("data"), dict, "'data'", resp.url)
    jobs = expect(data.get("jobs"), list, "'jobs'", resp.url)
    if not isinstance(total, int):
        raise ParseError("search has no integer 'totalHits'", url=resp.url)
    return jobs, total


@register
class PhenomAdapter(Adapter):
    family = "phenom"
    whole_list = False
    newest_first = True
    has_posted_date = True      # day precision
    description_in_list = False
    list_cap = RESULT_CAP

    @classmethod
    def detect(cls, url: str) -> str | None:
        """Phenom sites share one path layout: /<country>/<lang>/search-results, /<country>/<lang>/job/<id>,
        and POST /widgets. Only those paths are fingerprinted (the cdn.phenompeople.com script address names no host)."""
        p = urlparse(url if "//" in url else f"//{url}")
        host = (p.hostname or "").lower()
        segs = [s.lower() for s in p.path.split("/") if s]
        if not host or host.endswith("phenompeople.com") or len(segs) < 3:
            return None
        country, lang, page = segs[0], segs[1], segs[2]
        if len(lang) != 2 or not (country in _LOCALE_SEG or len(country) == 2) or page not in ("search-results", "job"):
            return None
        return f"{host}|{country}/{lang}"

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
        host, country, lang = parse_ats_id(source.ats_id)
        stop = source.params.get("stop_before")
        stop_before = date.fromisoformat(stop) if stop else None
        jobs: list[JobListing] = []
        seen_ids: set[str] = set()
        offset, requests, reported = 0, 0, None
        while True:
            resp = await fetcher.post(f"https://{host}/widgets", json=_body(country, lang, offset, PAGE_SIZE), expect_json=True)
            requests += 1
            _check_status(resp, "list")
            rows, total = _search_page(resp)
            total = reported = total if reported is None else reported     # later pages can report 0
            page = [_listing(r, host, country, lang, resp.url) for r in rows]
            for job in page:
                if job.job_id not in seen_ids:
                    seen_ids.add(job.job_id)
                    jobs.append(job)
            offset += len(page)
            if not page or offset >= total:
                return ListResult(jobs=jobs, complete=offset >= total, total_reported=total, requests_made=requests)
            if stop_before is not None and all(j.posted_at is not None and j.posted_at.date() < stop_before for j in page):
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if page and all(is_seen(j.job_id) for j in page):
                # postedDate has day precision, so rows of one day are unordered: only stop once the page has left
                # the newest day seen so far (otherwise an unseen same-day job could sit on a later page).
                days = [j.posted_at.date() for j in page if j.posted_at]
                newest = max((j.posted_at.date() for j in jobs if j.posted_at), default=None)
                if not days or newest is None or min(days) < newest:
                    return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)
            if offset + PAGE_SIZE >= RESULT_CAP:
                return ListResult(jobs=jobs, complete=False, total_reported=total, requests_made=requests)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        host, country, lang = parse_ats_id(source.ats_id)
        resp = await fetcher.post(f"https://{host}/widgets", json=_body(country, lang, 0, 5), expect_json=True)
        if resp.status in (400, 404):
            return ProbeResult(ok=False, reason=f"no Phenom widget endpoint (HTTP {resp.status})")
        try:
            _check_status(resp, "probe")
            rows, total = _search_page(resp)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        if total == 0 or not rows:
            return ProbeResult(ok=False, reason="no open jobs", job_count=0)
        titles = [r["title"] for r in rows[:5] if isinstance(r, dict) and isinstance(r.get("title"), str)]
        applies = [r["applyUrl"] for r in rows[:3] if isinstance(r, dict) and isinstance(r.get("applyUrl"), str)]
        note = f"; apply links point at {urlparse(applies[0]).hostname}" if applies else ""
        return ProbeResult(ok=True, job_count=total, sample_titles=titles, evidence=f"{host} {country}/{lang}: {total} jobs{note}")

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        """The job's own page. Its address is built from Phenom's own number (jobSeqNo); jobs stored before that was
        known carry an address with the requisition number, which some sites do not know. Their number is looked up
        once, when their page gives nothing."""
        try:
            return await self._page_details(fetcher, listing)
        except (ParseError, FetchError) as exc:
            if listing.extra.get("seq_no") or (isinstance(exc, FetchError) and exc.status not in (404, 410)):
                raise
            url = await self._find_page(fetcher, source, listing)
            if url is None:
                raise
        details = await self._page_details(fetcher, replace(listing, url=url))
        details.extra["page_url"] = url        # the stored address did not work, for the owner either
        return details

    @staticmethod
    async def _find_page(fetcher: Fetcher, source: Source, listing: JobListing) -> str | None:
        host, country, lang = parse_ats_id(source.ats_id)
        body = {**_body(country, lang, 0, 10), "keywords": listing.job_id}
        resp = await fetcher.post(f"https://{host}/widgets", json=body, expect_json=True)
        if resp.status != 200:
            return None
        try:
            rows, _total = _search_page(resp)
        except ParseError:
            return None
        for r in rows:
            if isinstance(r, dict) and str(r.get("jobId") or r.get("reqId") or "") == listing.job_id and r.get("jobSeqNo"):
                return _job_url(host, country, lang, str(r["jobSeqNo"]))
        return None

    @staticmethod
    async def _page_details(fetcher: Fetcher, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(listing.url)
        _check_status(resp, "details")
        postings = extract_job_postings(resp.text)
        if postings and posting_description(postings[0]):
            return posting_to_details(postings[0], resp.url)
        embedded = _embedded_details(resp.text)
        if embedded is None:
            raise ParseError("job page has no JobPosting structured data", url=resp.url)
        return embedded


_PAGE_DATA = re.compile(r"phApp\.ddo\s*=\s*(?=\{)")
MIN_DESCRIPTION_CHARS = 120     # shorter text in the page data is a teaser, not the description


def _embedded_details(markup: str) -> JobDetails | None:
    """The job from the page's own data (`phApp.ddo = {"jobDetail": {"data": {"job": {...}}}, ...}`), for sites
    that leave the JSON-LD out of the page (BAE Systems, Honda, Dollar Tree). None when it holds no usable
    description."""
    for match in _PAGE_DATA.finditer(markup):
        try:
            data, _end = json.JSONDecoder().raw_decode(markup, match.end())
        except ValueError:
            continue
        node: Any = data
        for key in ("jobDetail", "data", "job"):
            node = node.get(key) if isinstance(node, dict) else None
        if not isinstance(node, dict):
            continue
        texts = [html_to_text(v) for v in (node.get("description"), node.get("jobDescription")) if isinstance(v, str) and v]
        text = max(texts, key=len, default="")
        if len(text) < MIN_DESCRIPTION_CHARS:
            continue
        return JobDetails(          # the date and the places are already known from the list
            description=text,
            employment_type=normalise_employment(node.get("type")) if isinstance(node.get("type"), str) else None,
        )
    return None


def _job_url(host: str, country: str, lang: str, number: str) -> str:
    return f"https://{host}/{country}/{lang}/job/{number}"


def _listing(r: Any, host: str, country: str, lang: str, url: str) -> JobListing:
    expect(r, dict, "job", url)
    job_id = str(r.get("jobId") or require(r, "reqId", url))
    raw_locs = r.get("multi_location")
    locations = unique([x for x in raw_locs if isinstance(x, str) and x]) if isinstance(raw_locs, list) else []
    if not locations and isinstance(r.get("location"), str) and r["location"]:
        locations = [r["location"]]
    codes = [country_to_iso2(r.get("country")) if isinstance(r.get("country"), str) else None]
    codes += [country_from_location(loc) for loc in locations]
    posted = parse_iso(r.get("postedDate"))
    extra: dict[str, Any] = {}
    if posted:
        extra["posted_precision"] = "day"
    for src, dst in (("applyUrl", "apply_url"), ("reqId", "req_id"), ("jobSeqNo", "seq_no")):
        if isinstance(r.get(src), str) and r[src]:
            extra[dst] = r[src]
    return JobListing(
        job_id=job_id,
        title=str(require(r, "title", url)),
        url=_job_url(host, country, lang, extra.get("seq_no") or job_id),
        locations=locations,
        countries=unique([c for c in codes if c]),
        posted_at=posted,
        employment_type=normalise_employment(r.get("type")) if isinstance(r.get("type"), str) else None,
        department=r.get("category") if isinstance(r.get("category"), str) and r["category"] else None,
        extra=extra,
    )
