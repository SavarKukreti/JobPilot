"""Node 1 rules: 24-hour check, city matching, fresher filter, exclusions, dedupe keys. No AI."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from ..settings_schema import AppSettings
from ..sources.base import RawJob

MAX_AGE = timedelta(hours=24)
FUTURE_SLACK = timedelta(hours=2)  # small clock or time-zone skew in a source's dates


# ---- 24-hour check (hard rule 9) ------------------------------------------------------

def age_check(posted_at: datetime | None, now: datetime) -> str | None:
    """None if the job was posted in the last 24 hours, else a drop reason."""
    if posted_at is None:
        return "no_posted_date"
    if posted_at < now - MAX_AGE:
        return "older_than_24h"
    if posted_at > now + FUTURE_SLACK:
        return "posted_date_in_future"
    return None


# ---- keyword matching --------------------------------------------------------------------

def _has_word(text: str, phrase: str) -> bool:
    phrase = phrase.strip().lower()
    if not phrase:
        return False
    return re.search(r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])", text) is not None


# ---- cities ----------------------------------------------------------------------------------

# Localities that sources often give instead of the city name. Only used for the three
# default cities; any other city you add matches on its own name.
CITY_ALIASES: dict[str, list[str]] = {
    "navi mumbai": ["navi mumbai", "new mumbai", "vashi", "nerul", "belapur", "cbd belapur", "kharghar",
                    "airoli", "ghansoli", "kopar khairane", "sanpada", "turbhe", "seawoods", "juinagar",
                    "mahape", "rabale", "ulwe", "taloja", "kamothe", "kalamboli"],
    "thane": ["thane", "thane west", "thane east", "ghodbunder", "wagle estate", "kolshet", "majiwada",
              "kasarvadavali", "manpada", "balkum"],
    "mumbai": ["mumbai", "bombay", "andheri", "powai", "bandra", "bkc", "bandra kurla complex", "goregaon",
               "malad", "lower parel", "worli", "vikhroli", "kurla", "chembur", "ghatkopar", "mulund",
               "borivali", "kandivali", "dadar", "fort", "nariman point", "churchgate", "santacruz",
               "vile parle", "jogeshwari", "marol", "saki naka", "sakinaka", "prabhadevi", "parel",
               "bhandup", "kanjurmarg", "dahisar", "colaba", "byculla", "matunga", "sion", "wadala"],
}

REMOTE_WORDS = ["remote", "work from home", "wfh", "anywhere in india", "pan india"]


def match_city(location_text: str, cities: list[str]) -> str | None:
    """Return which configured city the job is in. Longest, most specific names win, so
    'Vashi, Navi Mumbai' is Navi Mumbai, not Mumbai."""
    text = location_text.lower()
    candidates: list[tuple[str, str]] = []  # (alias, city)
    for city in cities:
        for alias in CITY_ALIASES.get(city.lower(), [city.lower()]):
            candidates.append((alias, city))
    for alias, city in sorted(candidates, key=lambda c: -len(c[0])):
        if _has_word(text, alias):
            return city
    return None


def is_remote(job: RawJob) -> bool:
    text = f"{job.location} {job.title}".lower()
    return any(_has_word(text, w) for w in REMOTE_WORDS)


# ---- fresher filter -------------------------------------------------------------------------

_Y = r"(?:years?|yrs?)"
_N = r"(\d{1,2})"
_DASH = r"\s*(?:-|–|—|to)\s*"
EXPERIENCE_PATTERNS = [
    re.compile(_N + _DASH + _N + r"\s*\+?\s*" + _Y),                                  # 0-2 years, 1 to 3 yrs
    re.compile(r"(?:minimum|min\.?|at\s*least|atleast)\s*(?:of\s*)?" + _N + r"\s*\+?\s*" + _Y),  # at least 2 years
    re.compile(_N + r"\s*\+\s*" + _Y),                                                  # 3+ years
    re.compile(_N + r"\s*" + _Y + r"\s*\+"),                                            # 3 years+
    re.compile(_N + r"\s*" + _Y + r"\s*(?:of\s+)?(?:relevant\s+|professional\s+|work\s+|industry\s+|hands[- ]on\s+)?"
               r"(?:experience|exp)\b"),                                                # 2 years of experience
    re.compile(r"\b(?:experience|exp)\.?\s*(?:required|needed)?\s*[:\-]?\s*" + _N + r"(?:" + _DASH + r"\d{1,2})?\s*\+?\s*" + _Y),
]


def min_years_required(text: str) -> int | None:
    """Smallest minimum experience the text asks for, or None if it never says."""
    mins = []
    for pat in EXPERIENCE_PATTERNS:
        for m in pat.finditer(text):
            n = int(m.group(1))
            if n < 15:  # "a company with 25+ years of experience" is not a job requirement
                mins.append(n)
    return min(mins) if mins else None


@dataclass
class FresherVerdict:
    keep: bool
    reason: str  # drop reason, or a short note on why it was kept


def fresher_check(job: RawJob, settings: AppSettings) -> FresherVerdict:
    """Fresher = minimum required experience is 0 years (spec).

    1. Title contains a senior word (senior, lead, manager...)  -> drop
    2. Internship and internships are off                       -> drop
    3. Says fresher / entry level / trainee / graduate / 0 years,
       or a range that starts at 0 (0-2 years)                  -> keep
    4. Minimum of 1 year or more                                -> drop
    5. Experience not stated                                    -> keep (Node 2 judges) or drop, per setting
    """
    f = settings.fresher
    title = job.title.lower()
    text = f"{job.title} {job.description}".lower()

    for w in f.drop_title_keywords:
        if _has_word(title, w):
            return FresherVerdict(False, "senior_title")

    if not settings.search.include_internships:
        if re.search(r"(?<![a-z])intern(ship)?s?(?![a-z])", f"{title} {(job.contract_time or '').lower()}"):
            return FresherVerdict(False, "internship")

    years = min_years_required(text)
    for w in f.keep_keywords:
        if _has_word(text, w):
            return FresherVerdict(True, f"says '{w}'")
    if years == 0:
        return FresherVerdict(True, "range starts at 0 years")
    if years is not None and years >= 1:
        return FresherVerdict(False, "needs_experience")
    if f.keep_when_unstated:
        return FresherVerdict(True, "experience not stated")
    return FresherVerdict(False, "experience_not_stated")


# ---- exclusions ---------------------------------------------------------------------------------

def excluded(job: RawJob, settings: AppSettings) -> str | None:
    company = normalise_company(job.company)
    for c in settings.search.excluded_companies:
        nc = normalise_company(c)
        if nc and (company == nc or _has_word(company, nc)):
            return "excluded_company"
    text = f"{job.title} {job.description}".lower()
    for k in settings.search.excluded_keywords:
        if _has_word(text, k):
            return "excluded_keyword"
    min_salary = settings.search.min_salary
    if min_salary and job.salary_max is not None and not job.salary_predicted and job.salary_max < min_salary:
        return "below_min_salary"
    return None


# ---- dedupe ----------------------------------------------------------------------------------------

_LEGAL = re.compile(r"\b(pvt|private|ltd|limited|llp|inc|corp|corporation|co|company|india)\b\.?")


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def normalise_company(name: str) -> str:
    return _norm(_LEGAL.sub(" ", _norm(name)))


def dedupe_key(title: str, company: str, city: str) -> str:
    """Normalised title + company + city: catches the same ad on Adzuna and Jooble."""
    return f"{_norm(title)}|{normalise_company(company)}|{city.lower()}"


def normalise_url(url: str) -> str:
    return url.strip().split("#")[0].rstrip("/")
