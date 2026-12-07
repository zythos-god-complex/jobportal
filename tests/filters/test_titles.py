import csv
from pathlib import Path

import pytest

from jobportal.pipeline.settings_model import FilterSettings
from jobportal.pipeline.titles import match_role, normalise_title

FX = Path(__file__).parent.parent / "fixtures" / "filters" / "titles.csv"
S = FilterSettings()

# (title, expected role or "") written by hand for the tricky patterns in PLAN.md section 10 and 3 row 14
SYNTHETIC = [
    ("Product Manager", "product_manager"),
    ("Product Marketing Manager", ""),
    ("Senior Product Marketing Manager, Growth", ""),
    ("Manager, Product Marketing", ""),
    ("Project Manager", ""),
    ("Technical Program Manager", ""),
    ("Production Manager", ""),
    ("Group Product Manager", "product_manager"),
    ("Technical Product Manager", "product_manager"),
    ("Product Owner", "product_manager"),
    ("Sr. PM, Platform", "product_manager"),
    ("Manager, Product", "product_manager"),
    ("Associate Product Manager (APM)", "product_manager"),
    ("Product Manager - Security", "product_manager"),
    ("Business Analyst II", "business_analyst"),
    ("IT Business Analyst", "business_analyst"),
    ("Senior Business Systems Analyst", "business_analyst"),
    ("Business Intelligence Analyst", ""),
    ("Data Analyst", ""),
    ("Engineer, Software", "software_engineer"),
    ("Engineer II, Backend", "software_engineer"),
    ("Senior Staff Software Engineer, Security", "software_engineer"),
    ("Software Engineer, DevOps", "software_engineer"),
    ("DevOps Engineer", ""),
    ("Site Reliability Engineer", ""),
    ("Platform Engineer", ""),
    ("Data Scientist", ""),
    ("Research Scientist", ""),
    ("Engineering Manager", ""),
    ("Software Engineering Manager", ""),
    ("Manager, Software Engineering", ""),
    ("Engineering Manager, Backend", ""),
    ("Director of Software Engineering", ""),
    ("Director, Backend Engineering", ""),
    ("Sales Engineer", ""),
    ("SWE II", "software_engineer"),
    ("Sr. SWE", "software_engineer"),
    ("SDE II", "software_engineer"),
    ("Software Development Engineer in Test", "software_engineer"),
    ("Member of Technical Staff", "software_engineer"),
    ("iOS Developer", "software_engineer"),
    ("Android Engineer", "software_engineer"),
    ("Full-Stack Developer", "software_engineer"),
    ("Front-End Engineer", "software_engineer"),
    ("Back End Developer", "software_engineer"),
    ("Web Developer", "software_engineer"),
    ("Application Developer", "software_engineer"),
    ("Machine Learning Engineer II", "ai_engineer"),
    ("ML Engineer", "ai_engineer"),
    ("ML Scientist", "ai_engineer"),
    ("Applied Scientist", "ai_engineer"),
    ("Research Engineer, AI", "ai_engineer"),
    ("Research Engineer, Machine Learning", "ai_engineer"),
    ("Research Engineer", ""),
    ("Research Engineer, Robotics", ""),
    ("GenAI Engineer", "ai_engineer"),
    ("Gen AI Engineer", "ai_engineer"),
    ("AI/ML Engineer", "ai_engineer"),
    ("Engineer, Machine Learning", "ai_engineer"),
    ("MLOps Engineer", "ai_engineer"),
    ("LLM Engineer", "ai_engineer"),
    ("ML Engineering Manager", ""),
    ("Machine Learning Engineer Manager", ""),
    ("Director, AI Engineer Platform", ""),
    ("Software Engineer, Machine Learning", "software_engineer"),
    ("Security Engineer", "cybersecurity"),
    ("Security Guard", ""),
    ("Physical Security Officer", ""),
    ("Security Officer", ""),
    ("Chief Information Security Officer", "cybersecurity"),
    ("Cyber Security Analyst", "cybersecurity"),
    ("SOC Analyst", "cybersecurity"),
    ("Loss Prevention Analyst", ""),
    ("Application Security Engineer", "cybersecurity"),
    ("Penetration Tester", "cybersecurity"),
    ("Red Team Operator", "cybersecurity"),
    ("Threat Intelligence Analyst", "cybersecurity"),
    ("DevSecOps Engineer", "cybersecurity"),
    ("Security Operations Center Analyst", "cybersecurity"),
    ("Security Software Engineer", "software_engineer"),
    ("Security Engineering Manager", ""),
    ("Aircraft Maintenance Engineer", ""),
]


def test_real_titles_match_labels():
    rows = list(csv.DictReader(FX.open()))
    assert len(rows) >= 200
    wrong = []
    for r in rows:
        m = match_role(r["title"], S)
        if (m.role if m else "") != r["expected_role"]:
            wrong.append((r["title"], r["expected_role"], m))
    assert not wrong


@pytest.mark.parametrize("title,expected", SYNTHETIC)
def test_synthetic_titles(title, expected):
    m = match_role(title, S)
    assert (m.role if m else "") == expected


def test_matched_keyword_is_visible():
    m = match_role("Senior Staff Software Engineer, Security", S)
    assert (m.role, m.keyword) == ("software_engineer", "software engineer")
    assert match_role("Staff Security Engineer", S).keyword == "security engineer"
    assert match_role("AI/ML Engineer", S).keyword == "machine learning engineer"


def test_priority_order_first_role_wins():
    # matches product manager and software engineer
    assert match_role("Product Manager, Software Engineer", S).role == "product_manager"
    # exclude on a higher role falls through to the next
    assert match_role("Product Marketing Manager, Software Engineer", S).role == "software_engineer"


@pytest.mark.parametrize("raw,norm", [
    ("Sr. SWE, Backend", "senior software engineer backend"),
    ("Engineer, Software", "software engineer"),
    ("Senior Engineer II, Machine Learning", "senior machine learning engineer ii"),
    ("Manager, Product", "product manager"),
    ("Software Engineer, Security", "software engineer security"),
    ("Full-Stack Developer (Remote)", "full stack developer remote"),
    ("Ingénieur Développeur", "ingenieur developpeur"),
    ("C++ Engineer & Tools", "c engineer and tools"),
])
def test_normalise_title(raw, norm):
    assert normalise_title(raw) == norm


def test_whole_word_only():
    assert match_role("Backendless Maintainer", S) is None
    assert match_role("Chair Engineer", S) is None  # "ai" inside "chair" is not the word AI


def test_custom_settings_add_keyword():
    s = FilterSettings()
    s.roles["software_engineer"].include.append("data scientist")
    assert match_role("Senior Data Scientist", s).role == "software_engineer"
    assert match_role("Senior Data Scientist", S) is None


def test_known_limitation_soc_2_compliance_matches_soc():
    # The plan lists the bare word "SOC" as a cybersecurity include; "SOC 2" (an audit standard) is a false positive.
    assert match_role("SOC 2 Compliance Analyst", S).role == "cybersecurity"
