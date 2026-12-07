from datetime import UTC, datetime
from pathlib import Path

import pytest

from jobportal.adapters import detect_family, get_adapter
from jobportal.adapters.oracle import PAGE_SIZE, OracleAdapter, parse_ats_id
from jobportal.errors import BlockedError, FetchError, ParseError
from jobportal.fetch.fake import FakeFetcher
from jobportal.fetch.types import HttpResponse
from jobportal.models import JobListing, Source

FX = Path(__file__).parent.parent / "fixtures" / "oracle"
LIST = "jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
DETAIL = "jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
SRC = Source(company="JPMorgan Chase", ats_id="jpmc.fa.oraclecloud.com|CX_1001")
ad = OracleAdapter()


def req(i: int, date: str = "2026-12-07") -> dict:
    return {"Id": str(i), "Title": f"Job {i}", "PostedDate": date, "PrimaryLocation": "Paris, France", "PrimaryLocationCountry": "FR",
            "WorkplaceTypeCode": None, "JobType": None, "JobFamily": "Ops", "secondaryLocations": []}


def row(reqs: list, total: int) -> dict:
    return {"items": [{"TotalJobsCount": total, "requisitionList": reqs}], "count": 1, "hasMore": False, "limit": 200, "offset": 0}


def paged(total: int):
    def respond(method, url, kw):
        finder = kw["params"]["finder"]
        off = int(finder.split("offset=")[1].split(",")[0])
        lim = int(finder.split("limit=")[1].split(",")[0])
        return row([req(i) for i in range(off, min(off + lim, total))], total)
    return respond


def fake(responder) -> FakeFetcher:
    return FakeFetcher([("GET", LIST, responder)])


def offsets(f: FakeFetcher) -> list[int]:
    return [int(kw["params"]["finder"].split("offset=")[1].split(",")[0]) for _, _, kw in f.calls]


async def test_real_fixture_listing():
    f = fake(FX / "jpmc_list_page0.json")
    res = await ad.list_jobs(f, SRC)
    assert len(res.jobs) == 5 and res.total_reported == 6445 and res.requests_made == 1
    first = res.jobs[0]
    assert first.job_id == "210664604" and first.title.startswith("J.P. Morgan Wealth Management")
    assert first.url == "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210664604"
    assert first.locations == ["Silverthorne, CO, United States"] and first.countries == ["US"]
    assert first.posted_at == datetime(2026, 12, 7, tzinfo=UTC) and first.extra["posted_precision"] == "day"
    assert first.department == "Advisors" and first.workplace is None and first.employment_type is None
    multi = next(j for j in res.jobs if len(j.locations) > 1)
    assert len(multi.locations) == 2 and multi.locations[0].endswith("United States")
    assert multi.countries == ["US"]


async def test_request_shape():
    f = fake(FX / "jpmc_list_page0.json")
    await ad.list_jobs(f, SRC)
    method, url, kw = f.calls[0]
    assert method == "GET" and url == "https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions"
    assert kw["params"] == {"onlyData": "true", "expand": "requisitionList.secondaryLocations",
                            "finder": f"findReqs;siteNumber=CX_1001,limit={PAGE_SIZE},offset=0,sortBy=POSTING_DATES_DESC"}
    assert kw["expect_json"] is True


async def test_full_read_complete():
    f = fake(paged(60))
    res = await ad.list_jobs(f, SRC)
    assert offsets(f) == [0, 25, 50] and len(res.jobs) == 60 and res.complete is True


async def test_exact_page_multiple_no_extra_request():
    f = fake(paged(50))
    res = await ad.list_jobs(f, SRC)
    assert offsets(f) == [0, 25] and res.complete is True and len(res.jobs) == 50


async def test_stop_at_seen_after_fully_seen_page():
    f = fake(paged(100))
    res = await ad.list_jobs(f, SRC, is_seen={str(i) for i in range(25)}.__contains__)
    assert offsets(f) == [0] and res.complete is False and len(res.jobs) == 25


async def test_partially_seen_first_page_continues_then_stops():
    f = fake(paged(100))
    seen = {str(i) for i in range(24)} | {str(i) for i in range(25, 50)}
    res = await ad.list_jobs(f, SRC, is_seen=seen.__contains__)
    assert offsets(f) == [0, 25] and res.complete is False and len(res.jobs) == 50


