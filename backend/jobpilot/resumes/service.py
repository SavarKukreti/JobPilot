"""Resume lifecycle: upload -> extract text -> Claude parses to JSON -> you review -> ready.

Status:
  reading             Claude is turning the text into JSON
  needs_review        parsed; check it against your file and approve or edit
  ready               approved or edited by you; used for scoring and tailoring
  parse_failed        Claude's reply was unusable twice; retry or fill it in yourself
  waiting_for_claude  usage limit reached; press Retry later (never retried automatically)

Every change to the master JSON is a new version; old versions can be restored.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import uuid
from typing import TYPE_CHECKING

from pydantic import ValidationError
from sqlalchemy import func, select, update

from ..claude.cli import ClaudeUsageLimit
from ..models import Resume, ResumeVersion, Role
from ..prompts import render
from ..resume_schema import MasterResume
from .check import unverified
from .extract import detect_type, extract_text

if TYPE_CHECKING:
    from ..context import AppContext

log = logging.getLogger(__name__)

EMPTY_MASTER = MasterResume(name="").model_dump(mode="json")


class ResumeNotFound(KeyError):
    pass


class ResumeService:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx
        self._parsing: set[int] = set()
        self._lock = threading.Lock()

    # ---- create -------------------------------------------------------------------------

    def create(self, name: str, filename: str, data: bytes) -> int:
        """Save the file and its text. Raises ExtractError with a user-facing message."""
        kind = detect_type(filename, data)
        text = extract_text(kind, data)
        stored = f"{uuid.uuid4().hex}.{kind}"
        path = self.ctx.paths.resumes / stored
        path.write_bytes(data)
        path.chmod(0o600)
        with self.ctx.sf.begin() as s:
            r = Resume(
                name=(name.strip() or filename.rsplit(".", 1)[0])[:120], original_filename=filename[:255],
                stored_file=stored, file_type=kind, file_sha256=hashlib.sha256(data).hexdigest(),
                extracted_text=text, status="reading",
            )
            s.add(r)
            s.flush()
            return r.id

    # ---- parse with Claude ------------------------------------------------------------------

    def parse(self, resume_id: int) -> str:
        """Run the resume_parse prompt. Returns the new status. Safe to call from a thread."""
        with self._lock:
            if resume_id in self._parsing:
                return "reading"
            self._parsing.add(resume_id)
        try:
            with self.ctx.sf.begin() as s:
                r = self._get(s, resume_id)
                r.status, r.status_detail = "reading", None
                text = r.extracted_text
            settings = self.ctx.settings.get()
            prompt = render("resume_parse", self.ctx.prompts.active("resume_parse").content, {"resume_text": text})
            try:
                res = self.ctx.claude_client().call_json(
                    node="resume_parse", model=settings.claude.models.resume_parse, prompt=prompt, schema=MasterResume,
                )
            except ClaudeUsageLimit as exc:
                return self._set_status(resume_id, "waiting_for_claude",
                                        f"Claude usage limit reached ({exc}). Press Retry once it resets.")
            if not res.ok:
                return self._set_status(resume_id, "parse_failed", res.error)
            self._add_version(resume_id, res.data.model_dump(mode="json"), "parsed", None, status="needs_review")
            return "needs_review"
        except Exception as exc:  # noqa: BLE001 - surface any failure on the resume itself
            log.exception("Parsing resume %s failed", resume_id)
            return self._set_status(resume_id, "parse_failed", f"{type(exc).__name__}: {exc}"[:500])
        finally:
            with self._lock:
                self._parsing.discard(resume_id)

    def parse_in_background(self, resume_id: int) -> None:
        threading.Thread(target=self.parse, args=(resume_id,), name=f"resume-parse-{resume_id}", daemon=True).start()

    # ---- review, edit, versions -----------------------------------------------------------------

    def approve(self, resume_id: int) -> None:
        with self.ctx.sf.begin() as s:
            r = self._get(s, resume_id)
            if r.status != "needs_review":
                raise ValueError("Only a resume waiting for review can be approved")
            r.status, r.status_detail = "ready", None

    def save_edit(self, resume_id: int, master: dict, note: str | None = None) -> int:
        """Your edit. Validated, stored as a new version, and ready to use (you wrote it)."""
        data = MasterResume.model_validate(master).model_dump(mode="json")
        return self._add_version(resume_id, data, "edited", note, status="ready")

    def restore(self, resume_id: int, version: int) -> int:
        with self.ctx.sf() as s:
            v = s.scalar(select(ResumeVersion).where(ResumeVersion.resume_id == resume_id,
                                                     ResumeVersion.version == version))
            if v is None:
                raise ResumeNotFound(f"version {version}")
            data = v.master_json
        return self._add_version(resume_id, data, "restored", f"Restored version {version}", status="ready")

    def rename(self, resume_id: int, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValueError("Name is required")
        with self.ctx.sf.begin() as s:
            self._get(s, resume_id).name = name[:120]

    def delete(self, resume_id: int) -> None:
        with self.ctx.sf.begin() as s:
            r = self._get(s, resume_id)
            stored = r.stored_file
            s.execute(update(Role).where(Role.resume_id == resume_id).values(resume_id=None))
            s.query(ResumeVersion).filter(ResumeVersion.resume_id == resume_id).delete()
            s.delete(r)
        (self.ctx.paths.resumes / stored).unlink(missing_ok=True)

    # ---- read ----------------------------------------------------------------------------------

    def list(self) -> list[dict]:
        with self.ctx.sf() as s:
            roles: dict[int, list[str]] = {}
            for role in s.scalars(select(Role).order_by(Role.sort_order)):
                if role.resume_id:
                    roles.setdefault(role.resume_id, []).append(role.name)
            return [self._summary(r, roles.get(r.id, [])) for r in s.scalars(select(Resume).order_by(Resume.id))]

    def detail(self, resume_id: int, version: int | None = None) -> dict:
        with self.ctx.sf() as s:
            r = self._get(s, resume_id)
            roles = [x.name for x in s.scalars(select(Role).where(Role.resume_id == resume_id))]
            versions = list(s.scalars(select(ResumeVersion).where(ResumeVersion.resume_id == resume_id)
                                      .order_by(ResumeVersion.version.desc())))
            want = version or r.active_version
            current = next((v for v in versions if v.version == want), None)
            master = current.master_json if current else None
            return {
                **self._summary(r, roles),
                "extracted_text": r.extracted_text,
                "version": current.version if current else None,
                "master": master,
                "unverified": unverified(master, r.extracted_text) if master else [],
                "versions": [{"version": v.version, "source": v.source, "note": v.note, "created_at": v.created_at}
                             for v in versions],
            }

    def ready_resume_for_role(self, role_id: int) -> tuple[dict, tuple[int, int]] | None:
        """(master JSON, (resume id, version)) of the role's approved resume, or None."""
        with self.ctx.sf() as s:
            role = s.get(Role, role_id)
            if not role or not role.resume_id:
                return None
            r = s.get(Resume, role.resume_id)
            if not r or r.status != "ready" or not r.active_version:
                return None
            v = s.scalar(select(ResumeVersion).where(ResumeVersion.resume_id == r.id,
                                                     ResumeVersion.version == r.active_version))
            return (v.master_json, (r.id, v.version)) if v else None

    def master_for_role(self, role_id: int) -> dict | None:
        """The approved master JSON for a role, or None if it has no ready resume."""
        found = self.ready_resume_for_role(role_id)
        return found[0] if found else None

    def file_path(self, resume_id: int):
        with self.ctx.sf() as s:
            r = self._get(s, resume_id)
            return self.ctx.paths.resumes / r.stored_file, r.original_filename, r.file_type

    # ---- helpers -----------------------------------------------------------------------------

    @staticmethod
    def _get(s, resume_id: int) -> Resume:
        r = s.get(Resume, resume_id)
        if r is None:
            raise ResumeNotFound(resume_id)
        return r

    @staticmethod
    def _summary(r: Resume, roles: list[str]) -> dict:
        return {
            "id": r.id, "name": r.name, "original_filename": r.original_filename, "file_type": r.file_type,
            "status": r.status, "status_detail": r.status_detail, "active_version": r.active_version,
            "roles": roles, "created_at": r.created_at, "updated_at": r.updated_at,
        }

    def _set_status(self, resume_id: int, status: str, detail: str | None) -> str:
        with self.ctx.sf.begin() as s:
            r = s.get(Resume, resume_id)
            if r is not None:
                # A failed re-parse keeps an earlier good version usable.
                if status in ("parse_failed", "waiting_for_claude") and r.active_version:
                    prev = s.scalar(select(ResumeVersion.source).where(
                        ResumeVersion.resume_id == resume_id, ResumeVersion.version == r.active_version))
                    r.status = "ready" if prev != "parsed" else "needs_review"
                    r.status_detail = f"Re-reading failed: {detail}"
                    return r.status
                r.status, r.status_detail = status, detail
        return status

    def _add_version(self, resume_id: int, data: dict, source: str, note: str | None, *, status: str) -> int:
        with self.ctx.sf.begin() as s:
            r = self._get(s, resume_id)
            nxt = (s.scalar(select(func.max(ResumeVersion.version)).where(ResumeVersion.resume_id == resume_id)) or 0) + 1
            s.add(ResumeVersion(resume_id=resume_id, version=nxt, master_json=data, source=source, note=note))
            r.active_version, r.status, r.status_detail = nxt, status, None
            return nxt


__all__ = ["ResumeService", "ResumeNotFound", "EMPTY_MASTER", "ValidationError"]
