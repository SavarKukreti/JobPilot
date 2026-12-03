"""Shared types for job sources and the per-source call budget (hard rule 10)."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import sessionmaker

from ..models import ApiCallCounter, utcnow


@dataclass
class RawJob:
    """A job as returned by a source, normalised to one schema."""

    source: str
    source_id: str
    title: str
    company: str
    location: str
    salary_min: float | None
    salary_max: float | None
    posted_at: datetime | None
    description: str  # snippet only: sources do not return the full text
    url: str
    salary_predicted: bool = False
    location_area: list[str] = field(default_factory=list)
    contract_time: str | None = None
    # Filled in by Node 1:
    role_id: int | None = None
    search_keyword: str | None = None


class SourceError(Exception):
    """A call failed. Messages never contain keys or full URLs."""


class SourceAuthError(SourceError):
    """Key missing, wrong or not for this country. Stop this source for the run."""


class SourceRateLimited(SourceError):
    """The source itself refused because its limit was hit. Stop this source for the run."""


class QuotaReached(Exception):
    """JobPilot's own cap for this source is used up. Stop this source for the run."""


# ---- call budget -----------------------------------------------------------------------

PERIODS = {"adzuna": "month", "jooble": "day"}


def period_key(source: str, now: datetime) -> str:
    now = now.astimezone(timezone.utc)
    return now.strftime("%Y-%m") if PERIODS[source] == "month" else now.strftime("%Y-%m-%d")


class CallBudget:
    """Counts every outgoing call. With hard_stop, refuses calls once `cap` is reached.

    Adzuna: hard stop at the cap (default 900 per month). Jooble: counts and warns only;
    Jooble itself answers 429 at its 100-per-day limit.
    """

    def __init__(self, sf: sessionmaker, source: str, cap: int, *, hard_stop: bool,
                 now: Callable[[], datetime] = utcnow) -> None:
        self.sf, self.source, self.cap, self.hard_stop, self._now = sf, source, cap, hard_stop, now

    def used(self) -> int:
        with self.sf() as s:
            return s.scalar(select(ApiCallCounter.count).where(
                ApiCallCounter.source == self.source,
                ApiCallCounter.period == period_key(self.source, self._now()))) or 0

    def take(self) -> int:
        """Record one call. Raises QuotaReached (and records nothing) when the cap is used up."""
        period = period_key(self.source, self._now())
        with self.sf.begin() as s:
            used = s.scalar(select(ApiCallCounter.count).where(
                ApiCallCounter.source == self.source, ApiCallCounter.period == period)) or 0
            if self.hard_stop and used >= self.cap:
                raise QuotaReached(f"{self.source}: {used}/{self.cap} calls used this {PERIODS[self.source]}")
            stmt = insert(ApiCallCounter).values(source=self.source, period=period, count=1, updated_at=utcnow())
            s.execute(stmt.on_conflict_do_update(
                index_elements=["source", "period"],
                set_={"count": ApiCallCounter.count + 1, "updated_at": utcnow()},
            ))
        return used + 1


# ---- text helpers ------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(html.unescape(_TAG_RE.sub(" ", text)).split())


def parse_iso(value: str | None) -> datetime | None:
    """ISO 8601 -> aware UTC datetime. Values without a zone are taken as UTC."""
    if not value or not isinstance(value, str):
        return None
    v = value.strip().replace("Z", "+00:00")
    # Python accepts at most 6 fractional digits; Jooble sends 7.
    v = re.sub(r"(\.\d{6})\d+", r"\1", v)
    try:
        dt = datetime.fromisoformat(v)
    except ValueError:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
