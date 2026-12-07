import pytest

from jobportal.fetch.robots import parse_robots, product_token

UA = "JobPortalLocal/1.0 (personal)"


def allowed(text: str, path: str) -> bool:
    return parse_robots(text, UA).allowed(path)


def test_product_token():
    assert product_token(UA) == "jobportallocal"
    assert product_token("Foo Bar") == "foo"


def test_empty_allows_all():
    assert allowed("", "/anything")
    assert allowed("User-agent: *\nDisallow:\n", "/x")


def test_disallow_prefix():
    assert not allowed("User-agent: *\nDisallow: /private", "/private/a")
    assert allowed("User-agent: *\nDisallow: /private", "/public")


def test_longest_match_wins():
    txt = "User-agent: *\nDisallow: /a\nAllow: /a/b\n"
    assert allowed(txt, "/a/b/c")
    assert not allowed(txt, "/a/x")
    txt2 = "User-agent: *\nAllow: /a\nDisallow: /a/b\n"
    assert not allowed(txt2, "/a/b/c")
    assert allowed(txt2, "/a/z")


def test_allow_beats_disallow_on_tie():
    assert allowed("User-agent: *\nDisallow: /p\nAllow: /p\n", "/p")
    assert allowed("User-agent: *\nAllow: /p\nDisallow: /p\n", "/p")


def test_wildcards_and_end_anchor():
    txt = "User-agent: *\nDisallow: /*.json$\nDisallow: /tmp*/x\n"
    assert not allowed(txt, "/a/b.json")
    assert allowed(txt, "/a/b.json?x=1")
    assert not allowed(txt, "/tmp123/x")
    assert allowed(txt, "/other")


def test_dollar_only_special_at_end_and_regex_chars_literal():
    assert not allowed("User-agent: *\nDisallow: /a.b", "/a.b")
    assert allowed("User-agent: *\nDisallow: /a.b", "/aXb")


def test_query_is_part_of_match():
    assert not allowed("User-agent: *\nDisallow: /*?secret=", "/p?secret=1")


def test_specific_group_beats_star():
    txt = "User-agent: *\nDisallow: /\n\nUser-agent: JobPortalLocal\nDisallow: /nope\n"
    assert allowed(txt, "/ok")
    assert not allowed(txt, "/nope")


def test_star_fallback_when_no_specific_group():
    txt = "User-agent: otherbot\nDisallow: /\n\nUser-agent: *\nDisallow: /x\n"
    assert allowed(txt, "/ok")
    assert not allowed(txt, "/x")


def test_multiple_agent_lines_share_group_and_same_name_groups_merge():
    txt = "User-agent: a\nUser-agent: jobportallocal\nDisallow: /one\n\nUser-agent: JOBPORTALLOCAL\nDisallow: /two\n"
    assert not allowed(txt, "/one")
    assert not allowed(txt, "/two")


def test_comments_bom_case_and_junk_lines():
    txt = "﻿USER-AGENT: * # everyone\nDISALLOW: /x # no\nnonsense line\n"
    assert not allowed(txt, "/x")


def test_rules_before_any_agent_ignored():
    assert allowed("Disallow: /\nUser-agent: *\nDisallow: /y\n", "/z")


@pytest.mark.parametrize("value,expected", [("1", 1.0), ("2.5", 2.5), ("abc", None)])
def test_crawl_delay(value, expected):
    assert parse_robots(f"User-agent: *\nCrawl-delay: {value}\n", UA).crawl_delay == expected


def test_crawl_delay_from_selected_group_only():
    txt = "User-agent: *\nCrawl-delay: 5\n\nUser-agent: jobportallocal\nCrawl-delay: 2\n"
    assert parse_robots(txt, UA).crawl_delay == 2.0


def test_content_signal():
    txt = "User-agent: *\nContent-Signal: search=yes, ai-train=no, ai-input=no\nAllow: /\n"
    rules = parse_robots(txt, UA)
    assert rules.signals == {"search": True, "ai-train": False, "ai-input": False}
    assert not rules.ai_input_allowed


def test_content_signal_default_allows():
    assert parse_robots("User-agent: *\nContent-Signal: ai-train=no\n", UA).ai_input_allowed
    assert parse_robots("", UA).ai_input_allowed
