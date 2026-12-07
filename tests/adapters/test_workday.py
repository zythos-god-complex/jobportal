import json
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from jobportal.adapters import detect_family, get_adapter
from jobportal.adapters.workday import (
    RESULT_CAP,
    WorkdayAdapter,
    parse_relative_posted,
    parse_sites_from_robots,
)
from jobportal.errors import BlockedError, FetchError, ParseError
from jobportal.fetch.fake import FakeFetcher
from jobportal.fetch.types import HttpResponse
from jobportal.models import Source

FX = Path(__file__).parent.parent / "fixtures" / "workday"
TODAY = date(2026, 12, 7)
JOBS = "salesforce.wd12.myworkdayjobs.com/wday/cxs/salesforce/External_Career_Site/jobs"
SRC = Source(company="Salesforce", ats_id="salesforce|wd12|External_Career_Site")
ad = WorkdayAdapter(today=lambda: TODAY)
COUNTRY_PARAM = "CF_-_REC_-_Country"


def posting(i: int, posted: str = "Posted Today") -> dict:
    return {"title": f"Job {i}", "externalPath": f"/job/X/Job-{i}_JR{i}", "locationsText": "Berlin", "postedOn": posted, "bulletFields": [f"JR{i}"]}


def paged_site(total: int, *, facets: list | None = None):
    """Responder that serves `total` synthetic postings the way Workday does: total only on offset 0."""
    def respond(method, url, kw):
        body = kw["json"]
        applied = body["appliedFacets"]
        ids = list(range(total)) if not applied else list(range(applied_count(applied)))
        off = body["offset"]
        data = {"total": len(ids) if off == 0 else 0, "jobPostings": [posting(i) for i in ids[off:off + 20]], "userAuthenticated": False}
        if off == 0:
            data["facets"] = facets or []
        return HttpResponse(200, url, {"content-type": "application/json"}, json.dumps(data).encode())
    return respond


SLICES: dict[str, int] = {}


def applied_count(applied: dict) -> int:
    return SLICES[applied[COUNTRY_PARAM][0]]


def fake(responder) -> FakeFetcher:
    return FakeFetcher([("POST", JOBS, responder)])


def bodies(f: FakeFetcher) -> list[dict]:
    return [kw["json"] for _, _, kw in f.calls]


async def test_real_first_page_fixture():
    f = fake(FX / "salesforce_list_page0.json")
    res = await ad.list_jobs(f, SRC)
    assert len(res.jobs) == 5 and [j.job_id for j in res.jobs][:3] == ["JR370690", "JR370329", "JR368974"]
    first = res.jobs[0]
    assert first.job_id == "JR370690" and first.group_key == "JR370690"
    assert first.title == "Product Security Architect"
    assert first.url == "https://salesforce.wd12.myworkdayjobs.com/External_Career_Site/job/Washington---Bellevue/Product-Security-Architect_JR370690"
    assert first.locations == [] and first.extra["locations_text"] == "2 Locations"
    assert first.posted_at == datetime(2026, 12, 7, tzinfo=UTC) and first.extra["posted_precision"] == "day"
    assert first.extra["external_path"].startswith("/job/Washington---Bellevue/")
    named = next(j for j in res.jobs if j.locations)
    assert named.locations and not named.locations[0].endswith("Locations")
    assert res.total_reported == 1511
    # 5 postings in the fixture is a short page of a 1511-job site: the list is not finished but ends (page < 20)
    assert res.requests_made == 1


async def test_request_shape_and_expect_json():
    f = fake(FX / "salesforce_list_page0.json")
    await ad.list_jobs(f, SRC)
    method, url, kw = f.calls[0]
    assert method == "POST" and url == "https://salesforce.wd12.myworkdayjobs.com/wday/cxs/salesforce/External_Career_Site/jobs"
    assert kw["json"] == {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}
    assert kw["expect_json"] is True


