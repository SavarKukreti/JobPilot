"""Source usage (call counters) and the 'Check locations' probe."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from ..secret_store import redactor
from .adzuna import AdzunaClient
from .base import PERIODS, CallBudget, QuotaReached, SourceError, period_key

if TYPE_CHECKING:
    from ..context import AppContext

PROBE_KEYWORD = "developer"


def usage(ctx: "AppContext") -> list[dict]:
    settings = ctx.settings.get()
    keys = {s["name"]: s["is_set"] for s in ctx.secrets.status()}
    out = []
    for name in ("adzuna", "jooble"):
        cfg = getattr(settings.sources, name)
        budget = CallBudget(ctx.sf, name, cfg.call_cap, hard_stop=name == "adzuna", now=ctx.now)
        used = budget.used()
        out.append({
            "source": name,
            "enabled": cfg.enabled,
            "keys_set": keys["adzuna_app_id"] and keys["adzuna_app_key"] if name == "adzuna" else keys["jooble_api_key"],
            "used": used,
            "cap": cfg.call_cap,
            "period": PERIODS[name],
            "period_key": period_key(name, ctx.now()),
            "warn_pct": cfg.warn_pct,
            "warn": used >= cfg.call_cap * cfg.warn_pct / 100,
            "at_cap": used >= cfg.call_cap,
            "stops_at_cap": name == "adzuna",
        })
    return out


def probe(ctx: "AppContext", source: str) -> dict:
    """One search per configured city (plus a Mumbai radius search on Adzuna) to see how the
    source labels Mumbai, Navi Mumbai and Thane. Uses real calls, counted against the cap."""
    from ..pipeline.filters import match_city
    from ..pipeline.node1 import build_clients

    settings = ctx.settings.get()
    report: dict = {"source": source, "keyword": PROBE_KEYWORD, "searches": [], "error": None}
    with ctx.http_client() as http:
        client = build_clients(ctx, settings, http, ctx.now)[source]
        if isinstance(client, str):
            report["error"] = f"{source.capitalize()} not ready: {client}"
            return report
        plan: list[tuple[str, int | None]] = [(c, None) for c in settings.search.cities]
        if isinstance(client, AdzunaClient):
            plan.append(("Mumbai", settings.sources.adzuna.radius_km))
        for where, dist in plan:
            entry: dict = {"where": where, "distance_km": dist}
            try:
                if isinstance(client, AdzunaClient):
                    jobs, total = client.search(PROBE_KEYWORD, where, distance_km=dist, max_days_old=7, per_page=30)
                else:
                    jobs, total = client.search(PROBE_KEYWORD, where, per_page=30)
            except QuotaReached as exc:
                report["error"] = str(exc)
                break
            except SourceError as exc:
                entry["error"] = redactor.scrub(str(exc))
                report["searches"].append(entry)
                if "rejected" in str(exc) or "limit" in str(exc):
                    break
                continue
            labels = Counter(j.location for j in jobs if j.location)
            areas = Counter(" › ".join(j.location_area) for j in jobs if j.location_area)
            matched = Counter(match_city(" ".join([j.location, *j.location_area]), settings.search.cities) or "no match"
                              for j in jobs)
            entry.update({
                "total": total,
                "sample_size": len(jobs),
                "labels": labels.most_common(10),
                "areas": areas.most_common(10),
                "matched_as": matched.most_common(),
            })
            report["searches"].append(entry)
    return report
