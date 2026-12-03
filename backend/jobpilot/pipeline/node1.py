"""Node 1 - Fetch (no AI): search every enabled source x role x keyword x city, normalise,
re-check the 24-hour window, match cities, dedupe, filter, store new jobs."""

from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Callable

import httpx
from sqlalchemy import or_, select

from ..models import Application, Job, Role
from ..secret_store import SecretKeyError, redactor
from ..settings_schema import AppSettings
from ..sources import (
    AdzunaClient,
    CallBudget,
    JoobleClient,
    QuotaReached,
    RawJob,
    SourceAuthError,
    SourceError,
    SourceRateLimited,
)
from .filters import age_check, dedupe_key, excluded, fresher_check, is_remote, match_city, normalise_url

if TYPE_CHECKING:
    from ..context import AppContext

log = logging.getLogger(__name__)

MAX_PAGES = {"adzuna": 3, "jooble": 2}
DROP_SAMPLE_LIMIT = 60


@dataclass(frozen=True)
class SearchSpec:
    role_id: int
    role_name: str
    keyword: str
    where: str
    distance_km: int | None = None


@dataclass
class SourceStats:
    enabled: bool
    skipped: str | None = None  # why the source did not run at all
    stopped: str | None = None  # why it stopped early
    searches: int = 0
    calls: int = 0
    fetched: int = 0
    errors: int = 0


@dataclass
class Node1Result:
    fetched: int = 0
    kept: int = 0
    kept_job_ids: list[int] = field(default_factory=list)
    dropped: Counter = field(default_factory=Counter)
    drop_samples: list[dict] = field(default_factory=list)
    sources: dict[str, SourceStats] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    durations_ms: dict[str, int] = field(default_factory=dict)

    def as_stats(self) -> dict:
        return {
            "fetched": self.fetched,
            "kept": self.kept,
            "dropped": dict(self.dropped.most_common()),
            "drop_samples": self.drop_samples,
            "sources": {k: vars(v) for k, v in self.sources.items()},
            "durations_ms": self.durations_ms,
        }


def plan_searches(settings: AppSettings, roles: list[Role], source: str) -> list[SearchSpec]:
    if source == "adzuna" and settings.sources.adzuna.location_mode == "mumbai_radius":
        wheres: list[tuple[str, int | None]] = [("Mumbai", settings.sources.adzuna.radius_km)]
    else:
        wheres = [(c, None) for c in settings.search.cities]
    return [
        SearchSpec(r.id, r.name, kw, where, dist)
        for r in roles if r.enabled
        for kw in r.keywords
        for where, dist in wheres
    ]


def build_clients(ctx: "AppContext", settings: AppSettings, http: httpx.Client,
                  now: Callable[[], datetime]) -> dict[str, AdzunaClient | JoobleClient | str]:
    """Client per source, or a string saying why the source is skipped."""
    out: dict[str, AdzunaClient | JoobleClient | str] = {}
    a = settings.sources.adzuna
    if not a.enabled:
        out["adzuna"] = "turned off in Settings"
    else:
        try:
            app_id, app_key = ctx.secrets.get("adzuna_app_id"), ctx.secrets.get("adzuna_app_key")
        except SecretKeyError as exc:
            app_id = app_key = None
            out["adzuna"] = str(exc)
        if "adzuna" not in out:
            out["adzuna"] = (
                AdzunaClient(app_id, app_key, CallBudget(ctx.sf, "adzuna", a.call_cap, hard_stop=True, now=now), http)
                if app_id and app_key else "app ID or key not set"
            )
    j = settings.sources.jooble
    if not j.enabled:
        out["jooble"] = "turned off in Settings"
    else:
        try:
            key = ctx.secrets.get("jooble_api_key")
        except SecretKeyError as exc:
            key = None
            out["jooble"] = str(exc)
        if "jooble" not in out:
            out["jooble"] = (
                JoobleClient(key, j.host, CallBudget(ctx.sf, "jooble", j.call_cap, hard_stop=False, now=now), http)
                if key else "API key not set"
            )
    return out


def _search(client, spec: SearchSpec, page: int):
    if isinstance(client, AdzunaClient):
        return client.search(spec.keyword, spec.where, page=page, distance_km=spec.distance_km)
    return client.search(spec.keyword, spec.where, page=page)


