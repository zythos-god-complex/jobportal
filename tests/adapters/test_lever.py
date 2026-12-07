import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from jobportal.adapters import get_adapter
from jobportal.adapters._common import clean_text
from jobportal.adapters.lever import LeverAdapter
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

FX = Path(__file__).parent.parent / "fixtures" / "lever" / "palantir_postings.json"
URL = "api.lever.co/v0/postings/palantir"
SRC = Source(company="Palantir", ats_id="palantir")
ad = LeverAdapter()


def raw() -> list[dict]:
    return json.loads(FX.read_text())


def fake(body=None) -> FakeFetcher:
    return FakeFetcher([("GET", URL, FX if body is None else HttpResponse(200, URL, {}, json.dumps(body).encode()))])


async def by_country(country: str, commitment: str | None = None):
    res = await ad.list_jobs(fake(), SRC)
    return next(j for j, r in zip(res.jobs, raw()) if r["country"] == country and (commitment is None or r["categories"]["commitment"] == commitment))


def test_registered_and_flags():
    assert isinstance(get_adapter("lever"), LeverAdapter)
    assert (ad.whole_list, ad.has_posted_date, ad.description_in_list) == (True, True, True)


async def test_list_parses_every_field():
    f = fake()
    res = await ad.list_jobs(f, SRC)
    r0, j0 = raw()[0], res.jobs[0]
    assert len(res.jobs) == 7 and res.complete and res.total_reported == 7 and res.requests_made == 1
    assert f.calls[0][2]["params"] == {"mode": "json"} and f.calls[0][2]["expect_json"] is True
    assert (j0.job_id, j0.title, j0.url) == (r0["id"], r0["text"], r0["hostedUrl"])
    assert j0.locations == ["New York, NY"] and j0.countries == ["US"]
    assert j0.department == "Dev" and j0.group_key is None
    assert j0.employment_type == "full_time" and j0.workplace == "hybrid"
    assert j0.posted_at == datetime.fromtimestamp(r0["createdAt"] / 1000, tz=UTC) and j0.posted_at.year == 2024
    assert j0.description and "<" not in j0.description and "\u00a0" not in j0.description


async def test_description_includes_requirement_lists_and_closing_text():
    r = raw()[0]
    j = (await ad.list_jobs(fake(), SRC)).jobs[0]
    assert j.description.startswith(r["descriptionPlain"].split("\n")[0])
    section = r["lists"][0]["text"]
    assert section in j.description
    assert j.description.index(section) > j.description.index(r["descriptionPlain"].split("\n")[0])
    assert j.description.rstrip().endswith(clean_text(r["additionalPlain"]).splitlines()[-1])
    assert "- " in j.description  # list items rendered as bullets


async def test_us_and_non_us_countries():
    assert (await by_country("GB")).countries == ["GB"]
    assert (await by_country("SG")).countries == ["SG"]
    assert (await by_country("FR")).countries == ["FR"]
    assert (await by_country("US")).countries == ["US"]


async def test_employment_and_workplace_normalisation():
    res = await ad.list_jobs(fake(), SRC)
    combos = {(r["categories"]["commitment"], j.employment_type, r["workplaceType"], j.workplace) for r, j in zip(raw(), res.jobs)}
    assert ("Internship", "internship", "onsite", "onsite") in combos
    assert ("Scholarship", "other", "remote", "remote") in combos
    assert ("Fixed-Term", "contract", "onsite", "onsite") in combos


async def test_unspecified_workplace_and_missing_commitment_are_none():
    body = [{"id": "1", "text": "T", "hostedUrl": "https://jobs.lever.co/x/1", "workplaceType": "unspecified", "categories": {}}]
    j = (await ad.list_jobs(fake(body), SRC)).jobs[0]
    assert (j.workplace, j.employment_type, j.locations, j.countries, j.posted_at, j.department) == (None, None, [], [], None, None)


async def test_multi_location_posting_uses_all_locations():
    body = raw()[:1]
    body[0]["categories"]["allLocations"] = ["New York, NY", "London, United Kingdom", "Paris, France", "New York, NY"]
    j = (await ad.list_jobs(fake(body), SRC)).jobs[0]
    assert j.locations == ["New York, NY", "London, United Kingdom", "Paris, France"]
    assert j.countries == ["US", "GB", "FR"]


