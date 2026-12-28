"""BambooHR career sites: GET <company>.bamboohr.com/careers/list.

ats_id is the subdomain. The list gives neither date nor text; the job's own record (/careers/<id>/detail) has both,
under result.jobOpening. Not a documented API: it is what the careers page itself calls. A company that left BambooHR
redirects to bamboohr.com, which the fetcher reports as "HTML returned where JSON was expected".
"""
from __future__ import annotations

from ..errors import ParseError
from ..fetch.types import Fetcher, HttpResponse
from ..models import JobDetails, JobListing, Source
from . import register
from ._common import expect, html_to_text, load_json, normalise_employment, require
from ._simple import SimpleBoardAdapter, check_status, iso2, parts_of, place, soft_date, subdomain, text

_NOT_COMPANIES = frozenset({"www", "app", "api", "resources", "documentation", "help", "partners", "marketplace", "status",
                            "images", "static", "cdn", "assets"})


@register
class BambooHRAdapter(SimpleBoardAdapter):
    family = "bamboohr"
    has_posted_date = False          # only in the details

    @classmethod
    def detect(cls, url: str) -> str | None:
        _p, host, segs = parts_of(url)
        if not segs or segs[0].lower() not in ("careers", "jobs", "hiring", "js"):
            return None
        return subdomain(host, "bamboohr.com", _NOT_COMPANIES)

    def list_url(self, ats_id: str) -> str:
        return f"https://{ats_id}.bamboohr.com/careers/list"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        data = expect(load_json(resp), dict, "response", resp.url)
        jobs = []
        for r in expect(data.get("result"), list, "'result'", resp.url):
            expect(r, dict, "job", resp.url)
            job_id = str(require(r, "id", resp.url))
            shown = r.get("location") if isinstance(r.get("location"), dict) else {}
            exact = r.get("atsLocation") if isinstance(r.get("atsLocation"), dict) else {}
            where = place(shown.get("city") or exact.get("city"),
                          shown.get("state") or exact.get("state") or exact.get("province"), exact.get("country"))
            country = iso2(exact.get("country"))
            jobs.append(JobListing(
                job_id=job_id, title=text(require(r, "jobOpeningName", resp.url)),
                url=f"https://{ats_id}.bamboohr.com/careers/{job_id}",
                locations=[where] if where else [], countries=[country] if country else [],
                employment_type=normalise_employment(text(r.get("employmentStatusLabel")) or None),
                workplace="remote" if r.get("isRemote") is True else None,
                department=text(r.get("departmentLabel")) or None))
        return jobs, None

    async def get_details(self, fetcher: Fetcher, source: Source, listing: JobListing) -> JobDetails:
        resp = await fetcher.get(f"https://{source.ats_id}.bamboohr.com/careers/{listing.job_id}/detail", expect_json=True)
        check_status(resp, self.family, "details")
        data = expect(load_json(resp), dict, "response", resp.url)
        job = expect(expect(data.get("result"), dict, "'result'", resp.url).get("jobOpening"), dict, "'jobOpening'", resp.url)
        raw = job.get("description")
        description = html_to_text(raw) if isinstance(raw, str) else ""
        if not description:
            raise ParseError("job record has no description", url=resp.url)
        return JobDetails(description=description, posted_at=soft_date(job.get("datePosted")),
                          employment_type=normalise_employment(text(job.get("employmentStatusLabel")) or None))
