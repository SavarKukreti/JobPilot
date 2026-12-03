"""HTTP API (Phase 3): resumes - upload, parse, review, edit, versions."""

from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError

from .context import AppContext
from .models import Resume
from .resumes.extract import MAX_BYTES, ExtractError
from .resumes.service import EMPTY_MASTER, ResumeNotFound

router = APIRouter(prefix="/api/resumes")


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


def _detail(c: AppContext, resume_id: int, version: int | None = None) -> dict:
    try:
        return c.resumes.detail(resume_id, version)
    except ResumeNotFound as exc:
        raise HTTPException(404, "Resume not found") from exc


@router.get("")
def list_resumes(request: Request) -> list[dict]:
    return ctx(request).resumes.list()


@router.get("/template")
def empty_template() -> dict:
    return EMPTY_MASTER


@router.post("", status_code=201)
async def upload(request: Request, file: UploadFile = File(...), name: str = Form("")) -> dict:
    data = await file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "The file is larger than 5 MB.")
    c = ctx(request)
    try:
        resume_id = c.resumes.create(name, file.filename or "resume", data)
    except ExtractError as exc:
        raise HTTPException(422, str(exc)) from exc
    c.resumes.parse_in_background(resume_id)
    return _detail(c, resume_id)


@router.get("/{resume_id}")
def get_resume(resume_id: int, request: Request, version: int | None = None) -> dict:
    return _detail(ctx(request), resume_id, version)


class RenameIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@router.put("/{resume_id}")
def rename(resume_id: int, body: RenameIn, request: Request) -> dict:
    c = ctx(request)
    try:
        c.resumes.rename(resume_id, body.name)
    except ResumeNotFound as exc:
        raise HTTPException(404, "Resume not found") from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _detail(c, resume_id)


class MasterIn(BaseModel):
    master: dict
    note: str | None = Field(None, max_length=300)


@router.put("/{resume_id}/master")
def save_master(resume_id: int, body: MasterIn, request: Request) -> dict:
    c = ctx(request)
    try:
        c.resumes.save_edit(resume_id, body.master, body.note)
    except ResumeNotFound as exc:
        raise HTTPException(404, "Resume not found") from exc
    except ValidationError as exc:
        raise HTTPException(422, exc.errors(include_url=False, include_context=False)) from exc
    return _detail(c, resume_id)


@router.post("/{resume_id}/approve")
def approve(resume_id: int, request: Request) -> dict:
    c = ctx(request)
    try:
        c.resumes.approve(resume_id)
    except ResumeNotFound as exc:
        raise HTTPException(404, "Resume not found") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _detail(c, resume_id)


@router.post("/{resume_id}/parse", status_code=202)
def reparse(resume_id: int, request: Request) -> dict:
    """Retry or re-read with Claude. Only runs when you press it (never automatic)."""
    c = ctx(request)
    _detail(c, resume_id)  # 404 check
    with c.sf.begin() as s:
        s.get(Resume, resume_id).status = "reading"
    c.resumes.parse_in_background(resume_id)
    return _detail(c, resume_id)


@router.post("/{resume_id}/versions/{version}/restore")
def restore(resume_id: int, version: int, request: Request) -> dict:
    c = ctx(request)
    try:
        c.resumes.restore(resume_id, version)
    except ResumeNotFound as exc:
        raise HTTPException(404, "Version not found") from exc
    return _detail(c, resume_id)


@router.get("/{resume_id}/file")
def download(resume_id: int, request: Request):
    try:
        path, filename, kind = ctx(request).resumes.file_path(resume_id)
    except ResumeNotFound as exc:
        raise HTTPException(404, "Resume not found") from exc
    media = "application/pdf" if kind == "pdf" else \
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return FileResponse(path, media_type=media, filename=filename)


@router.delete("/{resume_id}", status_code=204)
def delete(resume_id: int, request: Request) -> None:
    try:
        ctx(request).resumes.delete(resume_id)
    except ResumeNotFound as exc:
        raise HTTPException(404, "Resume not found") from exc
