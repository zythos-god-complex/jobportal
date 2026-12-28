"""Shared base for hiring systems that give a company's whole job list in one document (JSON, XML or a page).

The endpoints of the readers built on this were taken from two public references that test them live
(github.com/danielhagever/job-board-apis, run on 2026-10-25; github.com/job-data-labs/ats-job-board-apis) and, where
there is one, from the system's own documentation. None of them was seen live by this project before it was shipped,
so they read every optional field with care: a missing or odd one is left out, only a missing id or title is an error.
"""
from __future__ import annotations

import re
from abc import abstractmethod
from collections.abc import Callable
from datetime import datetime
from typing import Any
from urllib.parse import ParseResult, urlparse

from ..errors import FetchError, ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import ConditionalState, JobListing, ListResult, ProbeResult, Source
from ._common import country_to_iso2, parse_iso, unique
from .base import Adapter

_LOCALE = re.compile(r"^(?:[a-z]{2}-[a-z]{2}|en)$", re.IGNORECASE)     # two letters alone can be a company
_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$")


def check_status(resp: HttpResponse, family: str, what: str) -> None:
    if resp.status != 200:
        raise FetchError(f"{family} {what}: HTTP {resp.status}", url=resp.url, status=resp.status)


def parts_of(url: str) -> tuple[ParseResult, str, list[str]]:
    """(parsed URL, lower-case host, path segments) for a detect() method."""
    p = urlparse(url if "//" in url else f"//{url}")
    return p, (p.hostname or "").lower(), [s for s in p.path.split("/") if s]


def without_locale(segments: list[str]) -> list[str]:
    """Path segments without a leading language ("en-US", "en")."""
    return segments[1:] if len(segments) > 1 and _LOCALE.match(segments[0]) else segments


def subdomain(host: str, domain: str, not_companies: frozenset[str]) -> str | None:
    """"acme" for acme.<domain>; None for the system's own hosts and for deeper ones."""
    if not host.endswith("." + domain):
        return None
    label = host[: -len(domain) - 1]
    return label if _LABEL.match(label) and label not in not_companies else None


def soft_date(value: Any) -> datetime | None:
    """A date in any of the ISO-like spellings these systems use; None when it cannot be read."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return parse_iso(value.strip().replace(" UTC", "+00:00"))
    except ParseError:
        return None


def text(value: Any) -> str:
    """A trimmed string, from a string or from an object with a name or label; "" for anything else."""
    if isinstance(value, dict):
        value = value.get("name") or value.get("label")
    return " ".join(value.split()) if isinstance(value, str) else ""


def place(*pieces: Any) -> str:
    """"Austin, Texas, United States" from the pieces that are there, without repeats."""
    return ", ".join(unique([t for t in (text(p) for p in pieces) if t]))


def iso2(value: Any) -> str | None:
    return country_to_iso2(text(value) or None)


def merged(jobs: list[JobListing]) -> list[JobListing]:
    """One listing per job id: some systems list a job once per place."""
    out: dict[str, JobListing] = {}
    for job in jobs:
        first = out.setdefault(job.job_id, job)
        if first is not job:
            first.locations = unique([*first.locations, *job.locations])
            first.countries = unique([*first.countries, *job.countries])
    return list(out.values())


class SimpleBoardAdapter(Adapter):
    whole_list = True
    newest_first = False
    expect_json = True          # False for the systems that answer with XML or a page

    @abstractmethod
    def list_url(self, ats_id: str) -> str:
        """Address of the document with every open job."""

    @abstractmethod
    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        """(the jobs, the company's name when the document gives one)."""

    async def _read(self, fetcher: Fetcher, ats_id: str, etag: str | None = None) -> HttpResponse:
        return await fetcher.get(self.list_url(ats_id), etag=etag, expect_json=self.expect_json)

    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        resp = await self._read(fetcher, source.ats_id, state.etag if state else None)
        if resp.not_modified:
            return ListResult(not_modified=True, state=state or ConditionalState(), requests_made=1)
        check_status(resp, self.family, "list")
        jobs = merged(self.parse(resp, source.ats_id)[0])
        return ListResult(jobs=jobs, state=ConditionalState(etag=resp.etag), total_reported=len(jobs), requests_made=1)

    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        resp = await self._read(fetcher, source.ats_id)
        if resp.status in (404, 410):
            return ProbeResult(ok=False, reason="board not found")
        try:
            check_status(resp, self.family, "probe")
            jobs, name = self.parse(resp, source.ats_id)
        except (ParseError, FetchError) as e:
            return ProbeResult(ok=False, reason=e.reason)
        jobs = merged(jobs)
        if not jobs:
            return ProbeResult(ok=False, reason="board has no open jobs", job_count=0)
        return ProbeResult(ok=True, job_count=len(jobs), sample_titles=[j.title for j in jobs[:5]], board_name=name,
                           evidence=f"{self.family} {source.ats_id}: {len(jobs)} jobs")
