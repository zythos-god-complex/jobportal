from pathlib import Path

import pytest

from jobportal.fetch.challenge import detect_block, find_challenge_marker

FIXTURE = Path(__file__).parent / "fixtures" / "fetch" / "workday_challenge_429.html"


def test_workday_fixture_is_a_block():
    headers = {"content-type": "text/html", "cf-mitigated": "challenge"}
    assert "challenge" in detect_block(429, headers, FIXTURE.read_bytes())


def test_workday_body_alone_is_a_block_on_429():
    reason = detect_block(429, {"content-type": "text/html"}, FIXTURE.read_bytes())
    assert reason and "security check" in reason


@pytest.mark.parametrize("status", [401, 403])
def test_auth_statuses_block(status):
    assert detect_block(status, {}, b"{}") is not None


def test_cf_mitigated_header_blocks_any_status():
    assert detect_block(200, {"cf-mitigated": "challenge"}, b"{}") is not None


@pytest.mark.parametrize(
    "body",
    [b"Just a moment...", b"Please Enable JavaScript and cookies", b"<div class='h-captcha'>hcaptcha</div>",
     b"reCAPTCHA", b"_px-captcha", b"Access Denied", b"Attention Required! | Cloudflare"],
)
@pytest.mark.parametrize("status", [403, 429, 503])
def test_markers_on_challenge_statuses(body, status):
    assert detect_block(status, {}, body) is not None


def test_markers_ignored_on_success_status():
    assert detect_block(200, {}, b'{"title": "Captcha engineer"}') is None


def test_plain_429_and_5xx_are_not_blocks():
    assert detect_block(429, {}, b'{"error": "slow down"}') is None
    assert detect_block(500, {}, b"oops") is None
    assert detect_block(404, {}, b"<html>not found</html>", expect_json=True) is None


def test_expect_json_html_body():
    assert detect_block(200, {"content-type": "text/html; charset=utf-8"}, b"{}", expect_json=True)
    assert detect_block(200, {}, b"  <html>", expect_json=True)
    assert detect_block(200, {}, b"\xef\xbb\xbf<html>", expect_json=True)


def test_expect_json_false_allows_html():
    assert detect_block(200, {"content-type": "text/html"}, b"<html>", expect_json=False) is None


def test_json_passes_with_expect_json():
    assert detect_block(200, {"content-type": "application/json"}, b'{"a": 1}', expect_json=True) is None
    assert detect_block(304, {}, b"", expect_json=True) is None


def test_marker_lookup():
    assert find_challenge_marker(b"all good") is None