async def test_etag_round_trip_and_304():
    seen = []

    def responder(method, url, kw):
        seen.append(kw.get("etag"))
        if kw.get("etag"):
            return HttpResponse(304, url, {})
        return HttpResponse(200, url, {"etag": 'W/"x1"'}, FX.read_bytes())

    f = FakeFetcher([("GET", URL, responder)])
    first = await ad.list_jobs(f, SRC)
    second = await ad.list_jobs(f, SRC, state=first.state)
    assert first.state.etag == 'W/"x1"' and second.not_modified and second.jobs == [] and second.state == first.state
    assert seen == [None, 'W/"x1"']


async def test_html_instead_of_json_is_blocked():
    with pytest.raises(BlockedError):
        await ad.list_jobs(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, b"<!doctype html>"))]), SRC)


@pytest.mark.parametrize("exc", [RateLimitedError("slow"), ServerError("boom"), BlockedError("no")])
async def test_fetcher_errors_propagate(exc):
    def raiser(*a):
        raise exc

    with pytest.raises(type(exc)) as ei:
        await ad.list_jobs(FakeFetcher([("GET", URL, raiser)]), SRC)
    assert ei.value is exc


@pytest.mark.parametrize("body", [b"nope", b'{"ok": false, "error": "Document not found"}', b'["x"]', b'[{"id": "1"}]',
                                  b'[{"id": "1", "text": "t", "hostedUrl": "u", "createdAt": "abc"}]'])
async def test_malformed_payload_is_parse_error(body):
    with pytest.raises(ParseError):
        await ad.list_jobs(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, body))]), SRC)


async def test_empty_list_is_valid_and_404_is_fetch_error():
    assert (await ad.list_jobs(fake([]), SRC)).jobs == []
    with pytest.raises(FetchError) as ei:
        await ad.list_jobs(FakeFetcher([("GET", URL, HttpResponse(404, "u", {}, b'{"ok":false}'))]), SRC)
    assert ei.value.status == 404


async def test_eu_site_uses_eu_host():
    f = FakeFetcher([("GET", "api.eu.lever.co/v0/postings/acme", [])])
    await ad.list_jobs(f, Source("Acme", "eu:acme"))
    assert f.calls[0][1] == "https://api.eu.lever.co/v0/postings/acme"


async def test_get_details_uses_list_description():
    j = (await ad.list_jobs(fake(), SRC)).jobs[0]
    f = fake()
    assert (await ad.get_details(f, SRC, j)).description == j.description
    assert f.calls == []


async def test_probe_success():
    r = await ad.probe(fake(), SRC)
    assert r.ok and r.job_count == 7 and len(r.sample_titles) == 5 and "jobs.lever.co/palantir/" in r.evidence


async def test_probe_failures_and_empty():
    r = await ad.probe(FakeFetcher([("GET", URL, HttpResponse(404, "u", {}, b'{"ok":false}'))]), SRC)
    assert not r.ok and "not found" in r.reason
    assert not (await ad.probe(fake([]), SRC)).ok
    r = await ad.probe(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, b"junk"))]), SRC)
    assert not r.ok
    with pytest.raises(BlockedError):
        await ad.probe(FakeFetcher([("GET", URL, HttpResponse(200, "u", {}, b"<html>"))]), SRC)


@pytest.mark.parametrize("url,expected", [
    ("https://jobs.lever.co/palantir", "palantir"),
    ("https://jobs.lever.co/palantir/9aadca04-df88-4b46-95d8-c3b2628b30b0", "palantir"),
    ("https://jobs.lever.co/palantir/9aadca04/apply?lever-source=x", "palantir"),
    ("https://jobs.eu.lever.co/acme", "eu:acme"),
    ("//jobs.lever.co/netflix", "netflix"),
    ("https://api.lever.co/v0/postings/palantir?mode=json", "palantir"),
    ("https://api.eu.lever.co/v0/postings/acme", "eu:acme"),
    ("https://jobs.lever.co/", None),
    ("https://lever.co/customers", None),
    ("https://www.lever.co/", None),
    ("https://jobs.ashbyhq.com/ramp", None),
    ("https://boards.greenhouse.io/stripe", None),
    ("https://evil-jobs.lever.co.example.com/x", None),
    ("https://palantir.com/careers?lever-source=1", None),
])
def test_detect(url, expected):
    assert LeverAdapter.detect(url) == expected
