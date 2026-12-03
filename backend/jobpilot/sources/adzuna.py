"""Adzuna job search API (India). https://developer.adzuna.com/

GET https://api.adzuna.com/v1/api/jobs/in/search/{page}
    ?app_id&app_key&what&where[&distance]&max_days_old=1&sort_by=date&results_per_page=50
Results carry: id, title, company.display_name, location.display_name/area, created (ISO UTC),
description (a snippet), redirect_url, salary_min/max, salary_is_predicted, contract_time.
"""

from __future__ import annotations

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

BASE_URL = "https://api.adzuna.com/v1/api/jobs/in/search/{page}"
PER_PAGE = 50


class AdzunaClient:
    name = "adzuna"

    def __init__(self, app_id: str, app_key: str, budget: CallBudget, http: httpx.Client) -> None:
        self._id, self._key, self.budget, self.http = app_id, app_key, budget, http

    def search(self, what: str, where: str, *, page: int = 1, distance_km: int | None = None,
               max_days_old: int = 1, per_page: int = PER_PAGE) -> tuple[list[RawJob], int]:
        params: dict[str, str | int] = {
            "app_id": self._id,
            "app_key": self._key,
            "what": what,
            "where": where,
            "max_days_old": max_days_old,
            "sort_by": "date",
            "results_per_page": per_page,
            "content-type": "application/json",
        }
        if distance_km:
            params["distance"] = distance_km
        self.budget.take()  # counts the call; raises QuotaReached before any request at the cap
        try:
            resp = self.http.get(BASE_URL.format(page=page), params=params, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            raise SourceError(f"Adzuna request failed ({type(exc).__name__})") from None
        if resp.status_code in (401, 403):
            raise SourceAuthError(f"Adzuna rejected the app ID or key (HTTP {resp.status_code})")
        if resp.status_code == 429:
            raise SourceRateLimited("Adzuna says too many requests (HTTP 429)")
        if resp.status_code != 200:
            raise SourceError(f"Adzuna HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError:
            raise SourceError("Adzuna returned something that is not JSON") from None
        jobs = [j for j in (self._parse(r) for r in data.get("results") or []) if j]
        return jobs, int(data.get("count") or len(jobs))

    @staticmethod
    def _parse(r: dict) -> RawJob | None:
        if not isinstance(r, dict) or not r.get("id") or not r.get("redirect_url"):
            return None
        loc = r.get("location") or {}
        return RawJob(
            source="adzuna",
            source_id=str(r["id"]),
            title=clean_text(r.get("title")),
            company=clean_text((r.get("company") or {}).get("display_name")),
            location=clean_text(loc.get("display_name")),
            location_area=[str(a) for a in loc.get("area") or []],
            salary_min=_num(r.get("salary_min")),
            salary_max=_num(r.get("salary_max")),
            salary_predicted=str(r.get("salary_is_predicted", "0")) == "1",
            posted_at=parse_iso(r.get("created")),
            description=clean_text(r.get("description")),
            url=str(r["redirect_url"]),
            contract_time=r.get("contract_time"),
        )


def _num(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
