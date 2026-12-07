import json
from pathlib import Path

import pytest

from jobportal.adapters import get_adapter
from jobportal.adapters.greenhouse import GreenhouseAdapter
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

FX = Path(__file__).parent.parent / "fixtures" / "greenhouse"
LIST = "boards-api.greenhouse.io/v1/boards/stripe/jobs"
SRC = Source(company="Stripe", ats_id="stripe")
ad = GreenhouseAdapter()


def fake(**routes) -> FakeFetcher:
    return FakeFetcher([("GET", LIST, FX / "stripe_jobs.json")])


async def listing(job_id: str):
    res = await ad.list_jobs(fake(), SRC)
    return next(j for j in res.jobs if j.job_id == job_id)


def test_registered_and_flags():
    assert isinstance(get_adapter("greenhouse"), GreenhouseAdapter)
    assert (ad.whole_list, ad.has_posted_date, ad.description_in_list) == (True, True, False)


async def test_list_parses_every_field():
    res = await ad.list_jobs(fake(), SRC)
    assert len(res.jobs) == 8 and res.complete and not res.not_modified
    assert res.total_reported == 8 and res.requests_made == 1
    j = await listing("8332467")
    assert j.title == "Account Executive, AI Sales"
    assert j.url == "https://stripe.com/jobs/search?gh_jid=8332467"
    assert j.locations == ["San Francisco, CA"]
    assert j.group_key == "3601697"
    assert j.description is None and j.employment_type is None and j.workplace is None
    assert j.extra == {"requisition_id": "See Opening ID", "updated_at": "2026-11-19T12:12:30-05:00"}


async def test_posted_at_is_first_published_not_updated_at():
    j = await listing("8201690")  # published 2026-09-14, updated 2026-12-01
    assert j.posted_at.isoformat() == "2026-09-14T" + j.posted_at.isoformat().split("T")[1]
    assert j.posted_at.month == 9 and j.posted_at.utcoffset().total_seconds() == 0


async def test_same_job_in_several_locations_shares_group_key():
    res = await ad.list_jobs(fake(), SRC)
    trio = [j for j in res.jobs if j.group_key == "3577367"]
    assert sorted(j.locations[0] for j in trio) == ["Chicago, IL", "New York, NY", "San Francisco, CA"]
    assert len({j.job_id for j in trio}) == 3
    assert len({j.group_key for j in res.jobs}) == 6


async def test_non_us_locations_kept_raw_without_guessing_country():
    j = await listing("8201690")
    assert j.locations == ["Dublin or Germany (Berlin or Remote)"]
    assert j.countries == []


async def test_etag_round_trip_and_304():
    seen = []

    def responder(method, url, kw):
        seen.append(kw.get("etag"))
        if kw.get("etag") == 'W/"abc"':
            return HttpResponse(304, url, {})
        return HttpResponse(200, url, {"etag": 'W/"abc"'}, (FX / "stripe_jobs.json").read_bytes())

    f = FakeFetcher([("GET", LIST, responder)])
    first = await ad.list_jobs(f, SRC)
    assert first.state.etag == 'W/"abc"' and len(first.jobs) == 8
    second = await ad.list_jobs(f, SRC, state=first.state)
    assert second.not_modified and second.jobs == [] and second.state == first.state
    assert seen == [None, 'W/"abc"']


async def test_expect_json_requested_and_html_is_blocked():
    f = FakeFetcher([("GET", LIST, HttpResponse(200, "u", {}, b"<html>Just a moment...</html>"))])
    with pytest.raises(BlockedError):
        await ad.list_jobs(f, SRC)
    assert f.calls[0][2]["expect_json"] is True


@pytest.mark.parametrize("exc", [RateLimitedError("slow", retry_after=3), ServerError("boom"), BlockedError("no")])
async def test_fetcher_errors_propagate(exc):
    def raiser(*a):
        raise exc

    with pytest.raises(type(exc)) as ei:
        await ad.list_jobs(FakeFetcher([("GET", LIST, raiser)]), SRC)
    assert ei.value is exc


@pytest.mark.parametrize("body", [b"{not json", b"[]", b'{"nojobs": 1}', b'{"jobs": {}}', b'{"jobs": ["x"]}',
                                  b'{"jobs": [{"id": 1, "title": "t"}]}', b'{"jobs": [{"id": 1, "title": "t", "absolute_url": "u", "first_published": "bad"}]}'])
async def test_malformed_payload_is_parse_error(body):
    f = FakeFetcher([("GET", LIST, HttpResponse(200, "u", {}, body))])
    with pytest.raises(ParseError):
        await ad.list_jobs(f, SRC)