async def test_fully_seen_last_page_is_complete():
    f = fake(paged(30))
    res = await ad.list_jobs(f, SRC, is_seen=lambda _id: int(_id) >= 25)
    assert offsets(f) == [0, 25] and res.complete is True


async def test_empty_site():
    res = await ad.list_jobs(fake(row([], 0)), SRC)
    assert res.jobs == [] and res.complete is True and res.total_reported == 0


async def test_workplace_and_job_type_mapping():
    r = {**req(1), "WorkplaceTypeCode": "ORA_REMOTE", "JobType": "Full time"}
    r2 = {**req(2), "WorkplaceTypeCode": "ORA_HYBRID"}
    r3 = {**req(3), "WorkplaceTypeCode": "ORA_ON_SITE", "PostedDate": None}
    res = await ad.list_jobs(fake(row([r, r2, r3], 3)), SRC)
    assert [j.workplace for j in res.jobs] == ["remote", "hybrid", "onsite"]
    assert res.jobs[0].employment_type == "full_time"
    assert res.jobs[2].posted_at is None and "posted_precision" not in res.jobs[2].extra


async def test_secondary_locations_and_countries():
    r = {**req(1), "secondaryLocations": [{"Name": "Berlin, Germany", "CountryCode": "DE"}, {"Name": "Paris, France", "CountryCode": "FR"}]}
    res = await ad.list_jobs(fake(row([r], 1)), SRC)
    assert res.jobs[0].locations == ["Paris, France", "Berlin, Germany"] and res.jobs[0].countries == ["FR", "DE"]


# --- details -----------------------------------------------------------------------------------------------------

async def test_details_from_real_fixture():
    f = FakeFetcher([("GET", DETAIL, FX / "jpmc_detail.json")])
    listing = JobListing("210697767", "T", "u")
    d = await ad.get_details(f, SRC, listing)
    _, url, kw = f.calls[0]
    assert kw["params"] == {"expand": "all", "onlyData": "true", "finder": 'ById;Id="210697767",siteNumber=CX_1001'}
    assert kw["expect_json"] is True
    assert d.posted_at == datetime(2026, 12, 7, 17, 28, 25, tzinfo=UTC)
    assert d.locations == ["Pinellas Park, FL, United States", "Saint Petersburg, FL, United States"] and d.countries == ["US"]
    assert d.employment_type == "full_time"
    assert "Home Lending Advisor" in d.description and "<" not in d.description and "&nbsp;" not in d.description


async def test_details_missing_requisition_is_fetch_error_404():
    f = FakeFetcher([("GET", DETAIL, {"items": [], "count": 0})])
    with pytest.raises(FetchError) as e:
        await ad.get_details(f, SRC, JobListing("1", "T", "u"))
    assert e.value.status == 404


@pytest.mark.parametrize("payload", [{"items": [{"Id": "1", "ExternalDescriptionStr": ""}]}, {"nothing": 1}, {"items": "x"}])
async def test_details_shape_change_is_parse_error(payload):
    f = FakeFetcher([("GET", DETAIL, payload)])
    with pytest.raises(ParseError):
        await ad.get_details(f, SRC, JobListing("1", "T", "u"))


async def test_details_join_description_sections():
    item = {"ExternalDescriptionStr": "<p>About</p>", "ExternalResponsibilitiesStr": "<ul><li>Do</li></ul>", "ExternalQualificationsStr": None,
            "PrimaryLocation": "Paris, France", "PrimaryLocationCountry": "FR", "secondaryLocations": []}
    d = await ad.get_details(FakeFetcher([("GET", DETAIL, {"items": [item]})]), SRC, JobListing("1", "T", "u"))
    assert d.description == "About\n\n- Do"


# --- blocks and shape changes ------------------------------------------------------------------------------------

async def test_html_instead_of_json_is_blocked():
    f = fake(HttpResponse(200, "u", {"content-type": "text/html"}, b"<html><title>Access Denied</title></html>"))
    with pytest.raises(BlockedError):
        await ad.list_jobs(f, SRC)


async def test_blocked_propagates_from_probe_too():
    f = fake(HttpResponse(403, "u", {}, b"no"))
    with pytest.raises(BlockedError):
        await ad.probe(f, SRC)
    with pytest.raises(BlockedError):
        await ad.list_jobs(f, SRC)


