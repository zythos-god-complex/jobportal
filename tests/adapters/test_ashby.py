import json
from pathlib import Path

import pytest

from jobportal.adapters import get_adapter
from jobportal.adapters.ashby import AshbyAdapter
from jobportal.errors import (
    BlockedError,
    FetchError,
    ParseError,
    RateLimitedError,
    ServerError,
)
from jobportal.fetch.fake import FakeFetcher
from jobportal.fetch.types import HttpResponse
from jobportal.models import Source

FX = Path(__file__).parent.parent / "fixtures" / "ashby" / "ramp_board.json"
URL = "api.ashbyhq.com/posting-api/job-board/ramp"
SRC = Source(company="Ramp", ats_id="ramp")
ad = AshbyAdapter()


def raw() -> dict:
    return json.loads(FX.read_text())


def fake(body=None) -> FakeFetcher:
    return FakeFetcher([("GET", URL, FX if body is None else HttpResponse(200, URL, {}, json.dumps(body).encode()))])


def board(**job) -> dict:
    base = {"id": "1", "title": "T", "jobUrl": "https://jobs.ashbyhq.com/ramp/1", "isListed": True}
    return {"jobs": [{**base, **job}]}


def test_registered_and_flags():
    assert isinstance(get_adapter("ashby"), AshbyAdapter)
    assert (ad.whole_list, ad.has_posted_date, ad.description_in_list) == (True, True, True)


async def test_list_parses_every_field_and_skips_unlisted():
    f = fake()
    res = await ad.list_jobs(f, SRC)
    assert len(res.jobs) == 7 and res.complete and res.requests_made == 1  # 8 in file, 1 isListed false
    assert "unlisted-0001" not in {j.job_id for j in res.jobs}
    assert f.calls[0][2]["params"] == {"includeCompensation": "true"} and f.calls[0][2]["expect_json"] is True
    r, j = raw()["jobs"][0], res.jobs[0]
    assert (j.job_id, j.url) == (r["id"], r["jobUrl"])
    assert j.title == r["title"].strip() and not j.title.startswith(" ")
    assert j.department == r["department"] and j.group_key is None
    assert j.employment_type == "full_time" and j.workplace == "hybrid"
    assert j.posted_at.isoformat() == "2026-04-07T17:12:35.753000+00:00"
    assert j.description.startswith("ABOUT RAMP")


async def test_locations_primary_then_secondary_with_country_names_mapped_to_iso2():
    j = (await ad.list_jobs(fake(), SRC)).jobs[0]
    assert j.locations == ["New York, NY (HQ)", "Remote (Canada)", "Remote (US)", "Miami, FL"]
    assert j.countries == ["US", "CA"]  # "USA" and "United States" both -> US, deduplicated, order kept


async def test_us_variants_and_non_us():
    res = await ad.list_jobs(fake(), SRC)
    names = {r["address"]["postalAddress"]["addressCountry"]: j.countries[0] for r, j in zip(raw()["jobs"], res.jobs)}
    assert names["USA"] == "US" and names["United States"] == "US" and names["Canada"] == "CA"


async def test_employment_and_workplace_normalisation():
    res = await ad.list_jobs(fake(), SRC)
    combos = {(r["employmentType"], j.employment_type, r["workplaceType"], j.workplace) for r, j in zip(raw()["jobs"], res.jobs)}
    assert ("Intern", "internship", "Hybrid", "hybrid") in combos
    assert ("Temporary", "temporary", "OnSite", "onsite") in combos
    assert ("FullTime", "full_time", "Remote", "remote") in combos


async def test_missing_optional_fields_are_fine():
    j = (await ad.list_jobs(fake(board()), SRC)).jobs[0]
    assert (j.locations, j.countries, j.posted_at, j.employment_type, j.workplace, j.department, j.description) == ([], [], None, None, None, None, "")


async def test_description_falls_back_to_html():
    j = (await ad.list_jobs(fake(board(descriptionHtml="<p>Hi&nbsp;there</p><ul><li>A</li></ul>")), SRC)).jobs[0]
    assert j.description == "Hi there\n- A"


async def test_get_details_uses_list_description():
    j = (await ad.list_jobs(fake(), SRC)).jobs[0]
    f = fake()
    assert (await ad.get_details(f, SRC, j)).description == j.description and f.calls == []