async def test_full_read_is_complete_and_total_only_from_first_page():
    f = fake(paged_site(45))
    res = await ad.list_jobs(f, SRC)
    assert [b["offset"] for b in bodies(f)] == [0, 20, 40]
    assert len(res.jobs) == 45 and res.complete is True and res.total_reported == 45 and res.requests_made == 3


async def test_exact_multiple_of_page_size_stops_without_extra_request():
    f = fake(paged_site(40))
    res = await ad.list_jobs(f, SRC)
    assert len(res.jobs) == 40 and res.complete is True and len(f.calls) == 2


async def test_stop_at_seen_after_fully_seen_page():
    f = fake(paged_site(100))
    seen = {f"JR{i}" for i in range(20)}
    res = await ad.list_jobs(f, SRC, is_seen=seen.__contains__)
    assert len(f.calls) == 1 and len(res.jobs) == 20 and res.complete is False


async def test_partially_seen_first_page_continues():
    f = fake(paged_site(100))
    seen = {f"JR{i}" for i in range(19)} | {f"JR{i}" for i in range(20, 40)}
    res = await ad.list_jobs(f, SRC, is_seen=seen.__contains__)
    assert [b["offset"] for b in bodies(f)] == [0, 20] and res.complete is False and len(res.jobs) == 40


async def test_fully_seen_last_page_is_still_complete():
    f = fake(paged_site(30))
    res = await ad.list_jobs(f, SRC, is_seen=lambda _id: int(_id[2:]) >= 20)
    assert len(f.calls) == 2 and res.complete is True


async def test_empty_tenant():
    f = fake({"total": 0, "jobPostings": [], "facets": [], "userAuthenticated": False})
    res = await ad.list_jobs(f, SRC)
    assert res.jobs == [] and res.complete is True and res.total_reported == 0


async def test_duplicate_requisition_across_pages_is_listed_once():
    def respond(method, url, kw):
        off = kw["json"]["offset"]
        ps = [posting(i) for i in range(20)] if off == 0 else [posting(19)] + [posting(i) for i in range(20, 25)]
        return {"total": 25 if off == 0 else 0, "jobPostings": ps, "facets": []}
    res = await ad.list_jobs(fake(respond), SRC)
    assert [j.job_id for j in res.jobs] == [f"JR{i}" for i in range(25)]


async def test_job_id_falls_back_to_path_tail():
    p = {"title": "T", "externalPath": "/job/A/Some-Title_R-99", "locationsText": "A", "postedOn": "Posted Yesterday"}
    res = await ad.list_jobs(fake({"total": 1, "jobPostings": [p, {**p, "externalPath": "/job/B/Other_R-1", "bulletFields": []}], "facets": []}), SRC)
    assert [j.job_id for j in res.jobs] == ["Some-Title_R-99", "Other_R-1"]
    assert res.jobs[0].group_key is None


# --- over the 2000 cap -------------------------------------------------------------------------------------------

def country_facets(counts: dict[str, int]) -> list:
    for cid, n in counts.items():
        SLICES[cid] = n
    return [{"facetParameter": COUNTRY_PARAM, "descriptor": "Country",
             "values": [{"descriptor": cid.upper(), "id": cid, "count": n} for cid, n in counts.items()]}]


async def test_over_cap_with_country_facet_slices_by_country():
    f = fake(paged_site(2100, facets=country_facets({"us": 41, "ie": 20, "xx": 2100 - 61 + 0})))
    # third slice is itself over the cap: it must be cut at the cap and reported incomplete
    res = await ad.list_jobs(f, SRC)
    sliced = [b["appliedFacets"] for b in bodies(f)[1:]]
    assert {"us", "ie", "xx"} == {v[COUNTRY_PARAM][0] for v in sliced}
    assert res.complete is False and res.total_reported == 2100
    assert max(b["offset"] for b in bodies(f)) <= RESULT_CAP


async def test_over_cap_slices_each_under_cap_are_complete():
    total = RESULT_CAP + 5
    facets = country_facets({"us": 1500, "ie": 400, "de": 105})
    f = fake(paged_site(total, facets=facets))
    res = await ad.list_jobs(f, SRC)
    assert res.complete is True
    assert len(res.jobs) == 1500  # synthetic site reuses ids 0..n-1 across slices, so ids overlap by design
    assert all(b["appliedFacets"] for b in bodies(f)[1:])


