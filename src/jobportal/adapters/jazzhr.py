"""JazzHR boards: GET app.jazz.co/feeds/export/jobs/<company>, one XML feed with every open job and its text.

ats_id is the subdomain of <company>.applytojob.com. The feed gives no date, so new postings are known only by their id
(the code in the posting's address).
"""
from __future__ import annotations

import re
from urllib.parse import quote

from lxml import etree

from ..errors import ParseError
from ..fetch.types import HttpResponse
from ..models import JobListing
from . import register
from ._common import html_to_text, normalise_employment
from ._simple import SimpleBoardAdapter, iso2, parts_of, place, subdomain

_NOT_COMPANIES = frozenset({"www", "app", "api", "help", "support", "assets", "cdn"})
_JOB_ID = re.compile(r"/apply/(?:jobs/details/)?([A-Za-z0-9]+)")


@register
class JazzHRAdapter(SimpleBoardAdapter):
    family = "jazzhr"
    has_posted_date = False
    description_in_list = True
    expect_json = False

    @classmethod
    def detect(cls, url: str) -> str | None:
        return subdomain(parts_of(url)[1], "applytojob.com", _NOT_COMPANIES)

    def list_url(self, ats_id: str) -> str:
        return f"https://app.jazz.co/feeds/export/jobs/{quote(ats_id, safe='')}"

    def parse(self, resp: HttpResponse, ats_id: str) -> tuple[list[JobListing], str | None]:
        try:
            root = etree.fromstring(resp.content, etree.XMLParser(resolve_entities=False, no_network=True, recover=True))
        except (etree.XMLSyntaxError, ValueError) as e:
            raise ParseError("the feed is not XML", url=resp.url) from e
        if root is None or etree.QName(root).localname.lower() != "jobs":
            raise ParseError("the answer is not a JazzHR job feed", url=resp.url)
        jobs = []
        for node in root.iter("job"):
            def field(name: str, _node: etree._Element = node) -> str:
                return " ".join((_node.findtext(name) or "").split())

            if field("status").lower() not in ("", "open"):
                continue
            url = field("url")
            found = _JOB_ID.search(url)
            job_id, title = (found.group(1) if found else field("id")), field("title")
            if not job_id or not title:
                raise ParseError("a job in the feed has no id or title", url=resp.url)
            where, country = place(field("city"), field("state"), field("country")), iso2(field("country"))
            text = html_to_text(node.findtext("description") or "")
            jobs.append(JobListing(
                job_id=job_id, title=title, url=url or f"https://{ats_id}.applytojob.com/apply/{job_id}",
                locations=[where] if where else [], countries=[country] if country else [],
                employment_type=normalise_employment(field("type") or None),
                department=field("department") or None, description=text or None))
        return jobs, " ".join((root.findtext("company") or "").split()) or None