@pytest.mark.parametrize("payload", [
    [],
    {"items": []},
    {"nothing": 1},
    {"items": [{"requisitionList": []}]},                      # no TotalJobsCount
    {"items": [{"TotalJobsCount": 3}]},                        # no requisitionList
    {"items": [{"TotalJobsCount": 1, "requisitionList": [{"Title": "x"}]}]},   # no Id
    {"items": [{"TotalJobsCount": 1, "requisitionList": [{"Id": "1"}]}]},      # no Title
    {"items": [{"TotalJobsCount": 1, "requisitionList": ["x"]}]},
])
async def test_shape_change_is_parse_error(payload):
    with pytest.raises(ParseError):
        await ad.list_jobs(fake(payload), SRC)


async def test_invalid_json_and_http_error():
    with pytest.raises(ParseError):
        await ad.list_jobs(fake(HttpResponse(200, "u", {}, b"{nope")), SRC)
    with pytest.raises(FetchError):
        await ad.list_jobs(fake(HttpResponse(400, "u", {}, b"{}")), SRC)


async def test_later_page_failure_propagates():
    def respond(method, url, kw):
        if "offset=0" in kw["params"]["finder"]:
            return row([req(i) for i in range(25)], 80)
        return HttpResponse(500, url, {}, b"{}")
    with pytest.raises(FetchError):
        await ad.list_jobs(fake(respond), SRC)


# --- probe -------------------------------------------------------------------------------------------------------

async def test_probe_ok():
    f = fake(FX / "jpmc_list_page0.json")
    r = await ad.probe(f, SRC)
    assert r.ok and r.job_count == 6445 and len(r.sample_titles) == 5
    assert "limit=5," in f.calls[0][2]["params"]["finder"]


async def test_probe_failures():
    assert not (await ad.probe(fake(row([], 0)), SRC)).ok
    assert (await ad.probe(fake(row([], 0)), SRC)).job_count == 0
    assert not (await ad.probe(fake({"items": []}), SRC)).ok
    assert not (await ad.probe(fake(HttpResponse(404, "u", {}, b"{}")), SRC)).ok


# --- detect / registry -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("url,expected", [
    ("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001", "jpmc.fa.oraclecloud.com|CX_1001"),
    ("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/", "jpmc.fa.oraclecloud.com|CX_1001"),
    ("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/210664604", "jpmc.fa.oraclecloud.com|CX_1001"),
    ("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/fr/sites/CX_1001/requisitions?keyword=a", "jpmc.fa.oraclecloud.com|CX_1001"),
    ("https://eeho.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX/jobs", "eeho.fa.us2.oraclecloud.com|CX"),
    ("https://EEHO.fa.us2.oraclecloud.com/hcmUI/candidateexperience/en/sites/CX_2", "eeho.fa.us2.oraclecloud.com|CX_2"),
    ("jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001", "jpmc.fa.oraclecloud.com|CX_1001"),
    ("https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions?onlyData=true&finder=findReqs;siteNumber=CX_1001,limit=25,offset=0",
     "jpmc.fa.oraclecloud.com|CX_1001"),
    ("https://x.fa.em2.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?finder=ById;Id=%221%22,siteNumber=CX_5", "x.fa.em2.oraclecloud.com|CX_5"),
])
def test_detect_positive(url, expected):
    assert OracleAdapter.detect(url) == expected


@pytest.mark.parametrize("url", [
    "https://jpmc.fa.oraclecloud.com/",
    "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites",
    "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/",
    "https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions",
    "https://jpmc.fa.oraclecloud.com/other/sites/CX_1001",
    "https://example.com/hcmUI/CandidateExperience/en/sites/CX_1001",
    "https://oraclecloud.com.evil.com/hcmUI/CandidateExperience/en/sites/CX_1001",
    "https://salesforce.wd12.myworkdayjobs.com/External_Career_Site",
    "",
])
def test_detect_negative(url):
    assert OracleAdapter.detect(url) is None


def test_registered_and_flags():
    a = get_adapter("oracle")
    assert isinstance(a, OracleAdapter) and a.newest_first and not a.whole_list and a.has_posted_date
    assert detect_family("https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001") == ("oracle", "jpmc.fa.oraclecloud.com|CX_1001")


def test_bad_ats_id():
    for bad in ("jpmc.fa.oraclecloud.com", "|CX", "host|"):
        with pytest.raises(ValueError):
            parse_ats_id(bad)