async def test_over_cap_slices_missing_some_postings_is_incomplete():
    facets = country_facets({"us": 1000, "ie": 500})  # 1500 < 2100: 600 postings have no country
    res = await ad.list_jobs(fake(paged_site(2100, facets=facets)), SRC)
    assert res.complete is False


async def test_over_cap_without_facets_stops_at_cap():
    f = fake(paged_site(2300))
    res = await ad.list_jobs(f, SRC)
    assert res.complete is False and len(res.jobs) == RESULT_CAP
    assert max(b["offset"] for b in bodies(f)) == RESULT_CAP - 20


async def test_over_cap_without_facets_logs_reason(caplog):
    with caplog.at_level("WARNING"):
        await ad.list_jobs(fake(paged_site(2300)), SRC)
    assert "no country facet" in caplog.text


async def test_country_facet_helper_reads_real_fixture():
    from jobportal.adapters.workday import country_facet
    param, values = country_facet(json.loads((FX / "salesforce_list_page0.json").read_text()))
    assert param.endswith("Country_from_Job_Posting_Location_Extended")
    assert values[0] == {"descriptor": "United States of America", "id": "bc33aa3152ec42d4995f4791a106ed09", "count": 567}


# --- relative dates ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,expected,precision", [
    ("Posted Today", date(2026, 12, 7), "day"),
    ("Posted Yesterday", date(2026, 12, 6), "day"),
    ("Posted 1 Day Ago", date(2026, 12, 6), "day"),
    ("Posted 3 Days Ago", date(2026, 12, 4), "day"),
    ("Posted 29 Days Ago", date(2026, 11, 8), "day"),
    ("Posted 30+ Days Ago", date(2026, 11, 7), "30+"),
    ("posted today", date(2026, 12, 7), "day"),
])
def test_relative_dates(text, expected, precision):
    dt, prec = parse_relative_posted(text, TODAY)
    assert dt == datetime(expected.year, expected.month, expected.day, tzinfo=UTC) and prec == precision


@pytest.mark.parametrize("text", [None, "", "Heute veröffentlicht", "Posted Soon", "Posted -1 Days Ago"])
def test_relative_dates_unrecognised(text):
    assert parse_relative_posted(text, TODAY) == (None, None)


async def test_unrecognised_posted_text_gives_no_date():
    res = await ad.list_jobs(fake({"total": 1, "jobPostings": [posting(1, "Gestern veröffentlicht")], "facets": []}), SRC)
    assert res.jobs[0].posted_at is None and "posted_precision" not in res.jobs[0].extra


# --- details -----------------------------------------------------------------------------------------------------

async def test_details_from_real_fixture():
    listing = (await ad.list_jobs(fake(FX / "salesforce_list_page0.json"), SRC)).jobs[0]
    f = FakeFetcher([("GET", "/wday/cxs/salesforce/External_Career_Site/job/Washington---Bellevue/Product-Security-Architect_JR370690", FX / "salesforce_detail.json")])
    d = await ad.get_details(f, SRC, listing)
    assert f.calls[0][2]["expect_json"] is True
    assert d.posted_at == datetime(2026, 12, 7, tzinfo=UTC)
    assert d.locations == ["Washington - Bellevue", "California - San Francisco"]
    assert d.countries == ["US"]
    assert d.employment_type == "full_time"
    assert d.workplace is None  # "Office Tech-Flexible" is not one of onsite/hybrid/remote
    assert d.extra["jobReqId"] == "JR370690" and d.extra["externalUrl"].endswith("Product-Security-Architect_JR370690")
    assert "<" not in d.description and "applying for a maximum of 3 roles" in d.description


