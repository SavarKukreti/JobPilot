"""Node 5 - Follow-ups. Drafts only; you send them yourself and click "Sent".

Due when all of these hold (days and max from Settings, Follow-ups):
  * status is Applied or Followed up (not Replied, Interview, Offer, Rejected, Ghosted, Skipped)
  * no reply marked
  * fewer follow-ups sent than the maximum
  * at least `days` days since you applied (or since your last follow-up)
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select

from .claude.cli import ClaudeUsageLimit
from .documents.service import CLICHES
from .models import Application, Job, Message
from .prompts import render
from .settings_schema import FollowupSettings

if TYPE_CHECKING:
    from .context import AppContext

FOLLOWING = ("Applied", "Followed up")


def due_at(app: Application, cfg: FollowupSettings) -> datetime | None:
    """When the next follow-up becomes due, or None if none is due ever."""
    if app.status not in FOLLOWING or app.replied_at is not None or app.applied_at is None:
        return None
    if app.followups_sent >= cfg.max_followups:
        return None
    since = app.last_followup_at or app.applied_at
    return since + timedelta(days=cfg.days)


def is_due(app: Application, cfg: FollowupSettings, now: datetime) -> bool:
    at = due_at(app, cfg)
    return at is not None and at <= now


def applied_on(app: Application, tz: str) -> str:
    """The date you applied, as written in the follow-up (e.g. 28 November 2026)."""
    d = app.applied_at.astimezone(ZoneInfo(tz))
    return f"{d.day} {d.strftime('%B %Y')}"


def followup_schema(title: str, applied: str):
    class FollowupOut(BaseModel):
        subject: str = Field(min_length=5, max_length=150)
        body: str = Field(min_length=30)

        @field_validator("body")
        @classmethod
        def max_80_words(cls, v: str) -> str:
            n = len(v.split())
            if n > 80:
                raise ValueError(f"body is {n} words; the limit is 80")
            return v.strip()

        @model_validator(mode="after")
        def rules(self):
            text = f"{self.subject}\n{self.body}"
            low = text.lower()
            title_words = [w for w in re.findall(r"[a-z0-9+#]+", title.lower()) if len(w) > 2]
            if title_words and sum(w in low for w in title_words) < max(1, len(title_words) // 2):
                raise ValueError(f"name the role ({title})")
            day, month = applied.split(" ")[0], applied.split(" ")[1].lower()
            if not (re.search(rf"\b{day}\b", text) and month[:3] in low):
                raise ValueError(f"say the date the candidate applied ({applied})")
            used = [c for c in CLICHES if c in low]
            if used:
                raise ValueError(f"remove these cliches: {used}")
            if re.search(r"\[[^\]]{1,40}\]|\{\{", text):
                raise ValueError("remove placeholders such as [Name]")
            return self

    return FollowupOut


@dataclass
class FollowupResult:
    due: int = 0
    drafted: int = 0
    failed: int = 0
    stopped: str | None = None

    def as_stats(self) -> dict:
        return vars(self).copy()


class FollowupService:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx

    def _draft_for(self, s, app: Application) -> Message | None:
        since = app.last_followup_at or app.applied_at
        return s.scalar(select(Message).where(
            Message.job_id == app.job_id, Message.kind == "followup", Message.sent_at.is_(None),
            Message.created_at >= since).order_by(Message.id.desc()).limit(1))

    def overview(self) -> dict:
        settings = self.ctx.settings.get()
        cfg, tz, now = settings.followups, settings.general.timezone, self.ctx.now()
        due, upcoming = [], []
        with self.ctx.sf() as s:
            rows = s.execute(select(Job, Application).join(Application, Application.job_id == Job.id)
                             .where(Application.status.in_(FOLLOWING))).all()
            for job, app in rows:
                at = due_at(app, cfg)
                if at is None:
                    continue
                draft = self._draft_for(s, app)
                item = {
                    "job_id": job.id, "title": job.title, "company": job.company, "city": job.city, "url": job.url,
                    "status": app.status, "applied_at": app.applied_at, "applied_on": applied_on(app, tz),
                    "followups_sent": app.followups_sent, "last_followup_at": app.last_followup_at, "due_at": at,
                    "days_since": (now - (app.last_followup_at or app.applied_at)).days,
                    "draft": {"id": draft.id, "subject": draft.subject, "body": draft.body, "copied_at": draft.copied_at,
                              "created_at": draft.created_at} if draft else None,
                }
                (due if at <= now else upcoming).append(item)
        due.sort(key=lambda x: x["due_at"])
        upcoming.sort(key=lambda x: x["due_at"])
        return {"due": due, "upcoming": upcoming, "days": cfg.days, "max_followups": cfg.max_followups}

    def draft(self, job_id: int, run_id: int | None = None) -> bool:
        """Write a follow-up draft for one job. Raises ClaudeUsageLimit; returns False if invalid twice."""
        settings = self.ctx.settings.get()
        with self.ctx.sf() as s:
            job = s.get(Job, job_id)
            app = s.get(Application, job_id)
            if job is None or app is None or app.applied_at is None:
                raise KeyError(job_id)
        found = self.ctx.resumes.ready_resume_for_role(job.role_id) if job.role_id else None
        name = (found[0].get("name") if found else "") or ""
        applied = applied_on(app, settings.general.timezone)
        job_text = "\n".join([f"title: {job.title}", f"company: {job.company or 'not given'}", f"link: {job.url}"])
        res = self.ctx.claude_client().call_json(
            node="followup", model=settings.claude.models.followup, run_id=run_id,
            schema=followup_schema(job.title, applied),
            prompt=render("followup", self.ctx.prompts.active("followup").content,
                          {"candidate_name": name or "the candidate", "applied_date": applied, "job": job_text}))
        if not res.ok:
            return False
        with self.ctx.sf.begin() as s:
            s.add(Message(job_id=job_id, run_id=run_id, kind="followup", subject=res.data.subject,
                          body=res.data.body, model=settings.claude.models.followup, created_at=self.ctx.now()))
        return True

    def draft_due(self, run_id: int | None) -> FollowupResult:
        """Run step: draft a follow-up for every due application that has no current draft."""
        settings = self.ctx.settings.get()
        out = FollowupResult()
        now = self.ctx.now()
        with self.ctx.sf() as s:
            todo = []
            for app in s.scalars(select(Application).where(Application.status.in_(FOLLOWING))):
                if is_due(app, settings.followups, now):
                    out.due += 1
                    if self._draft_for(s, app) is None:
                        todo.append(app.job_id)
        for job_id in todo:
            try:
                if self.draft(job_id, run_id):
                    out.drafted += 1
                else:
                    out.failed += 1
            except ClaudeUsageLimit as exc:
                out.stopped = f"Claude usage limit reached while drafting follow-ups: {exc}"
                break
        return out

    def mark_sent(self, job_id: int) -> None:
        """You sent the follow-up yourself. Records it; JobPilot sends nothing."""
        now = self.ctx.now()
        with self.ctx.sf.begin() as s:
            app = s.get(Application, job_id)
            if app is None or app.status not in FOLLOWING:
                raise ValueError("This job is not waiting for a follow-up")
            draft = self._draft_for(s, app)
            if draft is not None:
                draft.sent_at = now
            app.followups_sent += 1
            app.last_followup_at = now
            app.status = "Followed up"