async def test_etag_round_trip_and_304():
    seen = []

    def responder(method, url, kw):
        seen.append(kw.get("etag"))
        if kw.get("etag"):
            return HttpResponse(304, url, {})
        return HttpResponse(200, url, {"etag": 'W/"job-board:1"'}, FX.read_bytes())

    f = FakeFetcher([("GET", URL, responder)])
    first = await ad.list_jobs(f, SRC)
    second = await ad.list_jobs(f, SRC, state=first.state)
    assert first.state.etag == 'W/"job-board:1"' and second.not_modified and second.jobs == [] and second.state == first.state
    assert seen == [None, 'W/"job-board:1"']


async def test_html_instead_of_json_is_blocked():
    with pytest.raises(BlockedError):
        await ad.list_jobs(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, b"<html>"))]), SRC)


@pytest.mark.parametrize("exc", [RateLimitedError("slow"), ServerError("boom"), BlockedError("no")])
async def test_fetcher_errors_propagate(exc):
    def raiser(*a):
        raise exc

    with pytest.raises(type(exc)) as ei:
        await ad.list_jobs(FakeFetcher([("GET", URL, raiser)]), SRC)
    assert ei.value is exc


@pytest.mark.parametrize("body", [b"{oops", b"[]", b'{"jobs": null}', b'{"nojobs": []}', b'{"jobs": [1]}', b'{"jobs": [{"id": "1", "title": "t"}]}',
                                  b'{"jobs": [{"id": "1", "title": "t", "jobUrl": "u", "publishedAt": "nope"}]}'])
async def test_malformed_payload_is_parse_error(body):
    with pytest.raises(ParseError):
        await ad.list_jobs(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, body))]), SRC)


async def test_404_is_fetch_error_and_empty_board_is_valid():
    with pytest.raises(FetchError) as ei:
        await ad.list_jobs(FakeFetcher([("GET", URL, HttpResponse(404, "u", {}, b"{}"))]), SRC)
    assert ei.value.status == 404
    assert (await ad.list_jobs(fake({"jobs": []}), SRC)).jobs == []


async def test_never_uses_the_disallowed_hosted_api():
    f = fake()
    await ad.list_jobs(f, SRC)
    await ad.probe(f, SRC)
    assert all(url.startswith("https://api.ashbyhq.com/posting-api/") for _, url, _ in f.calls)


async def test_probe_success_failures_and_empty():
    r = await ad.probe(fake(), SRC)
    assert r.ok and r.job_count == 8 and len(r.sample_titles) == 5 and "jobs.ashbyhq.com/ramp/" in r.evidence
    r = await ad.probe(FakeFetcher([("GET", URL, HttpResponse(404, "u", {}, b"{}"))]), SRC)
    assert not r.ok and "not found" in r.reason
    assert not (await ad.probe(fake({"jobs": []}), SRC)).ok
    assert not (await ad.probe(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, b"junk"))]), SRC)).ok
    with pytest.raises(BlockedError):
        await ad.probe(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, b"<html>"))]), SRC)


@pytest.mark.parametrize("url,expected", [
    ("https://jobs.ashbyhq.com/ramp", "ramp"),
    ("https://jobs.ashbyhq.com/ramp/34413f8d-26bf-4bbc-8ade-eb309a0e2245", "ramp"),
    ("https://jobs.ashbyhq.com/ramp/34413f8d/application?utm_source=x", "ramp"),
    ("//jobs.ashbyhq.com/openai", "openai"),
    ("https://api.ashbyhq.com/posting-api/job-board/ramp?includeCompensation=true", "ramp"),
    ("https://jobs.ashbyhq.com/api/non-user-graphql?op=x", None),
    ("https://jobs.ashbyhq.com/", None),
    ("https://www.ashbyhq.com/", None),
    ("https://api.ashbyhq.com/other", None),
    ("https://jobs.lever.co/ramp", None),
    ("https://ramp.com/careers?ashby_jid=1", None),
    ("https://jobs.ashbyhq.com.evil.example/ramp", None),
])
def test_detect(url, expected):
    assert AshbyAdapter.detect(url) == expected
