import json

import pytest

from jobportal.pipeline.settings_model import FilterSettings


def test_defaults_match_plan():
    s = FilterSettings()
    assert (s.experience_min, s.experience_max, s.experience_mode) == (3, 6, "open_ended_show_all")
    assert not s.hide_no_sponsorship and not s.show_us_person_only
    assert "internship" not in s.job_types_shown
    assert {"full_time", "contract", "contract_to_hire", "part_time"} <= set(s.job_types_shown)
    assert "product owner" in s.roles["product_manager"].include
    assert "member of technical staff" in s.roles["software_engineer"].include
    assert "applied scientist" in s.roles["ai_engineer"].include
    assert "machine learning scientist" in s.roles["ai_engineer"].include
    for left_out in ("devops", "sre", "platform engineer", "data scientist", "research scientist"):
        assert not any(left_out in p.lower() for r in s.roles.values() for p in r.include)


def test_json_round_trip():
    s = FilterSettings()
    s.hide_no_sponsorship = True
    s.experience_mode = "min_in_range"
    s.roles["cybersecurity"].include.append("grc analyst")
    assert FilterSettings.from_json(s.to_json()) == s


def test_missing_keys_take_defaults():
    assert FilterSettings.from_json("{}") == FilterSettings()
    s = FilterSettings.from_json({"experience_min": 2, "roles": {"business_analyst": {"include": ["analyst"]}}})
    assert s.experience_min == 2 and s.experience_max == 6
    assert s.roles["business_analyst"].include == ["analyst"]
    assert s.roles["cybersecurity"] == FilterSettings().roles["cybersecurity"]


@pytest.mark.parametrize("bad", [
    {"experience_mode": "everything"},
    {"experience_min": 7, "experience_max": 6},
    {"experience_min": -1},
    {"experience_min": "3"},
    {"experience_min": True},
    {"job_types_shown": ["full_time", "freelance"]},
    {"job_types_shown": "full_time"},
    {"hide_no_sponsorship": "yes"},
    {"roles": {"astronaut": {"include": ["x"]}}},
    {"roles": {"cybersecurity": {"include": [""]}}},
    {"roles": {"cybersecurity": {"include": "soc"}}},
    {"roles": {"cybersecurity": {"include_requires": {"soc": "x"}}}},
    {"roles": []},
])
def test_invalid_values_raise(bad):
    with pytest.raises(ValueError):
        FilterSettings.from_json(json.dumps(bad))


def test_non_object_raises():
    with pytest.raises(ValueError):
        FilterSettings.from_json("[1]")
