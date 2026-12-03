"""HTTP API (Phase 2): Run now, runs & logs, source usage, location check."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select

from .context import AppContext
from .models import AiCall, Job, Role, Run
from .pipeline.runner import RunInProgress
from .sources import service as source_service

router = APIRouter(prefix="/api")


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def _run_summary(r: Run, claude_calls: int) -> dict:
    duration = int((r.finished_at - r.started_at).total_seconds() * 1000) if r.finished_at else None
    return {
        "id": r.id, "trigger": r.trigger, "status": r.status, "started_at": r.started_at,
        "finished_at": r.finished_at, "duration_ms": duration, "fetched": r.fetched, "kept": r.kept,
        "scored": r.scored, "tailored": r.tailored, "error_count": r.error_count, "claude_calls": claude_calls,
    }


@router.post("/runs", status_code=202)
def run_now(request: Request) -> dict:
    try:
        run_id = ctx(request).runs.start("manual")
    except RunInProgress as exc:
        raise HTTPException(409, {"message": "A run is already in progress", "run_id": exc.run_id}) from exc
    return {"run_id": run_id}


@router.get("/runs")
def list_runs(request: Request, limit: int = 30) -> dict:
    limit = max(1, min(limit, 200))
    c = ctx(request)
    with c.sf() as s:
        runs = list(s.scalars(select(Run).order_by(Run.id.desc()).limit(limit)))
        counts = dict(s.execute(
            select(AiCall.run_id, func.count()).where(AiCall.run_id.in_([r.id for r in runs])).group_by(AiCall.run_id)
        ).all()) if runs else {}
    return {"busy": c.runs.busy, "current_run_id": c.runs.current_run_id,
            "runs": [_run_summary(r, counts.get(r.id, 0)) for r in runs]}


@router.get("/runs/{run_id}")
def get_run(run_id: int, request: Request) -> dict:
    with ctx(request).sf() as s:
        r = s.get(Run, run_id)
        if not r:
            raise HTTPException(404, "Run not found")
        calls = list(s.scalars(select(AiCall).where(AiCall.run_id == run_id).order_by(AiCall.id)))
        roles = {x.id: x.name for x in s.scalars(select(Role))}
        jobs = list(s.scalars(select(Job).where(Job.run_id == run_id).order_by(Job.posted_at.desc())))
        return {
            **_run_summary(r, len(calls)),
            "stats": r.stats,
            "errors": r.errors,
            "claude_calls_detail": [
                {"id": a.id, "node": a.node, "model": a.model, "attempt": a.attempt, "duration_ms": a.duration_ms,
                 "success": a.success, "error_kind": a.error_kind, "usage": a.usage, "started_at": a.started_at}
                for a in calls
            ],
            "jobs": [
                {"id": j.id, "title": j.title, "company": j.company, "city": j.city, "location": j.location,
                 "source": j.source, "posted_at": j.posted_at, "url": j.url, "role": roles.get(j.role_id),
                 "experience_note": j.experience_note, "salary_min": j.salary_min, "salary_max": j.salary_max,
                 "salary_predicted": j.salary_predicted}
                for j in jobs
            ],
        }


@router.get("/sources/usage")
def sources_usage(request: Request) -> list[dict]:
    return source_service.usage(ctx(request))


@router.post("/sources/{source}/probe")
async def probe_source(source: str, request: Request) -> dict:
    if source not in ("adzuna", "jooble"):
        raise HTTPException(404, "Unknown source")
    return await run_in_threadpool(source_service.probe, ctx(request), source)
