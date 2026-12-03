"""HTTP API (Phase 5): tailored resumes (review, approve, edit, download) and messages."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError

from .context import AppContext
from .documents.service import DocumentNotFound, DownloadBlocked
from .jobs_service import JobNotFound

router = APIRouter(prefix="/api")

MEDIA = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


@router.get("/documents/libreoffice")
async def libreoffice(request: Request) -> dict:
    return await run_in_threadpool(ctx(request).documents.libreoffice)


@router.post("/jobs/{job_id}/documents", status_code=202)
def prepare(job_id: int, request: Request) -> dict:
    """Tailor a resume and write messages for this job now (uses Claude)."""
    c = ctx(request)
    try:
        c.jobs.get(job_id)
    except JobNotFound as exc:
        raise HTTPException(404, "Job not found") from exc
    c.documents.prepare_in_background(job_id)
    return c.jobs.get(job_id)


@router.get("/documents/{doc_id}")
def get_document(doc_id: int, request: Request) -> dict:
    try:
        return ctx(request).documents.document(doc_id)
    except DocumentNotFound as exc:
        raise HTTPException(404, "Document not found") from exc


class ApproveIn(BaseModel):
    paths: list[str] | None = None  # None approves every flagged line


@router.post("/documents/{doc_id}/approve")
async def approve(doc_id: int, body: ApproveIn, request: Request) -> dict:
    c = ctx(request)
    try:
        await run_in_threadpool(c.documents.approve, doc_id, body.paths)
        return c.documents.document(doc_id)
    except DocumentNotFound as exc:
        raise HTTPException(404, "Document not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


class TailoredIn(BaseModel):
    tailored: dict


@router.put("/documents/{doc_id}/tailored")
async def save_tailored(doc_id: int, body: TailoredIn, request: Request) -> dict:
    c = ctx(request)
    try:
        await run_in_threadpool(c.documents.save_tailored, doc_id, body.tailored)
        return c.documents.document(doc_id)
    except DocumentNotFound as exc:
        raise HTTPException(404, "Document not found") from exc
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_context=False)) from exc


@router.post("/documents/{doc_id}/pdf")
async def remake_pdf(doc_id: int, request: Request) -> dict:
    c = ctx(request)
    try:
        await run_in_threadpool(c.documents.remake_pdf, doc_id)
        return c.documents.document(doc_id)
    except DocumentNotFound as exc:
        raise HTTPException(404, "Document not found") from exc
    except DownloadBlocked as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/documents/{doc_id}/{kind}")
def download(doc_id: int, kind: str, request: Request):
    if kind not in MEDIA:
        raise HTTPException(404, "Unknown file type")
    try:
        path = ctx(request).documents.file_for(doc_id, kind)
    except DocumentNotFound as exc:
        raise HTTPException(404, "Document not found") from exc
    except DownloadBlocked as exc:
        raise HTTPException(409, str(exc)) from exc
    return FileResponse(path, media_type=MEDIA[kind], filename=path.name)


@router.post("/messages/{message_id}/copied", status_code=204)
def copied(message_id: int, request: Request) -> None:
    """Records that you copied this draft (used by the weekly report). Nothing is sent."""
    try:
        ctx(request).documents.mark_copied(message_id)
    except DocumentNotFound as exc:
        raise HTTPException(404, "Message not found") from exc