async def test_missing_optional_fields_are_fine():
    body = json.dumps({"jobs": [{"id": 5, "title": "T", "absolute_url": "https://x/y"}]}).encode()
    res = await ad.list_jobs(FakeFetcher([("GET", LIST, HttpResponse(200, "u", {}, body))]), SRC)
    j = res.jobs[0]
    assert (j.job_id, j.locations, j.posted_at, j.group_key) == ("5", [], None, None) and res.total_reported is None


async def test_http_404_on_list_is_fetch_error():
    with pytest.raises(FetchError) as ei:
        await ad.list_jobs(FakeFetcher([("GET", LIST, HttpResponse(404, "u", {}, b"{}"))]), SRC)
    assert ei.value.status == 404


async def test_eu_board_uses_eu_host():
    f = FakeFetcher([("GET", "boards-api.eu.greenhouse.io/v1/boards/acme/jobs", {"jobs": []})])
    await ad.list_jobs(f, Source("Acme", "eu:acme"))
    assert f.calls[0][1] == "https://boards-api.eu.greenhouse.io/v1/boards/acme/jobs"


async def test_details_unescape_and_strip_html():
    f = FakeFetcher([("GET", f"{LIST}/8411021", FX / "stripe_job_detail.json")])
    lst = await listing("8411021")
    d = await ad.get_details(f, SRC, lst)
    assert f.calls[0][1].endswith("/v1/boards/stripe/jobs/8411021")
    assert d.description.startswith("Who we are\nAbout Stripe\nStripe is a financial")
    assert "<" not in d.description and "&lt;" not in d.description and "&amp;" not in d.description
    assert d.posted_at.isoformat() == "2026-11-23T10:29:30+00:00"


async def test_details_errors():
    lst = await listing("8411021")
    with pytest.raises(FetchError):
        await ad.get_details(FakeFetcher([("GET", "/jobs/", HttpResponse(404, "u", {}, b"{}"))]), SRC, lst)
    with pytest.raises(ParseError):
        await ad.get_details(FakeFetcher([("GET", "/jobs/", {"id": 1})]), SRC, lst)
    with pytest.raises(ParseError):
        await ad.get_details(FakeFetcher([("GET", "/jobs/", HttpResponse(200, "u", {}, b"oops"))]), SRC, lst)


async def test_probe_success_uses_company_name_from_jobs():
    r = await ad.probe(fake(), SRC)
    assert r.ok and r.job_count == 8 and r.board_name == "Stripe" and len(r.sample_titles) == 5


async def test_probe_falls_back_to_board_endpoint_for_name():
    body = {"jobs": [{"id": 1, "title": "T", "absolute_url": "u"}]}
    f = FakeFetcher([("GET", "/jobs", body), ("GET", "/v1/boards/stripe", FX / "stripe_board.json")])
    r = await ad.probe(f, SRC)
    assert r.ok and r.board_name == "Stripe" and len(f.calls) == 2


async def test_probe_empty_board_is_not_ok():
    f = FakeFetcher([("GET", "/jobs", {"jobs": []}), ("GET", "/v1/boards/stripe", FX / "stripe_board.json")])
    r = await ad.probe(f, SRC)
    assert not r.ok and r.job_count == 0 and r.board_name == "Stripe"


async def test_probe_failures():
    r = await ad.probe(FakeFetcher([("GET", "/jobs", HttpResponse(404, "u", {}, b'{"status":404}'))]), SRC)
    assert not r.ok and "not found" in r.reason
    r = await ad.probe(FakeFetcher([("GET", "/jobs", HttpResponse(200, "u", {}, b"garbage"))]), SRC)
    assert not r.ok
    with pytest.raises(BlockedError):
        await ad.probe(FakeFetcher([("GET", "/jobs", HttpResponse(200, "u", {}, b"<html>"))]), SRC)


@pytest.mark.parametrize("url,expected", [
    ("https://boards.greenhouse.io/stripe", "stripe"),
    ("https://boards.greenhouse.io/stripe/jobs/8332467", "stripe"),
    ("https://job-boards.greenhouse.io/anthropic?gh_src=x", "anthropic"),
    ("https://job-boards.eu.greenhouse.io/acme/jobs/1", "eu:acme"),
    ("https://boards.greenhouse.io/embed/job_board?for=airbnb", "airbnb"),
    ("https://boards.greenhouse.io/embed/job_app?for=airbnb&token=1", "airbnb"),
    ("//boards.greenhouse.io/figma", "figma"),
    ("https://boards-api.eu.greenhouse.io/v1/boards/acme/jobs", "eu:acme"),
    ("https://stripe.com/jobs/search?gh_jid=8332467", None),
    ("https://grnh.se/abc123", None),
    ("https://boards.greenhouse.io/", None),
    ("https://boards.greenhouse.io/embed/job_board", None),
    ("https://greenhouse.io/careers", None),
    ("https://jobs.lever.co/stripe", None),
    ("https://notgreenhouse.io/stripe", None),
])
def test_detect(url, expected):
    assert GreenhouseAdapter.detect(url) == expected
