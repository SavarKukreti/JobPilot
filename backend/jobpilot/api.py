"""HTTP API (Phase 1): settings, keys, roles, prompts, Claude status/check, AI call log."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from . import __version__
from .context import AppContext
from .models import AiCall, Resume, Role
from .prompts import PROMPTS
from .secret_store import ALLOWED_SECRETS, SecretKeyError
from .settings_schema import AppSettings

router = APIRouter(prefix="/api")


def ctx(request: Request) -> AppContext:
    return request.app.state.ctx


# ---- health -------------------------------------------------------------------------

@router.get("/health")
def health() -> dict:
    return {"ok": True, "version": __version__}


# ---- settings -----------------------------------------------------------------------

@router.get("/settings", response_model=AppSettings)
def get_settings(request: Request) -> AppSettings:
    return ctx(request).settings.get()


@router.get("/settings/defaults", response_model=AppSettings)
def get_default_settings() -> AppSettings:
    return AppSettings()


@router.put("/settings", response_model=AppSettings)
def put_settings(body: AppSettings, request: Request) -> AppSettings:
    saved = ctx(request).settings.save(body)
    ctx(request).scheduler.reschedule()  # run time or time zone may have changed
    return saved


# ---- secrets (values are write-only) --------------------------------------------

class SecretIn(BaseModel):
    value: str = Field(min_length=1, max_length=512)


class SecretStatus(BaseModel):
    name: str
    label: str
    is_set: bool
    updated_at: datetime | None


@router.get("/secrets", response_model=list[SecretStatus])
def list_secrets(request: Request) -> list[dict]:
    return ctx(request).secrets.status()


@router.put("/secrets/{name}", response_model=list[SecretStatus])
def set_secret(name: str, body: SecretIn, request: Request) -> list[dict]:
    if name not in ALLOWED_SECRETS:
        raise HTTPException(404, "Unknown key name")
    try:
        ctx(request).secrets.set(name, body.value)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return ctx(request).secrets.status()


@router.delete("/secrets/{name}", response_model=list[SecretStatus])
def delete_secret(name: str, request: Request) -> list[dict]:
    if name not in ALLOWED_SECRETS:
        raise HTTPException(404, "Unknown key name")
    ctx(request).secrets.delete(name)
    return ctx(request).secrets.status()


# ---- roles --------------------------------------------------------------------------

class RoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    keywords: list[str] = Field(default_factory=list)
    enabled: bool = True
    resume_id: int | None = None

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v

    @field_validator("keywords")
    @classmethod
    def clean_keywords(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for k in (x.strip() for x in v):
            if k and k.lower() not in {o.lower() for o in out}:
                out.append(k)
        if not out:
            raise ValueError("Add at least one search keyword")
        return out


class RoleOut(RoleIn):
    id: int
    sort_order: int


def _role_out(r: Role) -> RoleOut:
    return RoleOut(id=r.id, name=r.name, keywords=r.keywords, enabled=r.enabled, sort_order=r.sort_order,
                   resume_id=r.resume_id)


def _check_resume(s, resume_id: int | None) -> None:
    if resume_id is not None and s.get(Resume, resume_id) is None:
        raise HTTPException(422, "That resume does not exist")


@router.get("/roles", response_model=list[RoleOut])
def list_roles(request: Request) -> list[RoleOut]:
    with ctx(request).sf() as s:
        return [_role_out(r) for r in s.scalars(select(Role).order_by(Role.sort_order, Role.id))]


@router.post("/roles", response_model=RoleOut, status_code=201)
def create_role(body: RoleIn, request: Request) -> RoleOut:
    try:
        with ctx(request).sf.begin() as s:
            _check_resume(s, body.resume_id)
            last = s.scalar(select(Role.sort_order).order_by(Role.sort_order.desc()).limit(1)) or 0
            role = Role(name=body.name, keywords=body.keywords, enabled=body.enabled, sort_order=last + 1,
                        resume_id=body.resume_id)
            s.add(role)
            s.flush()
            return _role_out(role)
    except IntegrityError as exc:
        raise HTTPException(409, "A role with that name already exists") from exc


@router.put("/roles/{role_id}", response_model=RoleOut)
def update_role(role_id: int, body: RoleIn, request: Request) -> RoleOut:
    try:
        with ctx(request).sf.begin() as s:
            role = s.get(Role, role_id)
            if not role:
                raise HTTPException(404, "Role not found")
            _check_resume(s, body.resume_id)
            role.name, role.keywords, role.enabled = body.name, body.keywords, body.enabled
            role.resume_id = body.resume_id
            s.flush()
            return _role_out(role)
    except IntegrityError as exc:
        raise HTTPException(409, "A role with that name already exists") from exc


@router.delete("/roles/{role_id}", status_code=204)
def delete_role(role_id: int, request: Request) -> None:
    with ctx(request).sf.begin() as s:
        role = s.get(Role, role_id)
        if not role:
            raise HTTPException(404, "Role not found")
        s.delete(role)


# ---- prompt templates ---------------------------------------------------------------

class PromptIn(BaseModel):
    content: str = Field(min_length=1, max_length=50_000)


def _prompt_or_404(name: str) -> None:
    if name not in PROMPTS:
        raise HTTPException(404, "Unknown prompt")


@router.get("/prompts")
def list_prompts(request: Request) -> list[dict]:
    return ctx(request).prompts.list()


@router.put("/prompts/{name}")
def save_prompt(name: str, body: PromptIn, request: Request) -> list[dict]:
    _prompt_or_404(name)
    try:
        ctx(request).prompts.save(name, body.content)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return ctx(request).prompts.list()


@router.post("/prompts/{name}/reset")
def reset_prompt(name: str, request: Request) -> list[dict]:
    _prompt_or_404(name)
    ctx(request).prompts.reset(name)
    return ctx(request).prompts.list()


@router.get("/prompts/{name}/versions")
def prompt_versions(name: str, request: Request) -> list[dict]:
    _prompt_or_404(name)
    return [
        {"version": v.version, "source": v.source, "note": v.note, "is_active": v.is_active,
         "created_at": v.created_at, "content": v.content}
        for v in ctx(request).prompts.versions(name)
    ]


# ---- Claude ---------------------------------------------------------------------------

@router.get("/claude/status")
def claude_status(request: Request) -> dict:
    c = ctx(request)
    return {"checking": c.claude_checking, "result": c.claude_status}


@router.post("/claude/check")
async def claude_check(request: Request) -> dict:
    c = ctx(request)
    result = await run_in_threadpool(c.run_claude_check)
    return {"checking": False, "result": result}


@router.get("/claude/calls")
def claude_calls(request: Request, limit: int = 50) -> list[dict]:
    limit = max(1, min(limit, 500))
    with ctx(request).sf() as s:
        rows = s.scalars(select(AiCall).order_by(AiCall.id.desc()).limit(limit))
        return [
            {"id": r.id, "run_id": r.run_id, "node": r.node, "model": r.model, "attempt": r.attempt,
             "started_at": r.started_at, "duration_ms": r.duration_ms, "success": r.success,
             "error_kind": r.error_kind, "error_message": r.error_message, "usage": r.usage}
            for r in rows
        ]


def install_error_handlers(app) -> None:
    from fastapi.responses import JSONResponse

    @app.exception_handler(SecretKeyError)
    async def _secret_key(_request, exc: SecretKeyError):
        return JSONResponse(status_code=500, content={"detail": str(exc)})

    @app.exception_handler(ValidationError)
    async def _validation(_request, exc: ValidationError):
        return JSONResponse(status_code=422, content={"detail": exc.errors(include_url=False)})