async def test_details_country_falls_back_to_name():
    info = {"jobDescription": "<p>Hi</p>", "country": {"descriptor": "Ireland", "id": "x"}, "startDate": "2026-12-01", "remoteType": "Remote", "timeType": "Part time"}
    f = FakeFetcher([("GET", "/job/", {"jobPostingInfo": info})])
    from jobportal.models import JobListing
    d = await ad.get_details(f, SRC, JobListing("1", "T", "u", extra={"external_path": "/job/a/b_1"}))
    assert d.countries == ["IE"] and d.workplace == "remote" and d.employment_type == "part_time" and d.locations is None


async def test_details_shape_change_is_parse_error():
    from jobportal.models import JobListing
    f = FakeFetcher([("GET", "/job/", {"somethingElse": {}})])
    with pytest.raises(ParseError):
        await ad.get_details(f, SRC, JobListing("1", "T", "u", extra={"external_path": "/job/a/b_1"}))


async def test_details_404_is_fetch_error():
    from jobportal.models import JobListing
    f = FakeFetcher([("GET", "/job/", HttpResponse(404, "u", {}, b"{}"))])
    with pytest.raises(FetchError) as e:
        await ad.get_details(f, SRC, JobListing("1", "T", "u", extra={"external_path": "/job/a/b_1"}))
    assert e.value.status == 404


# --- blocks and shape changes ------------------------------------------------------------------------------------

async def test_html_instead_of_json_is_blocked():
    f = fake(HttpResponse(200, "u", {"content-type": "text/html"}, (FX / "nvidia_challenge.html").read_bytes()))
    with pytest.raises(BlockedError):
        await ad.list_jobs(f, SRC)


async def test_challenge_fixture_is_detected_by_the_real_detector():
    from jobportal.fetch.challenge import detect_block
    body = (FX / "nvidia_challenge.html").read_bytes()
    assert detect_block(429, {"content-type": "text/html; charset=UTF-8", "cf-mitigated": "challenge"}, body, expect_json=True)


async def test_challenge_raised_by_fetcher_propagates_from_list_and_probe():
    def blocked(method, url, kw):
        raise BlockedError("challenge", url=url, status=429)
    with pytest.raises(BlockedError):
        await ad.list_jobs(fake(blocked), SRC)
    with pytest.raises(BlockedError):
        await ad.probe(fake(blocked), SRC)


@pytest.mark.parametrize("payload", [
    [],                                          # not an object
    {"jobPostings": []},                         # no total
    {"total": "12", "jobPostings": []},          # total not an int
    {"total": 1},                                # no jobPostings
    {"total": 1, "jobPostings": [{"title": "x"}]},  # posting without externalPath
    {"total": 1, "jobPostings": ["x"]},
])
async def test_shape_change_is_parse_error(payload):
    with pytest.raises(ParseError):
        await ad.list_jobs(fake(payload), SRC)


async def test_invalid_json_is_parse_error():
    f = fake(HttpResponse(200, "u", {"content-type": "application/json"}, b"{nope"))
    with pytest.raises(ParseError):
        await ad.list_jobs(f, SRC)


async def test_http_error_status_is_fetch_error():
    with pytest.raises(FetchError):
        await ad.list_jobs(fake(HttpResponse(422, "u", {}, b"{}")), SRC)


async def test_later_page_failure_propagates_not_swallowed():
    def respond(method, url, kw):
        if kw["json"]["offset"] == 0:
            return {"total": 60, "jobPostings": [posting(i) for i in range(20)], "facets": []}
        return HttpResponse(500, url, {}, b"{}")
    with pytest.raises(FetchError):
        await ad.list_jobs(fake(respond), SRC)


# --- probe -------------------------------------------------------------------------------------------------------

async def test_probe_ok():
    r = await ad.probe(fake(FX / "salesforce_list_page0.json"), SRC)
    assert r.ok and r.job_count == 1511 and r.sample_titles[0] == "Product Security Architect"


async def test_probe_uses_small_page():
    f = fake(FX / "salesforce_list_page0.json")
    await ad.probe(f, SRC)
    assert bodies(f)[0]["limit"] == 5


