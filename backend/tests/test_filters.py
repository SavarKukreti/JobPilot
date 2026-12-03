from datetime import datetime, timedelta, timezone

import pytest

from jobpilot.pipeline.filters import (
    age_check,
    dedupe_key,
    excluded,
    fresher_check,
    is_remote,
    match_city,
    min_years_required,
)
from jobpilot.settings_schema import AppSettings
from jobpilot.sources.base import RawJob, parse_iso
from jobpilot.sources.jooble import parse_salary

NOW = datetime(2026, 12, 3, 2, 30, tzinfo=timezone.utc)  # 08:00 IST


def job(title="Python Developer", desc="", location="Mumbai, Maharashtra", company="Acme", **kw) -> RawJob:
    return RawJob(source="adzuna", source_id="1", title=title, company=company, location=location,
                  salary_min=kw.get("salary_min"), salary_max=kw.get("salary_max"), posted_at=NOW,
                  description=desc, url="https://x/1", salary_predicted=kw.get("predicted", False),
                  contract_time=kw.get("contract_time"))


# ---- 24-hour check -------------------------------------------------------------------------

@pytest.mark.parametrize("delta, expected", [
    (timedelta(hours=-1), None),
    (timedelta(hours=-23, minutes=-59), None),
    (timedelta(hours=-24, minutes=-1), "older_than_24h"),
    (timedelta(days=-3), "older_than_24h"),
    (timedelta(hours=1), None),                       # small skew tolerated
    (timedelta(hours=3), "posted_date_in_future"),
])
def test_age_check(delta, expected):
    assert age_check(NOW + delta, NOW) == expected


def test_age_check_missing_date():
    assert age_check(None, NOW) == "no_posted_date"


def test_parse_iso_handles_zones_and_7_digit_fractions():
    assert parse_iso("2026-12-03T01:00:00Z") == datetime(2026, 12, 3, 1, tzinfo=timezone.utc)
    assert parse_iso("2026-12-03T06:30:00+05:30") == datetime(2026, 12, 3, 1, tzinfo=timezone.utc)
    assert parse_iso("2026-12-02T12:55:35.3870000") == datetime(2026, 12, 2, 12, 55, 35, 387000, tzinfo=timezone.utc)
    assert parse_iso("yesterday") is None and parse_iso(None) is None


# ---- fresher filter ----------------------------------------------------------------------------

@pytest.mark.parametrize("title, desc, keep, reason", [
    ("Python Developer", "Freshers welcome to apply", True, "says 'freshers'"),
    ("Junior Data Analyst", "Experience: 0-2 years. SQL, Excel", True, "range starts at 0 years"),
    ("Data Analyst", "0 to 1 yrs experience", True, "range starts at 0 years"),
    ("Graduate Engineer Trainee", "", True, "says 'trainee'"),
    ("Senior Python Developer", "freshers can apply", False, "senior_title"),
    ("Team Lead - BI", "", False, "senior_title"),
    ("Engineering Manager", "", False, "senior_title"),
    ("Data Analyst", "Minimum 2 years of experience in SQL", False, "needs_experience"),
    ("Data Analyst", "3+ yrs exp in Power BI", False, "needs_experience"),
    ("Python Developer", "1-3 years of experience with Django", False, "needs_experience"),
    ("ML Engineer", "2 years of relevant experience", False, "needs_experience"),
    ("Data Analyst", "Strong SQL and Excel skills", True, "experience not stated"),
    ("ML Engineer", "Our company has 25 years of experience in AI", True, "experience not stated"),
    ("Data Analyst Intern", "", False, "internship"),
    ("Python Developer", "", False, "internship"),  # contract_time below marks it
])
def test_fresher_filter(title, desc, keep, reason):
    contract = "internship" if title == "Python Developer" and not desc else None
    v = fresher_check(job(title, desc, contract_time=contract), AppSettings())
    assert (v.keep, v.reason) == (keep, reason)


def test_internships_kept_when_toggle_on():
    s = AppSettings()
    s.search.include_internships = True
    assert fresher_check(job("Data Analyst Intern", "fresher"), s).keep


def test_unstated_dropped_when_setting_off():
    s = AppSettings()
    s.fresher.keep_when_unstated = False
    assert fresher_check(job("Data Analyst", "SQL"), s).reason == "experience_not_stated"


def test_min_years_takes_smallest_minimum():
    assert min_years_required("2-4 years preferred, 1+ years required") == 1
    assert min_years_required("salary 3-5 lpa") is None


# ---- cities, remote, exclusions ------------------------------------------------------------------

CITIES = ["Mumbai", "Navi Mumbai", "Thane"]


@pytest.mark.parametrize("loc, city", [
    ("Mumbai, Maharashtra", "Mumbai"),
    ("Andheri East, Mumbai", "Mumbai"),
    ("Navi Mumbai, Maharashtra", "Navi Mumbai"),
    ("Vashi", "Navi Mumbai"),
    ("Airoli, Thane", "Navi Mumbai"),   # most specific name wins
    ("Thane West", "Thane"),
    ("Pune, Maharashtra", None),
    ("India", None),
])
def test_match_city(loc, city):
    assert match_city(loc, CITIES) == city


def test_remote_detected():
    assert is_remote(job(location="Remote"))
    assert is_remote(job(title="Python Developer (Work From Home)"))
    assert not is_remote(job())


def test_exclusions():
    s = AppSettings()
    s.search.excluded_companies = ["Globex"]
    s.search.excluded_keywords = ["night shift"]
    s.search.min_salary = 300000
    assert excluded(job(company="Globex Technologies Pvt Ltd"), s) == "excluded_company"
    assert excluded(job(desc="Rotational night shift"), s) == "excluded_keyword"
    assert excluded(job(salary_max=250000), s) == "below_min_salary"
    assert excluded(job(salary_max=250000, predicted=True), s) is None  # estimates are not trusted
    assert excluded(job(salary_max=None), s) is None


# ---- dedupe keys -------------------------------------------------------------------------------

def test_dedupe_key_normalises_title_company_city():
    a = dedupe_key("Python Developer", "ABC Technologies Pvt. Ltd.", "Mumbai")
    b = dedupe_key("python  developer!", "ABC Technologies Private Limited", "Mumbai")
    assert a == b
    assert a != dedupe_key("Python Developer", "ABC Technologies", "Thane")


@pytest.mark.parametrize("text, lo, hi", [
    ("₹3,00,000 - ₹4,50,000", 300000, 450000),
    ("₹25k - ₹30k a month", 300000, 360000),
    ("3 - 5 LPA", 300000, 500000),
    ("₹500 an hour", None, None),
    ("", None, None),
])
def test_parse_salary(text, lo, hi):
    assert parse_salary(text) == (lo, hi)
