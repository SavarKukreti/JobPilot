"""HTTP API (Phase 4): Today, Tracker, job detail, statuses, notes, full JD + re-score,
Paste a job, CSV export, Retry scoring."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator

from .context import AppContext
from .jobs_service import DuplicateJob, JobFilters, JobNotFound
from .models import APPLICATION_STATUSES
from .pipeline.runner import RunInProgress

router = APIRouter(prefix="/api")


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def _filters(c: AppContext, status: list[str] | None, role_id: int | None, city: str | None, source: str | None,
             score_min: int | None, score_max: int | None, date_from: date | None, date_to: date | None,
             q: str | None, sort: str, direction: str) -> JobFilters:
    tz = ZoneInfo(c.settings.get().general.timezone)

    def at(d: date | None, plus: int = 0) -> datetime | None:
        return datetime.combine(d + timedelta(days=plus), time(), tzinfo=tz) if d else None

    return JobFilters(status=status or None, role_id=role_id, city=city or None, source=source or None,
                      score_min=score_min, score_max=score_max, date_from=at(date_from),
                      date_to=at(date_to, 1), q=q or None, sort=sort,
                      direction="asc" if direction == "asc" else "desc")


FILTER_DOC = "Dates are days in your time zone (first seen), both ends included."


@router.get("/jobs", description=FILTER_DOC)
def list_jobs(request: Request, status: list[str] | None = Query(None), role_id: int | None = None,
              city: str | None = None, source: str | None = None, score_min: int | None = None,
              score_max: int | None = None, date_from: date | None = None, date_to: date | None = None,
              q: str | None = None, sort: str = "score", direction: str = "desc",
              limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)) -> dict:
    c = ctx(request)
    f = _filters(c, status, role_id, city, source, score_min, score_max, date_from, date_to, q, sort, direction)
    return c.jobs.list(f, limit, offset)


@router.get("/jobs/export.csv", description=FILTER_DOC)
def export_csv(request: Request, status: list[str] | None = Query(None), role_id: int | None = None,
               city: str | None = None, source: str | None = None, score_min: int | None = None,
               score_max: int | None = None, date_from: date | None = None, date_to: date | None = None,
               q: str | None = None, sort: str = "score", direction: str = "desc") -> Response:
    c = ctx(request)
    f = _filters(c, status, role_id, city, source, score_min, score_max, date_from, date_to, q, sort, direction)
    body = "﻿" + c.jobs.csv(f)  # BOM so Excel reads UTF-8 (₹, names) correctly
    stamp = c.now().astimezone(ZoneInfo(c.settings.get().general.timezone)).strftime("%Y-%m-%d")
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="jobpilot-jobs-{stamp}.csv"'})


@router.get("/jobs/statuses")
def statuses() -> list[str]:
    return list(APPLICATION_STATUSES)


@router.get("/jobs/{job_id}")
def get_job(job_id: int, request: Request) -> dict:
    try:
        return ctx(request).jobs.get(job_id)
    except JobNotFound as exc:
        raise HTTPException(404, "Job not found") from exc


class StatusIn(BaseModel):
    status: str


@router.put("/jobs/{job_id}/status")
def set_status(job_id: int, body: StatusIn, request: Request) -> dict:
    try:
        return ctx(request).jobs.set_status(job_id, body.status)
    except JobNotFound as exc:
        raise HTTPException(404, "Job not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/jobs/{job_id}/replied")
def mark_replied(job_id: int, request: Request) -> dict:
    try:
        return ctx(request).jobs.mark_replied(job_id)
    except JobNotFound as exc:
        raise HTTPException(404, "Job not found") from exc


class NotesIn(BaseModel):
    notes: str = Field("", max_length=20_000)


@router.put("/jobs/{job_id}/notes")
def set_notes(job_id: int, body: NotesIn, request: Request) -> dict:
    try:
        return ctx(request).jobs.set_notes(job_id, body.notes)
    except JobNotFound as exc:
        raise HTTPException(404, "Job not found") from exc


class FullDescriptionIn(BaseModel):
    text: str = Field(max_length=60_000)
    rescore: bool = True


@router.put("/jobs/{job_id}/full-description", status_code=202)
def set_full_description(job_id: int, body: FullDescriptionIn, request: Request) -> dict:
    c = ctx(request)
    try:
        c.jobs.set_full_description(job_id, body.text)
        if body.rescore:
            c.jobs.rescore_in_background(job_id)
        return c.jobs.get(job_id)
    except JobNotFound as exc:
        raise HTTPException(404, "Job not found") from exc


@router.post("/jobs/{job_id}/rescore", status_code=202)
def rescore(job_id: int, request: Request) -> dict:
    c = ctx(request)
    try:
        c.jobs.rescore_in_background(job_id)
        return c.jobs.get(job_id)
    except JobNotFound as exc:
        raise HTTPException(404, "Job not found") from exc


class ManualJobIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    title: str = Field(min_length=2, max_length=300)
    company: str = Field("", max_length=300)
    city: str = Field(min_length=2, max_length=80)
    role_id: int
    description: str = Field(min_length=80, max_length=60_000)

    @field_validator("url")
    @classmethod
    def http_url(cls, v: str) -> str:
        v = v.strip()
        if not v.lower().startswith(("https://", "http://")):
            raise ValueError("Paste the full link, starting with https://")
        return v


@router.post("/jobs/manual", status_code=201)
def add_manual(body: ManualJobIn, request: Request) -> dict:
    c = ctx(request)
    try:
        job_id = c.jobs.add_manual(url=body.url, title=body.title, company=body.company, city=body.city,
                                   role_id=body.role_id, description=body.description)
    except DuplicateJob as exc:
        raise HTTPException(409, {"message": str(exc), "job_id": exc.job_id}) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return c.jobs.get(job_id)


@router.get("/today")
def today(request: Request) -> dict:
    return ctx(request).jobs.today()


@router.post("/scoring/retry", status_code=202)
def retry_scoring(request: Request) -> dict:
    """Resume AI work after a usage limit. Runs only when you press Retry."""
    try:
        run_id = ctx(request).runs.start("retry")
    except RunInProgress as exc:
        raise HTTPException(409, {"message": "A run is already in progress", "run_id": exc.run_id}) from exc
    return {"run_id": run_id}


# ---- Follow-ups (Node 5) and the schedule ----------------------------------------------------

@router.get("/followups")
def followups(request: Request) -> dict:
    return ctx(request).followups.overview()


@router.post("/followups/{job_id}/draft")
async def draft_followup(job_id: int, request: Request) -> dict:
    """Write a follow-up draft now (uses Claude)."""
    from fastapi.concurrency import run_in_threadpool

    from .claude.cli import ClaudeUsageLimit

    c = ctx(request)
    try:
        ok = await run_in_threadpool(c.followups.draft, job_id)
    except KeyError as exc:
        raise HTTPException(404, "No application for this job") from exc
    except ClaudeUsageLimit as exc:
        raise HTTPException(429, "Claude usage limit reached. Try again once it resets.") from exc
    if not ok:
        raise HTTPException(502, "Claude's draft could not be used twice. Try again.")
    return c.followups.overview()


@router.post("/followups/{job_id}/sent")
def followup_sent(job_id: int, request: Request) -> dict:
    """You sent the follow-up yourself; this records it. JobPilot sends nothing."""
    c = ctx(request)
    try:
        c.followups.mark_sent(job_id)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return c.followups.overview()


@router.get("/schedule")
def schedule(request: Request) -> dict:
    c = ctx(request)
    g = c.settings.get().general
    return {"run_time": g.run_time, "timezone": g.timezone, "next_run_at": c.scheduler.next_run_at()}
