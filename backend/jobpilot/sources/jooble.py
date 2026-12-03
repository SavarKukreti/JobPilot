"""Jooble REST API.

POST {host}/api/{key}  JSON {"keywords", "location", "page", "ResultOnPage"}
Response: {"totalCount", "jobs": [{id, title, location, snippet, salary, source, type, link,
company, updated}]}. Keys are per country site (India: from in.jooble.org). Free plan: 100
requests a day per key, reset 00:00 UTC; HTTP 429 when exceeded. There is no date filter, so
the 24-hour check happens in code. `updated` has no time zone; it is read as UTC.
"""

from __future__ import annotations

import re

import httpx

from .base import (
    CallBudget,
    RawJob,
    SourceAuthError,
    SourceError,
    SourceRateLimited,
    clean_text,
    parse_iso,
)

PER_PAGE = 50


class JoobleClient:
    name = "jooble"

    def __init__(self, api_key: str, host: str, budget: CallBudget, http: httpx.Client) -> None:
        self._key, self.host, self.budget, self.http = api_key, host.rstrip("/"), budget, http

    def search(self, keywords: str, location: str, *, page: int = 1, per_page: int = PER_PAGE) -> tuple[list[RawJob], int]:
        body = {"keywords": keywords, "location": location, "page": page, "ResultOnPage": per_page}
        self.budget.take()
        try:
            resp = self.http.post(f"{self.host}/api/{self._key}", json=body, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise SourceError(f"Jooble request failed ({type(exc).__name__})") from None
        if resp.status_code in (401, 403):
            raise SourceAuthError(f"Jooble rejected the key for {self.host} (HTTP {resp.status_code})")
        if resp.status_code == 429:
            raise SourceRateLimited("Jooble daily request limit reached (HTTP 429)")
        if resp.status_code != 200:
            raise SourceError(f"Jooble HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError:
            raise SourceError("Jooble returned something that is not JSON") from None
        jobs = [j for j in (self._parse(r) for r in data.get("jobs") or []) if j]
        return jobs, int(data.get("totalCount") or len(jobs))

    @staticmethod
    def _parse(r: dict) -> RawJob | None:
        if not isinstance(r, dict) or r.get("id") in (None, "") or not r.get("link"):
            return None
        lo, hi = parse_salary(r.get("salary"))
        return RawJob(
            source="jooble",
            source_id=str(r["id"]),
            title=clean_text(r.get("title")),
            company=clean_text(r.get("company")),
            location=clean_text(r.get("location")),
            salary_min=lo,
            salary_max=hi,
            posted_at=parse_iso(r.get("updated")),
            description=clean_text(r.get("snippet")),
            url=str(r["link"]),
            contract_time=clean_text(r.get("type")) or None,
        )


_NUM_RE = re.compile(r"(\d+(?:[.,]\d+)*)\s*(k|lakh|lakhs|lac|lacs|l|lpa|cr|crore)?\b", re.IGNORECASE)
_MULT = {"k": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "l": 1e5, "lpa": 1e5, "cr": 1e7, "crore": 1e7}


def parse_salary(text: str | None) -> tuple[float | None, float | None]:
    """'₹3,00,000 - ₹4,50,000', '25k - 30k a month', '3 - 5 LPA' -> yearly INR (min, max)."""
    if not text or not isinstance(text, str):
        return None, None
    t = text.lower()
    if any(w in t for w in ("hour", "day", "week")):
        return None, None  # not comparable to a yearly figure
    found = _NUM_RE.findall(t)
    values = []
    for i, (num, unit) in enumerate(found):
        # "3 - 5 LPA": a number without a unit takes the unit of the next number that has one.
        unit = unit or next((u for _, u in found[i + 1:] if u), "")
        values.append(float(num.replace(",", "")) * (_MULT.get(unit.lower(), 1) if unit else 1))
    if not values:
        return None, None
    per_month = "month" in t or "/mo" in t or "pm" in t.split()
    if "lpa" in t or "lakh" in t or "lac" in t:
        per_month = False
    if per_month:
        values = [v * 12 for v in values]
    return min(values), max(values)