async def test_probe_empty_site_not_ok():
    r = await ad.probe(fake({"total": 0, "jobPostings": []}), SRC)
    assert not r.ok and r.job_count == 0


async def test_probe_unknown_site_and_bad_shape():
    assert not (await ad.probe(fake(HttpResponse(422, "u", {}, b"{}")), SRC)).ok
    assert not (await ad.probe(fake({"hello": 1}), SRC)).ok


# --- detect / registry / robots ----------------------------------------------------------------------------------

@pytest.mark.parametrize("url,expected", [
    ("https://salesforce.wd12.myworkdayjobs.com/External_Career_Site", "salesforce|wd12|External_Career_Site"),
    ("https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site", "salesforce|wd12|External_Career_Site"),
    ("https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site/", "salesforce|wd12|External_Career_Site"),
    ("https://salesforce.wd12.myworkdayjobs.com/en-US/External_Career_Site/job/Washington---Bellevue/X_JR1", "salesforce|wd12|External_Career_Site"),
    ("https://salesforce.wd12.myworkdayjobs.com/External_Career_Site/job/X/Y_JR1?q=1", "salesforce|wd12|External_Career_Site"),
    ("https://nvidia.wd5.myworkdayjobs.com/fr-FR/NVIDIAExternalCareerSite/details/abc", "nvidia|wd5|NVIDIAExternalCareerSite"),
    ("https://salesforce.wd12.myworkdayjobs.com/wday/cxs/salesforce/External_Career_Site/jobs", "salesforce|wd12|External_Career_Site"),
    ("https://salesforce.wd12.myworkdayjobs.com/wday/cxs/salesforce/Tableau/job/x/y_1", "salesforce|wd12|Tableau"),
    ("HTTPS://Acme.WD1.MyWorkdayJobs.com/Careers", "acme|wd1|Careers"),
    ("acme.wd3.myworkdayjobs.com/Careers", "acme|wd3|Careers"),
    ("https://acme.wd103.myworkdayjobs.com/en-GB/acme_jobs/", "acme|wd103|acme_jobs"),
])
def test_detect_positive(url, expected):
    assert WorkdayAdapter.detect(url) == expected


@pytest.mark.parametrize("url", [
    "https://salesforce.wd12.myworkdayjobs.com/",
    "https://salesforce.wd12.myworkdayjobs.com",
    "https://salesforce.wd12.myworkdayjobs.com/robots.txt",
    "https://salesforce.wd12.myworkdayjobs.com/wday/cxs/salesforce",
    "https://salesforce.wd12.myworkdayjobs.com/en-US/",
    "https://www.myworkdayjobs.com/Careers",
    "https://boards.greenhouse.io/stripe",
    "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001",
    "https://example.com/salesforce.wd12.myworkdayjobs.com/Careers",
    "",
])
def test_detect_negative(url):
    assert WorkdayAdapter.detect(url) is None


def test_registered_and_flags():
    a = get_adapter("workday")
    assert isinstance(a, WorkdayAdapter) and a.newest_first and not a.whole_list and a.has_posted_date
    assert detect_family("https://nvidia.wd5.myworkdayjobs.com/en-US/Site") == ("workday", "nvidia|wd5|Site")


def test_bad_ats_id():
    with pytest.raises(ValueError):
        from jobportal.adapters.workday import parse_ats_id
        parse_ats_id("salesforce|External_Career_Site")


def test_parse_sites_from_robots():
    text = """Sitemap: https://salesforce.wd12.myworkdayjobs.com/External_Career_Site/siteMap.xml
Sitemap: https://salesforce.wd12.myworkdayjobs.com/Tableau/siteMap.xml

User-agent: *
Allow: /External_Career_Site/
Allow: /Tableau/
Allow: /Slack/
Allow: /wday/
Disallow: /refreshFacet/
Allow: /en-US/
Allow: /a/b/
"""
    assert parse_sites_from_robots(text) == ["External_Career_Site", "Tableau", "Slack"]
    assert parse_sites_from_robots("") == []
    assert parse_sites_from_robots("User-agent: *\nDisallow: /x/\n") == []
