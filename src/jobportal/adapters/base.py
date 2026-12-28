"""Adapter contract: one adapter per ATS family."""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Callable, ClassVar

from ..fetch.types import Fetcher
from ..models import ConditionalState, JobDetails, JobListing, ListResult, ProbeResult, Source


class Adapter(ABC):
    family: ClassVar[str]                 # registry key, matches companies.csv ats_type
    whole_list: ClassVar[bool] = True     # True: one request returns every open job (closure detection every cycle)
    newest_first: ClassVar[bool] = False  # True: list is sorted newest first and supports stop-at-seen paging
    has_posted_date: ClassVar[bool] = False
    description_in_list: ClassVar[bool] = False  # True: JobListing.description populated by list_jobs
    # The most postings the source lets anybody page through. A board that reports this many or more can never be
    # listed in full, so it is not swept (a sweep would only close jobs on a complete list).
    list_cap: ClassVar[int | None] = None

    @classmethod
    def detect(cls, url: str) -> str | None:
        """Return an ats_id if this URL (a careers page, a redirect target, a link, an iframe/script src) is
        fingerprinted as this family, else None. Pure string logic, no I/O."""
        return None

    @abstractmethod
    async def list_jobs(
        self,
        fetcher: Fetcher,
        source: Source,
        *,
        is_seen: Callable[[str], bool] = lambda _id: False,
        state: ConditionalState | None = None,
    ) -> ListResult:
        """List open jobs. For newest_first adapters, stop paging once a whole page is already seen
        (set ListResult.complete=False when stopping early). Pass state validators as conditional request headers
        when the source supports them. Must raise errors.* (never swallow) so the pipeline can set status."""

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        """Fetch the full description for one job. Default: use description already in the listing."""
        if listing.description is not None:
            return JobDetails(description=listing.description)
        raise NotImplementedError(f"{self.family} adapter has no detail fetch")

    @abstractmethod
    async def probe(self, fetcher: Fetcher, source: Source) -> ProbeResult:
        """Live-verify that source.ats_id works. Used by registry building. One cheap request when possible."""
