from datetime import UTC, datetime, timedelta

import pytest

from jobportal.classify.facts import Facts
from jobportal.models import JobListing
from jobportal.pipeline.decision import decide
from jobportal.pipeline.settings_model import FilterSettings

S = FilterSettings()
NOW = datetime(2026, 12, 1, tzinfo=UTC)


def job(title="Senior Software Engineer", locations=("New York, NY",), **kw) -> JobListing:
    return JobListing(job_id="1", title=title, url="https://x", locations=list(locations), **kw)


def test_title_miss_hides_without_looking_further():
    d = decide(job("Account Executive", locations=("London, UK",)), None, S)
    assert (d.show, d.stage, d.role, d.location, d.details_needed) == (False, "title", None, None, False)
    assert d.hidden_reasons


def test_non_us_hides_at_location_stage():
    d = decide(job(locations=("London, UK", "Paris, France")), Facts(), S)
    assert (d.show, d.stage, d.details_needed) == (False, "location", False)
    assert d.role == "software_engineer" and d.role_keyword == "software engineer"


def test_without_facts_is_provisional():
    d = decide(job(), None, S)
    assert (d.show, d.stage, d.details_needed) == (True, "location", True)
    assert d.location.status == "us"


def test_remote_without_country_is_labelled():
    d = decide(job(locations=("Remote",)), None, S)
    assert d.show and "remote, country not stated" in d.labels


def test_posted_before_baseline_is_old():
    base = NOW
    assert not decide(job(posted_at=base - timedelta(days=3)), None, S, baseline_at=base).show
    assert decide(job(posted_at=base + timedelta(days=1)), None, S, baseline_at=base).show
    assert decide(job(posted_at=base - timedelta(days=3)), None, S).show          # no baseline yet
    assert decide(job(), None, S, baseline_at=base).show                          # no posting date


@pytest.mark.parametrize("jt,show,label", [
    ("full_time", True, None), ("part_time", True, "part-time"), ("contract", True, "contract"),
    ("contract_to_hire", True, "contract-to-hire"), ("internship", False, None), (None, True, "type not stated"),
])
def test_job_type(jt, show, label):
    d = decide(job(), Facts(job_type=jt), S)
    assert d.show is show
    assert (label in d.labels) if label else not any("type" in x or x in ("part-time", "contract") for x in d.labels)


def test_job_type_falls_back_to_ats_value_and_hides_early():
    d = decide(job(employment_type="internship"), None, S)
    assert (d.show, d.details_needed) == (False, False)
    assert "type not stated" not in decide(job(employment_type="full_time"), Facts(), S).labels


@pytest.mark.parametrize("facts,show", [
    (Facts(clearance="required"), False),
    (Facts(clearance="preferred"), True),
    (Facts(citizen_only=True), False),
    (Facts(us_person_only=True), False),
])
def test_always_hide_rules_and_us_person_toggle(facts, show):
    assert decide(job(), facts, S).show is show


def test_clearance_preferred_label_and_us_person_toggle():
    assert "clearance preferred" in decide(job(), Facts(clearance="preferred"), S).labels
    on = FilterSettings(show_us_person_only=True)
    assert decide(job(), Facts(us_person_only=True), on).show
    assert not decide(job(), Facts(citizen_only=True), on).show           # never toggleable
    assert not decide(job(), Facts(clearance="required"), on).show


@pytest.mark.parametrize("mn,mx,show", [
    (2, None, True), (7, None, True), (10, None, True), (5, None, True), (4, None, True),   # open ended: any minimum
    (2, 4, True), (5, 8, True), (3, 6, True), (6, 9, True), (1, 3, True),                   # overlaps 3..6
    (0, 2, False), (8, 10, False), (7, 9, False), (None, 2, False), (None, 4, True),        # misses 3..6
])
def test_experience_default_mode(mn, mx, show):
    assert decide(job(), Facts(min_years=mn, max_years=mx), S).show is show


def test_experience_not_stated_is_labelled():
    d = decide(job(), Facts(), S)
    assert d.show and "experience not stated" in d.labels


@pytest.mark.parametrize("mode,mn,show", [
    ("open_ended_2_to_6", 2, True), ("open_ended_2_to_6", 6, True), ("open_ended_2_to_6", 1, False),
    ("open_ended_2_to_6", 7, False), ("min_in_range", 3, True), ("min_in_range", 6, True),
    ("min_in_range", 2, False), ("min_in_range", 7, False),
])
def test_stricter_experience_modes(mode, mn, show):
    s = FilterSettings(experience_mode=mode)
    assert decide(job(), Facts(min_years=mn), s).show is show


def test_strict_modes_do_not_touch_bounded_ranges():
    s = FilterSettings(experience_mode="min_in_range")
    assert decide(job(), Facts(min_years=1, max_years=4), s).show


def test_custom_experience_range():
    s = FilterSettings(experience_min=5, experience_max=8)
    assert decide(job(), Facts(min_years=1, max_years=4), s).hidden_reasons
    assert decide(job(), Facts(min_years=7, max_years=10), s).show


def test_sponsorship_labels_and_toggle():
    assert "visa sponsorship offered" in decide(job(), Facts(sponsorship="offered"), S).labels
    d = decide(job(), Facts(sponsorship="not_offered"), S)
    assert d.show and "visa sponsorship not offered" in d.labels
    hide = FilterSettings(hide_no_sponsorship=True)
    assert not decide(job(), Facts(sponsorship="not_offered"), hide).show
    assert decide(job(), Facts(sponsorship="offered"), hide).show
    assert not any("sponsorship" in x for x in decide(job(), Facts(), S).labels)


def test_all_hidden_reasons_are_collected_at_details_stage():
    d = decide(job(), Facts(clearance="required", citizen_only=True, min_years=0, max_years=1), S)
    assert d.stage == "details" and not d.show and len(d.hidden_reasons) == 3


def test_facts_workplace_feeds_remote_label():
    d = decide(job(locations=()), Facts(workplace="remote"), S)
    assert "remote, country not stated" in d.labels


def test_countries_field_is_used():
    d = decide(job(locations=("Remote",), countries=["DE"]), Facts(), S)
    assert not d.show and d.stage == "location"
