import pytest

from jobportal.adapters._common import (
    clean_text,
    country_from_location,
    country_to_iso2,
    html_to_text,
    normalise_employment,
    normalise_workplace,
    parse_ats_id,
    parse_epoch_ms,
    parse_iso,
    split_locations,
)
from jobportal.errors import ParseError
from jobportal.models import EMPLOYMENT_TYPES, WORKPLACES


def test_html_to_text_blocks_and_lists():
    out = html_to_text("<h2>Role</h2><p>Do <b>things</b>&nbsp;well.</p><ul><li>Python</li><li>SQL</li></ul>a<br>b")
    assert out == "Role\nDo things well.\n- Python\n- SQL\na\nb"


def test_html_to_text_unescapes_escaped_markup():
    assert html_to_text("&lt;p&gt;Hello &amp;amp; bye&lt;/p&gt;&lt;p&gt;Next&lt;/p&gt;") == "Hello & bye\nNext"


def test_html_to_text_drops_tags_but_keeps_real_less_than():
    assert html_to_text("<p>x &lt; y</p>") == "x < y"


def test_clean_text_collapses_whitespace():
    assert clean_text("a   b\r\n\n\n\n c  ") == "a b\n\nc"


@pytest.mark.parametrize("name,iso", [
    ("United States", "US"), ("USA", "US"), ("usa", "US"), ("United Kingdom", "GB"), ("UK", "GB"), ("Canada", "CA"),
    ("Germany", "DE"), ("Korea, Republic of", "KR"), ("Czechia", "CZ"), ("de", "DE"), ("Singapore", "SG"),
])
def test_country_to_iso2(name, iso):
    assert country_to_iso2(name) == iso


@pytest.mark.parametrize("name", [None, "", "Atlantis", "zz", "Georgia"])
def test_country_to_iso2_unknown(name):
    assert country_to_iso2(name) is None


@pytest.mark.parametrize("loc,iso", [
    ("London, United Kingdom", "GB"), ("Singapore", "SG"), ("Paris, France", "FR"),
    ("San Francisco, CA", None), ("Atlanta, Georgia", None), ("Remote", None), ("", None),
])
def test_country_from_location(loc, iso):
    assert country_from_location(loc) == iso


def test_split_locations():
    assert split_locations("Austin, TX; Remote | Dublin or Berlin") == ["Austin, TX", "Remote", "Dublin or Berlin"]
    assert split_locations(None) == []


@pytest.mark.parametrize("raw,expected", [
    ("Full-time", "full_time"), ("FullTime", "full_time"), ("Part-time", "part_time"), ("PartTime", "part_time"),
    ("Contract", "contract"), ("Intern", "internship"), ("Internship", "internship"), ("Temporary", "temporary"),
    ("Fixed-Term", "contract"), ("Scholarship", "other"), ("", None), (None, None),
])
def test_normalise_employment(raw, expected):
    assert normalise_employment(raw) == expected
    assert expected is None or expected in EMPLOYMENT_TYPES


@pytest.mark.parametrize("raw,expected", [
    ("onsite", "onsite"), ("OnSite", "onsite"), ("hybrid", "hybrid"), ("Remote", "remote"), ("unspecified", None), (None, None),
])
def test_normalise_workplace(raw, expected):
    assert normalise_workplace(raw) == expected
    assert expected is None or expected in WORKPLACES


def test_parse_ats_id():
    assert parse_ats_id("eu:acme") == (True, "acme")
    assert parse_ats_id("acme") == (False, "acme")


def test_dates():
    assert parse_iso("2026-11-06T10:32:55-05:00").isoformat() == "2026-11-06T15:32:55+00:00"
    assert parse_iso("2026-04-07T17:12:35.753+00:00").year == 2026
    assert parse_iso("2026-04-07T17:12:35").tzinfo is not None
    assert parse_iso(None) is None
    assert parse_epoch_ms(1793825826330).isoformat() == "2026-11-04T20:57:06.330000+00:00"
    with pytest.raises(ParseError):
        parse_iso("yesterday")
    with pytest.raises(ParseError):
        parse_epoch_ms("soon")


def test_html_source_line_wraps_are_not_paragraph_breaks():
    assert html_to_text("<p>one\ntwo\nthree</p><p>four</p>") == "one two three\nfour"
