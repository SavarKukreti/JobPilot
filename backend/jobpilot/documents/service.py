"""Nodes 3 and 4: tailored resume (tailor -> code check -> verification call -> DOCX/PDF) and
recruiter messages (LinkedIn note + email). Drafts only; nothing is ever sent.

Usage limit (hard rule 2f): ClaudeUsageLimit propagates to the caller, which stops AI work for
the run; this job is marked "waiting_for_claude_limit" first.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select

from ..claude.cli import ClaudeUsageLimit
from ..models import Document, Job, Message
from ..prompts import render
from ..resume_schema import MasterResume
from .render import PdfError, convert_pdf, find_soffice, render_docx, safe_filename, soffice_version
from .truth import check, line_paths, lock_identity, merge_flags, numbers, value_at

if TYPE_CHECKING:
    from ..context import AppContext

log = logging.getLogger(__name__)


class DownloadBlocked(Exception):
    pass


class DocumentNotFound(KeyError):
    pass


# ---- reply schemas -------------------------------------------------------------------------

class VerifyItem(BaseModel):
    path: str
    text: str = ""
    supported: bool
    source: str | None = None
    issue: str | None = None


def verify_schema(required: set[str]):
    class VerifyOut(BaseModel):
        items: list[VerifyItem]

        @model_validator(mode="after")
        def covers_every_line(self):
            missing = required - {i.path for i in self.items}
            if missing:
                raise ValueError(f"these lines were not checked: {sorted(missing)[:12]}")
            return self

    return VerifyOut


CLICHES = [
    "i am writing to express", "i am writing to apply", "passionate", "hard-working", "hardworking", "team player",
    "great fit", "perfect fit", "perfect candidate", "go-getter", "synergy", "esteemed organization",
    "esteemed organisation", "to whom it may concern", "i believe i would be", "dynamic individual",
    "self-motivated", "quick learner",
]


def messages_schema(allowed_numbers: set[str]):
    class MessagesOut(BaseModel):
        linkedin_note: str = Field(min_length=20)
        email_subject: str = Field(min_length=5, max_length=120)
        email_body: str = Field(min_length=40)

        @field_validator("linkedin_note")
        @classmethod
        def note_len(cls, v: str) -> str:
            if len(v) > 300:
                raise ValueError(f"linkedin_note is {len(v)} characters; the limit is 300")
            return v.strip()

        @field_validator("email_body")
        @classmethod
        def body_len(cls, v: str) -> str:
            words = len(v.split())
            if words > 120:
                raise ValueError(f"email_body is {words} words; the limit is 120")
            return v.strip()

        @model_validator(mode="after")
        def rules(self):
            text = f"{self.linkedin_note}\n{self.email_subject}\n{self.email_body}"
            low = text.lower()
            used = [c for c in CLICHES if c in low]
            if used:
                raise ValueError(f"remove these cliches: {used}")
            if re.search(r"\[[^\]]{1,40}\]|\{\{|<[A-Za-z ]{2,30}>", text):
                raise ValueError("remove placeholders such as [Name]")
            extra = numbers(text) - allowed_numbers
            if extra:
                raise ValueError(f"numbers not in the resume or the job ad: {sorted(extra)}")
            return self

    return MessagesOut


# ---- service ------------------------------------------------------------------------------------

def job_block(job: Job) -> str:
    text = (job.full_description or "").strip() or job.description or ""
    return "\n".join([
        f"title: {job.title}", f"company: {job.company or 'not given'}", f"location: {job.location or job.city}",
        f"description ({'full' if job.full_description else 'short snippet only'}): {text}",
    ])


class DocumentService:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx
        self._busy: set[int] = set()
        self._lock = threading.Lock()

    # ---- prepare ---------------------------------------------------------------------------------

    def _set_job(self, job_id: int, status: str, detail: str | None) -> None:
        with self.ctx.sf.begin() as s:
            j = s.get(Job, job_id)
            if j:
                j.docs_status, j.docs_detail = status, detail

    def prepare(self, job_id: int, run_id: int | None = None) -> str:
        """Tailor, check, verify, render, then write messages. Returns the job's docs_status.
        Raises ClaudeUsageLimit after marking the job as waiting."""
        with self._lock:
            if job_id in self._busy:
                return "preparing"
            self._busy.add(job_id)
        try:
            return self._prepare(job_id, run_id)
        except ClaudeUsageLimit:
            self._set_job(job_id, "waiting_for_claude_limit",
                          "Claude usage limit reached. Prepared at the next run, or press Retry once it resets.")
            raise
        finally:
            with self._lock:
                self._busy.discard(job_id)

    def _prepare(self, job_id: int, run_id: int | None) -> str:
        with self.ctx.sf() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise DocumentNotFound(job_id)
        found = self.ctx.resumes.ready_resume_for_role(job.role_id) if job.role_id else None
        if not found:
            self._set_job(job_id, "needs_review", "This job's role has no approved resume. Link one in Settings, Roles.")
            return "needs_review"
        master, (resume_id, resume_version) = found
        settings = self.ctx.settings.get()
        self._set_job(job_id, "preparing", None)
        client = self.ctx.claude_client()
        jb = job_block(job)
        master_json = json.dumps(master, ensure_ascii=False, indent=1)
        problems: list[str] = []

        with self.ctx.sf.begin() as s:
            doc = Document(job_id=job_id, run_id=run_id, resume_id=resume_id, resume_version=resume_version,
                           status="tailoring", master_json=master, flags=[],
                           tailor_model=settings.claude.models.tailor, verify_model=settings.claude.models.verify)
            s.add(doc)
            s.flush()
            doc_id = doc.id

        # 1. Tailor.
        try:
            res = client.call_json(node="tailor", model=settings.claude.models.tailor, run_id=run_id, schema=MasterResume,
                                   prompt=render("tailor_resume", self.ctx.prompts.active("tailor_resume").content,
                                                 {"master_resume": master_json, "job": jb}))
        except ClaudeUsageLimit:
            self._update_doc(doc_id, status="waiting_for_claude_limit", status_detail="Claude usage limit reached")
            raise
        if not res.ok:
            self._update_doc(doc_id, status="failed", status_detail=f"Tailoring failed twice: {res.error}")
            problems.append("Tailored resume could not be made")
        else:
            tailored = lock_identity(master, res.data.model_dump(mode="json"))
            code_flags = check(master, tailored)
            # 2. Verification call: every line mapped back to the master.
            required = set(line_paths(tailored))
            try:
                vres = client.call_json(
                    node="verify", model=settings.claude.models.verify, run_id=run_id, schema=verify_schema(required),
                    prompt=render("verify_resume", self.ctx.prompts.active("verify_resume").content,
                                  {"master_resume": master_json, "tailored_resume": self._lines_block(tailored, required)}))
            except ClaudeUsageLimit:
                self._update_doc(doc_id, status="waiting_for_claude_limit", tailored_json=tailored,
                                 status_detail="Claude usage limit reached before the truth check")
                raise
            if vres.ok:
                items = [i.model_dump() for i in vres.data.items]
                ai_flags = [{"path": i["path"], "text": i["text"] or str(value_at(tailored, i["path"]) or ""),
                             "issue": i["issue"] or "Not found in your master resume", "source": "verify", "resolved": None}
                            for i in items if not i["supported"]]
            else:
                # Fail closed: nothing is trusted that was not verified.
                items = None
                ai_flags = [{"path": p, "text": str(value_at(tailored, p) or ""), "resolved": None, "source": "verify",
                             "issue": "The truth check could not run, so check this line yourself"} for p in sorted(required)]
            flags = merge_flags(code_flags, ai_flags)
            self._update_doc(doc_id, tailored_json=tailored, verification=items, flags=flags,
                             status="needs_approval" if flags else "ready")
            if not flags:
                self._render(doc_id)

        # 3. Messages (independent of the resume result).
        if not self._messages(job, master, run_id):
            problems.append("Messages could not be written")
        status = "needs_review" if problems else "done"
        self._set_job(job_id, status, "; ".join(problems) or None)
        return status

    @staticmethod
    def _lines_block(tailored: dict, required: set[str]) -> str:
        lines = "\n".join(f"{p}: {value_at(tailored, p)}" for p in line_paths(tailored) if p in required)
        return f"{json.dumps(tailored, ensure_ascii=False, indent=1)}\n\nLines to check:\n{lines}"

    def _messages(self, job: Job, master: dict, run_id: int | None) -> bool:
        settings = self.ctx.settings.get()
        allowed = numbers(json.dumps(master)) | numbers(job_block(job))
        res = self.ctx.claude_client().call_json(
            node="messages", model=settings.claude.models.messages, run_id=run_id, schema=messages_schema(allowed),
            prompt=render("recruiter_messages", self.ctx.prompts.active("recruiter_messages").content,
                          {"master_resume": json.dumps(master, ensure_ascii=False, indent=1), "job": job_block(job)}))
        if not res.ok:
            return False
        with self.ctx.sf.begin() as s:
            s.add(Message(job_id=job.id, run_id=run_id, kind="linkedin", body=res.data.linkedin_note,
                          model=settings.claude.models.messages))
            s.add(Message(job_id=job.id, run_id=run_id, kind="email", subject=res.data.email_subject,
                          body=res.data.email_body, model=settings.claude.models.messages))
        return True

    def prepare_in_background(self, job_id: int) -> None:
        self._set_job(job_id, "preparing", None)

        def work():
            try:
                self.prepare(job_id)
            except ClaudeUsageLimit:
                pass  # job already marked waiting
            except Exception:  # noqa: BLE001
                log.exception("Preparing documents for job %s failed", job_id)
                self._set_job(job_id, "needs_review", "Something went wrong while preparing. Try again.")

        threading.Thread(target=work, name=f"docs-{job_id}", daemon=True).start()

    # ---- review --------------------------------------------------------------------------------------

    def approve(self, doc_id: int, paths: list[str] | None) -> None:
        """Approve flagged lines as written (all of them when paths is None)."""
        with self.ctx.sf.begin() as s:
            doc = self._get(s, doc_id)
            if doc.tailored_json is None:
                raise ValueError("There is no tailored resume to approve")
            doc.flags = [{**f, "resolved": f["resolved"] or ("approved" if paths is None or f["path"] in paths else None)}
                         for f in doc.flags]
            unresolved = any(not f["resolved"] for f in doc.flags)
            doc.status = "needs_approval" if unresolved else "ready"
        if not unresolved:
            self._render(doc_id)

    def save_tailored(self, doc_id: int, tailored: dict) -> None:
        """Your edit. A flagged line you changed or removed counts as resolved (you wrote it)."""
        with self.ctx.sf() as s:
            doc = self._get(s, doc_id)
            master, old, flags = doc.master_json or {}, doc.tailored_json or {}, doc.flags
        new = lock_identity(master, MasterResume.model_validate(tailored).model_dump(mode="json"))
        out = []
        for f in flags:
            if not f["resolved"] and value_at(new, f["path"]) != value_at(old, f["path"]):
                f = {**f, "resolved": "edited"}
            out.append(f)
        unresolved = any(not f["resolved"] for f in out)
        self._update_doc(doc_id, tailored_json=new, flags=out, status="needs_approval" if unresolved else "ready")
        if not unresolved:
            self._render(doc_id)

    # ---- files -----------------------------------------------------------------------------------------

    def _render(self, doc_id: int) -> None:
        with self.ctx.sf() as s:
            doc = self._get(s, doc_id)
            job = s.get(Job, doc.job_id)
            tailored = doc.tailored_json
        name = safe_filename((tailored or {}).get("name") or "Resume", job.company or job.title)
        folder = self.ctx.paths.documents / str(job.id) / str(doc_id)
        docx_path = render_docx(tailored, folder / f"{name}.docx")
        pdf_name, pdf_error = None, None
        soffice = find_soffice(self.ctx.settings.get().documents.soffice_path)
        if not soffice:
            pdf_error = "LibreOffice is not installed. Install it (brew install --cask libreoffice), then press Make PDF."
        else:
            try:
                pdf_name = convert_pdf(soffice, docx_path, self.ctx.paths.root / "libreoffice-profile").name
            except PdfError as exc:
                pdf_error = str(exc)
        self._update_doc(doc_id, docx_file=docx_path.name, pdf_file=pdf_name, pdf_error=pdf_error)

    def remake_pdf(self, doc_id: int) -> None:
        with self.ctx.sf() as s:
            if self._get(s, doc_id).status != "ready":
                raise DownloadBlocked("Approve or edit the flagged lines first")
        self._render(doc_id)

    def file_for(self, doc_id: int, kind: str) -> Path:
        with self.ctx.sf() as s:
            doc = self._get(s, doc_id)
            if doc.status != "ready" or any(not f["resolved"] for f in doc.flags):
                raise DownloadBlocked("Download is blocked until you approve or edit every flagged line")
            name = doc.docx_file if kind == "docx" else doc.pdf_file
            if not name:
                raise DownloadBlocked(doc.pdf_error or "The file is not ready")
            return self.ctx.paths.documents / str(doc.job_id) / str(doc.id) / name

    def libreoffice(self) -> dict:
        soffice = find_soffice(self.ctx.settings.get().documents.soffice_path)
        return {"found": bool(soffice), "path": soffice,
                "version": soffice_version(soffice, self.ctx.paths.root / "libreoffice-profile") if soffice else None}

    # ---- read ------------------------------------------------------------------------------------------

    def for_job(self, job_id: int) -> dict:
        with self.ctx.sf() as s:
            doc = s.scalar(select(Document).where(Document.job_id == job_id).order_by(Document.id.desc()).limit(1))
            msgs = {}
            for m in s.scalars(select(Message).where(Message.job_id == job_id, Message.kind.in_(["linkedin", "email"]))
                               .order_by(Message.id.desc())):
                msgs.setdefault(m.kind, m)
            return {
                "document": self._doc_dict(doc) if doc else None,
                "messages": {k: {"id": m.id, "kind": m.kind, "subject": m.subject, "body": m.body,
                                 "copied_at": m.copied_at, "created_at": m.created_at} for k, m in msgs.items()},
            }

    def document(self, doc_id: int, full: bool = True) -> dict:
        with self.ctx.sf() as s:
            return self._doc_dict(self._get(s, doc_id), full=full)

    def mark_copied(self, message_id: int) -> None:
        with self.ctx.sf.begin() as s:
            m = s.get(Message, message_id)
            if m is None:
                raise DocumentNotFound(message_id)
            m.copied_at = m.copied_at or self.ctx.now()

    @staticmethod
    def _doc_dict(d: Document, full: bool = False) -> dict:
        out = {
            "id": d.id, "job_id": d.job_id, "status": d.status, "status_detail": d.status_detail,
            "flags": d.flags, "unresolved": sum(1 for f in d.flags if not f["resolved"]),
            "has_docx": bool(d.docx_file) and d.status == "ready", "has_pdf": bool(d.pdf_file) and d.status == "ready",
            "pdf_error": d.pdf_error, "resume_id": d.resume_id, "resume_version": d.resume_version,
            "created_at": d.created_at, "updated_at": d.updated_at,
        }
        if full:
            out.update({"master": d.master_json, "tailored": d.tailored_json})
        return out

    @staticmethod
    def _get(s, doc_id: int) -> Document:
        d = s.get(Document, doc_id)
        if d is None:
            raise DocumentNotFound(doc_id)
        return d

    def _update_doc(self, doc_id: int, **values) -> None:
        with self.ctx.sf.begin() as s:
            d = s.get(Document, doc_id)
            for k, v in values.items():
                setattr(d, k, v)