def fetch_all(clients: dict, settings: AppSettings, roles: list[Role], now: datetime,
              result: Node1Result) -> list[RawJob]:
    raw: list[RawJob] = []
    for name, client in clients.items():
        st = SourceStats(enabled=not (isinstance(client, str) and client == "turned off in Settings"))
        result.sources[name] = st
        if isinstance(client, str):
            st.skipped = client
            continue
        for spec in plan_searches(settings, roles, name):
            st.searches += 1
            stop = False
            for page in range(1, MAX_PAGES[name] + 1):
                try:
                    jobs, total = _search(client, spec, page)
                    st.calls += 1
                except QuotaReached as exc:
                    st.stopped = str(exc)
                    stop = True
                    break
                except (SourceAuthError, SourceRateLimited) as exc:
                    st.calls += 1
                    st.errors += 1
                    st.stopped = redactor.scrub(str(exc))
                    result.errors.append(f"{name}: {st.stopped}")
                    stop = True
                    break
                except SourceError as exc:
                    st.calls += 1
                    st.errors += 1
                    result.errors.append(redactor.scrub(f"{name}: '{spec.keyword}' in {spec.where}, page {page}: {exc}"))
                    break
                for j in jobs:
                    j.role_id, j.search_keyword = spec.role_id, spec.keyword
                raw.extend(jobs)
                st.fetched += len(jobs)
                per_page = 50
                if len(jobs) < per_page or page * per_page >= total:
                    break
                # Nothing on this page is from the last 24 hours: later pages will not help.
                if not any(age_check(j.posted_at, now) is None for j in jobs):
                    break
            if stop:
                break
    return raw


def filter_and_store(ctx: "AppContext", settings: AppSettings, raw: list[RawJob], run_id: int | None,
                     now: datetime, result: Node1Result) -> None:
    seen_ids: set[tuple[str, str]] = set()
    seen_urls: set[str] = set()
    seen_keys: set[str] = set()
    cities = settings.search.cities

    def drop(job: RawJob, reason: str) -> None:
        result.dropped[reason] += 1
        if len(result.drop_samples) < DROP_SAMPLE_LIMIT:
            result.drop_samples.append({
                "reason": reason, "source": job.source, "title": job.title[:160], "company": job.company[:120],
                "location": job.location[:120], "posted_at": job.posted_at.isoformat() if job.posted_at else None,
            })

    with ctx.sf.begin() as s:
        for job in raw:
            reason = age_check(job.posted_at, now)  # re-checked in code; source filters are not trusted
            if reason:
                drop(job, reason)
                continue
            if is_remote(job):
                drop(job, "remote")
                continue
            city = match_city(" ".join([job.location, *job.location_area]), cities)
            if city is None:
                drop(job, "outside_cities")
                continue
            url, key = normalise_url(job.url), dedupe_key(job.title, job.company, city)
            ident = (job.source, job.source_id)
            if ident in seen_ids or url in seen_urls or key in seen_keys:
                drop(job, "duplicate_in_run")
                continue
            seen_ids.add(ident)
            seen_urls.add(url)
            seen_keys.add(key)
            exists = s.scalar(select(Job.id).where(or_(
                (Job.source == job.source) & (Job.source_id == job.source_id),
                Job.url == url,
                Job.dedupe_key == key,
            )).limit(1))
            if exists is not None:
                drop(job, "already_seen")
                continue
            reason = excluded(job, settings)
            if reason:
                drop(job, reason)
                continue
            verdict = fresher_check(job, settings)
            if not verdict.keep:
                drop(job, verdict.reason)
                continue
            row = Job(
                source=job.source, source_id=job.source_id, url=url, title=job.title[:300],
                company=job.company[:300], location=job.location[:300], city=city,
                salary_min=job.salary_min, salary_max=job.salary_max, salary_predicted=job.salary_predicted,
                posted_at=job.posted_at, description=job.description, dedupe_key=key[:400],
                role_id=job.role_id, search_keyword=job.search_keyword, experience_note=verdict.reason[:120],
                run_id=run_id, status="New", score_status="pending",
            )
            s.add(row)
            s.flush()
            s.add(Application(job_id=row.id, status="New"))
            result.kept_job_ids.append(row.id)
    result.kept = len(result.kept_job_ids)


def run_node1(ctx: "AppContext", settings: AppSettings, run_id: int | None, now: datetime) -> Node1Result:
    result = Node1Result()
    with ctx.sf() as s:
        roles = list(s.scalars(select(Role).order_by(Role.sort_order, Role.id)))
    t0 = time.monotonic()
    with ctx.http_client() as http:
        clients = build_clients(ctx, settings, http, ctx.now)
        raw = fetch_all(clients, settings, roles, now, result)
    result.fetched = len(raw)
    t1 = time.monotonic()
    filter_and_store(ctx, settings, raw, run_id, now, result)
    t2 = time.monotonic()
    result.durations_ms = {"fetch": int((t1 - t0) * 1000), "filter": int((t2 - t1) * 1000)}
    log.info("node1 run=%s fetched=%s kept=%s dropped=%s", run_id, result.fetched, result.kept, dict(result.dropped))
    return result
