import pytest

from jobportal.errors import BlockedError
from jobportal.fetch.fake import FakeFetcher
from jobportal.fetch.types import HttpResponse


async def test_json_dict_route_and_call_log():
    f = FakeFetcher().add("GET", "/jobs", {"a": 1})
    resp = await f.get("https://x.test/jobs?page=1", expect_json=True)
    assert resp.json() == {"a": 1} and resp.status == 200
    assert f.calls[0][0] == "GET" and f.calls[0][2] == {"expect_json": True}


async def test_file_route(tmp_path):
    p = tmp_path / "page.html"
    p.write_text("<p>hi</p>")
    resp = await FakeFetcher([("GET", "page", p)]).get("https://x.test/page")
    assert resp.text == "<p>hi</p>" and resp.headers["content-type"] == "text/html"


async def test_callable_route_and_method_matching():
    f = FakeFetcher().add("POST", "/search", lambda m, u, kw: HttpResponse(200, u, {}, str(kw["json"]).encode()))
    assert (await f.post("https://x.test/search", json={"q": 1})).text == "{'q': 1}"
    with pytest.raises(AssertionError):
        await f.get("https://x.test/search")


async def test_unmatched_raises():
    with pytest.raises(AssertionError):
        await FakeFetcher().get("https://x.test/none")


async def test_first_match_wins_and_wildcard_method():
    f = FakeFetcher([("*", "/a", {"n": 1}), ("GET", "/a", {"n": 2})])
    assert (await f.get("https://x.test/a")).json() == {"n": 1}


async def test_blocking_statuses_and_html_for_json():
    f = FakeFetcher([("GET", "/forbidden", HttpResponse(403, "u")), ("GET", "/html", HttpResponse(200, "u", {}, b"<html>"))])
    with pytest.raises(BlockedError):
        await f.get("https://x.test/forbidden")
    with pytest.raises(BlockedError):
        await f.get("https://x.test/html", expect_json=True)
    assert (await f.get("https://x.test/html")).status == 200


async def test_404_passthrough():
    f = FakeFetcher([("GET", "/gone", HttpResponse(404, "u"))])
    assert (await f.get("https://x.test/gone")).status == 404
