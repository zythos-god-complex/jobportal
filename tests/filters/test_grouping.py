from jobportal.models import JobListing
from jobportal.pipeline.grouping import description_fingerprint, group_key

DESC = "Build things.\nLocation: {loc}\nYou will write code.\n{loc}\nWe offer benefits."


def listing(job_id="1", title="Software Engineer", loc="Austin, TX", **kw) -> JobListing:
    return JobListing(job_id=job_id, title=title, url="u", locations=[loc], description=DESC.format(loc=loc), **kw)


def test_ats_group_key_is_used_and_scoped_to_company():
    a = group_key("Acme", listing("1", group_key="G9"))
    assert a == group_key("acme", listing("2", title="Other title", group_key="G9"))
    assert a != group_key("Other Co", listing("1", group_key="G9"))
    assert a != group_key("Acme", listing("1", group_key="G10"))


def test_same_text_different_locations_group_together():
    a = group_key("Acme", listing("1", loc="Austin, TX"))
    assert a == group_key("Acme", listing("2", loc="New York, NY"))


def test_title_or_description_difference_separates():
    base = group_key("Acme", listing("1"))
    assert base != group_key("Acme", listing("2", title="Senior Software Engineer"))
    other = listing("3")
    other.description += " Plus a different team."
    assert base != group_key("Acme", other)


def test_title_is_normalised():
    assert group_key("Acme", listing("1", title="Sr. Software Engineer")) == group_key(
        "Acme", listing("2", title="Senior Software Engineer"))


def test_without_description_posting_stands_alone():
    a = JobListing(job_id="1", title="Software Engineer", url="u")
    b = JobListing(job_id="2", title="Software Engineer", url="u")
    assert group_key("Acme", a) != group_key("Acme", b)
    assert group_key("Acme", a) == group_key("Acme", a)


def test_fingerprint_ignores_location_lines_and_case():
    one = description_fingerprint("Intro\nLocations: A, B\nBody text", [])
    two = description_fingerprint("intro\nWork location - C\nbody   TEXT", [])
    assert one == two
    assert description_fingerprint("Intro\nSan Francisco\nBody", ["San Francisco"]) == description_fingerprint("Intro\nBody", [])
