"""Looks for the career sites of companies that have none in companies.csv, or whose source stopped working.

The company list was built once, from a cloud address that many sites refused and that Workday was turning away at
the time, so a good part of the large companies ended up without a source. This worker repeats that search from the
owner's PC, slowly: one company at a time, with a pause in between, beside everything else. It uses the same
detection as the list tool (registry.detect) and the same polite fetcher as the checks, so robots.txt, the pace per
host and "a refusal is a refusal" hold here too. Blocked companies are not looked for.

A source counts only when it answered a test and belongs to the company (registry.detect decides that). It is then
used from the next check on, with a normal first look. The file is never changed: the find is kept in the database
(companies.found_for) and gives way as soon as the file says something else.

  * no source in the file: looked for once, again after MISSING_AGAIN. A row without a website (the a16z, unicorn and
    Fast 500 lists came without) first gets one: the company's name as a .com, .ai or .io address, taken only when
    that site calls itself by the company's name;
  * a source that has failed for FAILING_FOR (a board that moved): looked for, again after DEAD_AGAIN.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from jobportal.fetch.types import Fetcher
from jobportal.models import STATUS_NEEDS_REVIEW
from jobportal.store import CompanyRow, Repository, utcnow

log = logging.getLogger(__name__)

START_AFTER_S = 90.0         # let the first check get going
BETWEEN_S = 45.0             # pause between two companies
IDLE_S = 1800.0              # nothing left to look for: look again in half an hour
MISSING_AGAIN = timedelta(days=45)
DEAD_AGAIN = timedelta(days=10)
FAILING_FOR = timedelta(days=2)
SOON = timedelta(days=2)     # after a search that failed for a passing reason
BIG_GROUPS = frozenset({"fortune500", "sp500"})
# Rows that were left without a source on purpose when the list was built (companies.csv, notes).
_ON_PURPOSE = ("also listed as", "excluded list", "no US job found", "manual:")
_TLDS = ("com", "ai", "io")
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_SITE_NAME = re.compile(r"""<meta[^>]+property=["']og:(?:site_name|title)["'][^>]+content=["']([^"']*)""", re.IGNORECASE)
_PARKED = re.compile(r"for sale|buy this domain|domain (?:name|is|parking)|parked|hugedomains|godaddy|sedo|afternic", re.IGNORECASE)
_PASSING = re.compile(r"429|busy or cooling down|timed out|Timeout|unavailable|ConnectError|too many requests", re.I)


def left_out_on_purpose(company: CompanyRow) -> bool:
    return any(mark in company.notes for mark in _ON_PURPOSE)


def site_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


class SourceFinder:
    def __init__(self, repo: Repository, fetcher: Fetcher) -> None:
        self.repo, self.fetcher = repo, fetcher
        self._stop = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> asyncio.Task[None]:
        self._task = asyncio.create_task(self.run(), name="source-finder")
        return self._task

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    async def run(self) -> None:
        pause = START_AFTER_S
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=max(pause, 1.0))
            except asyncio.TimeoutError:
                pass
            if self._stop.is_set():
                return
            try:
                pause = await self.once()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.exception("source finder iteration failed")
                pause = 300.0

    def next_company(self, now: datetime) -> CompanyRow | None:
        """The next company to look for: sources that stopped working first, then the large companies, then the rest
        with a website, then those without one."""
        rows = [r for r in self.repo.companies_to_find(now, missing_after=MISSING_AGAIN, dead_after=DEAD_AGAIN,
                                                       failing_for=FAILING_FOR)
                if r.ats_type or not left_out_on_purpose(r)]
        # min() keeps the first of equals, and the rows come in the order "never looked for first".
        return min(rows, key=lambda r: (not r.ats_type, not r.website, not BIG_GROUPS & set(r.groups)), default=None)

    async def once(self) -> float:
        """Look for one company. Returns the seconds to wait before the next one."""
        now = utcnow()
        company = await asyncio.to_thread(self.next_company, now)
        if company is None:
            return IDLE_S
        # Recorded first: a search that is cut off by a stop does not lead the queue at every start.
        self.repo.mark_looked_for(company.id, now)
        website = company.website or await self._guess_website(company.name)
        if website:
            found, reason = await self._look(company, website)
        else:
            found, reason = None, "no website known, and none found under the company's name"
        if found is not None:
            self._use(company, *found, reason, website)
        else:
            again = DEAD_AGAIN if company.ats_type else MISSING_AGAIN
            if _PASSING.search(reason):
                self.repo.mark_looked_for(company.id, now - again + SOON)
            log.info("finder: %s: nothing usable found (%s)", company.name, reason[:200])
            if not company.ats_type:
                self.repo.set_company_status(company.id, STATUS_NEEDS_REVIEW, f"looked for, not found: {reason}"[:300], now)
        return BETWEEN_S

    async def _guess_website(self, name: str) -> str:
        """The company's site from its name, or "". Only for names long and unusual enough to trust
        (registry.detect's rule for board names), and only when the page's own title holds the name."""
        from jobportal.registry.detect import _name_trusted, fetch_page
        from jobportal.registry.names import compact, normalise_name

        plain = normalise_name(name)
        key = compact(plain)
        if not key.isascii() or not key.isalnum() or not _name_trusted(name)[0]:
            return ""
        tries = [(f"{key}.{tld}", key) for tld in _TLDS]
        if plain.endswith(" ai"):                       # "Shield AI" is shield.ai
            tries.insert(0, (f"{key[:-2]}.ai", key[:-2]))
        for host, wanted in tries:
            page = await fetch_page(self.fetcher, f"https://{host}")
            if not page.ok:
                continue
            names = [html.unescape(m) for rx in (_TITLE, _SITE_NAME) for m in rx.findall(page.text[:200_000])]
            if any(_PARKED.search(n) for n in names):
                continue
            if any(wanted in compact(n) for n in names):
                return site_of(page.final_url or page.url)
        return ""

    async def _look(self, company: CompanyRow, website: str) -> tuple[tuple[str, str, str] | None, str]:
        """((system, id, careers address), why) when a source was verified, else (None, why not)."""
        from jobportal.registry.detect import VERIFIED, detect_company   # heavy imports, only when needed

        foreign = "foreign unicorn" in company.notes
        # From the home page first; then from the careers page the list already names, when that did not help.
        tries = [""] + ([company.careers_url] if company.careers_url and not company.ats_type else [])
        reason = ""
        for careers_url in tries:
            result = await detect_company(self.fetcher, company.name, website, careers_url=careers_url, foreign=foreign)
            row = result.rows[0] if result.rows else {}
            if result.status == VERIFIED and row.get("enabled") == "yes" and row.get("ats_type") and row.get("ats_id"):
                return (row["ats_type"], row["ats_id"], row.get("careers_url") or ""), result.reason
            reason = result.reason or reason
        return None, reason or "no reason given"

    def _use(self, company: CompanyRow, ats_type: str, ats_id: str, careers_url: str, reason: str, website: str) -> None:
        now = utcnow()
        if (ats_type, ats_id.lower()) == (company.ats_type, company.ats_id.lower()):
            log.info("finder: %s: still the source it had (%s %s)", company.name, ats_type, ats_id)
            return
        other = self.repo.source_in_use(ats_type, ats_id)
        if other is not None:
            log.info("finder: %s: its source %s %s is already read as %s", company.name, ats_type, ats_id, other)
            if not company.ats_type:
                self.repo.set_company_status(company.id, STATUS_NEEDS_REVIEW, f"same career site as {other}", now)
            return
        if self.repo.adopt_found_source(company.id, ats_type, ats_id, careers_url, now, website=website):
            self.repo.add_evidence(company.id, now, page_url=careers_url, ats_type=ats_type, ats_id=ats_id,
                                   probe_ok=True, probe_reason=reason, outcome="found")
            log.info("finder: %s: now read from %s %s (%s)", company.name, ats_type, ats_id, reason[:160])
