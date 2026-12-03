"""HTTP API (Phase 7): weekly report and Teach node 2."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from .claude.cli import ClaudeUsageLimit
from .context import AppContext

router = APIRouter(prefix="/api/insights")


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


@router.get("")
def overview(request: Request) -> dict:
    c = ctx(request)
    return {**c.insights.overview(), "next_report_at": c.scheduler.next_run_at("weekly-report")}


@router.post("/report")
async def make_report(request: Request) -> dict:
    """Make a report for this week so far (uses Claude for the summary and suggestions)."""
    c = ctx(request)
    await run_in_threadpool(c.insights.make_report, "manual")
    return c.insights.overview()


@router.post("/teach")
async def teach(request: Request) -> dict:
    c = ctx(request)
    try:
        result = await run_in_threadpool(c.insights.teach, None)
    except ClaudeUsageLimit as exc:
        raise HTTPException(429, "Claude usage limit reached. Try again once it resets.") from exc
    return {**c.insights.overview(), "teach": result}


@router.post("/suggestions/{suggestion_id}/accept")
def accept(suggestion_id: int, request: Request) -> dict:
    c = ctx(request)
    try:
        c.insights.accept(suggestion_id)
    except KeyError as exc:
        raise HTTPException(404, "Suggestion not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return c.insights.overview()


@router.post("/suggestions/{suggestion_id}/reject")
def reject(suggestion_id: int, request: Request) -> dict:
    c = ctx(request)
    try:
        c.insights.reject(suggestion_id)
    except KeyError as exc:
        raise HTTPException(404, "Suggestion not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return c.insights.overview()


class RollbackIn(BaseModel):
    version: int


@router.post("/scoring-prompt/rollback")
def rollback(body: RollbackIn, request: Request) -> dict:
    c = ctx(request)
    try:
        c.insights.rollback(body.version)
    except KeyError as exc:
        raise HTTPException(404, "That version does not exist") from exc
    return c.insights.overview()
