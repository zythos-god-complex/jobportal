import csv
from pathlib import Path

import pytest

from jobportal.pipeline.locations import REMOTE_LABEL, judge_location

FX = Path(__file__).parent.parent / "fixtures" / "filters" / "locations.csv"


def status(locs, countries=(), workplace=None):
    return judge_location(list(locs), list(countries), workplace).status


def test_real_locations_match_labels():
    rows = list(csv.DictReader(FX.open()))
    assert len(rows) >= 200
    wrong = [(r["location"], r["expected_status"]) for r in rows if status([r["location"]]) != r["expected_status"]]
    assert not wrong


@pytest.mark.parametrize("loc,expected", [
    ("Remote - US", "us"), ("United States (Remote)", "us"), ("Anywhere in the US", "us"),
    ("Remote, Canada", "non_us"), ("Remote - EMEA", "non_us"), ("US or Canada", "us"), ("Canada; United States", "us"),
    ("Atlanta, Georgia", "us"), ("Tbilisi, Georgia", "non_us"), ("Georgia", "unclear"),
    ("Georgia, United States", "us"), ("Georgia, GA", "us"),
    ("London, ON", "non_us"), ("London, UK", "non_us"), ("London", "non_us"), ("London, KY", "us"),
    ("Paris, TX", "us"), ("Paris", "non_us"), ("Toronto", "non_us"), ("Toronto, ON, CA", "non_us"),
    ("Portland, OR", "us"), ("Portland, ME", "us"), ("Portland OR", "us"),
    ("Birmingham, AL", "us"), ("Birmingham, UK", "non_us"), ("Birmingham", "unclear"),
    ("Cambridge, MA", "us"), ("Cambridge, UK", "non_us"), ("Cambridge", "unclear"),
    ("Dublin, CA", "us"), ("Dublin, Ireland", "non_us"), ("Dublin", "non_us"),
    ("Perth, WA", "non_us"), ("Seattle, WA", "us"), ("Bengaluru, IN", "non_us"), ("Indianapolis, IN", "us"),
    ("Berlin, DE", "non_us"), ("Wilmington, DE", "us"), ("Laurel, MD", "us"),
    ("Mexico City", "non_us"), ("Mexico", "non_us"), ("Albuquerque, New Mexico", "us"), ("New Mexico", "us"),
    ("Panama City, FL", "us"), ("Panama City, Panama", "non_us"), ("Manchester, NH", "us"), ("Manchester, UK", "non_us"),
    ("Victoria, BC", "non_us"), ("Victoria, Australia", "non_us"), ("San Juan, Puerto Rico", "us"),
    ("Washington, D.C.", "us"), ("Washington DC metro area", "us"), ("Washington", "us"), ("St. Louis, MO", "us"),
    ("Winston-Salem, NC", "us"), ("Honolulu, HI", "us"), ("Jersey City, NJ", "us"),
    ("Worldwide", "unclear"), ("Anywhere", "unclear"), ("Hybrid", "unclear"), ("N/A", "unclear"), ("", "unclear"),
    ("Remote - Americas", "unclear"), ("North America", "unclear"),
    ("London; Berlin", "non_us"), ("London; Remote", "unclear"), ("New York, NY; London, UK", "us"),
    ("Remote - US; Remote - UK", "us"), ("Sweden (Remote)", "non_us"), ("SAN FRANCISCO, CA", "us"),
    ("new york", "us"), ("Zürich, Switzerland", "non_us"), ("São Paulo", "non_us"), ("Bogotá, Colombia.", "non_us"),
    ("Seattle, New York, Toronto", "us"), ("Toronto, Seattle", "us"), ("Chicago, IL, Toronto, Canada", "us"),
    ("Ho Chi Minh City, Vietnam", "non_us"), ("Bosnia and Herzegovina", "non_us"),
])
def test_synthetic_locations(loc, expected):
    assert status([loc]) == expected


def test_bare_remote_is_unclear_with_label():
    j = judge_location(["Remote"], [], None)
    assert (j.status, j.label, j.us_locations) == ("unclear", REMOTE_LABEL, [])
    assert judge_location([], [], "remote").label == REMOTE_LABEL
    assert judge_location(["Hybrid"], [], "hybrid").label is None
    assert judge_location(["Remote, US"], [], "remote").label is None


def test_multi_location_keep_rule():
    assert status(["London, UK", "Paris, France"]) == "non_us"
    assert status(["London, UK", "Remote"]) == "unclear"
    assert status(["London, UK", "Austin, TX"]) == "us"
    assert status([]) == "unclear"


def test_us_locations_are_returned_for_display():
    j = judge_location(["London, UK", "Austin, TX", "New York, NY"], [], None)
    assert j.us_locations == ["Austin, TX", "New York, NY"]
    j = judge_location(["Mountain View, California; Toronto, Canada; San Francisco, California"], [], None)
    assert j.us_locations == ["Mountain View, California", "San Francisco, California"]


def test_structured_country_codes_win():
    assert status(["Remote"], ["US"]) == "us"
    assert status(["Remote"], ["CA"]) == "non_us"
    assert status(["London", "Paris"], ["GB", "FR"]) == "non_us"
    assert status(["Austin", "Dublin"], ["US", "IE"]) == "us"
    assert status(["Austin", "Dublin"], ["", "IE"]) == "us"      # no code for the first one: parse the text
    assert status(["Remote"], ["", ""][:1]) == "unclear"          # empty code: parse the text
    assert status(["Remote"], ["DE", "FR"]) == "non_us"           # codes that do not line up with the locations
    assert status(["Remote", "Springfield"], ["DE", "US"]) == "us"
    assert status([], ["DE"]) == "non_us"
    assert status([], ["US"]) == "us"
