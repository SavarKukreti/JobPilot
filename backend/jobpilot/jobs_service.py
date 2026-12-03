"""Jobs for Today and the Tracker: queries, status changes, notes, full JD, Paste a job, CSV."""

from __future__ import annotations

import csv
import hashlib
import io
import threading
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Select, asc, desc, func, or_, select

from .models import APPLICATION_STATUSES, Application, Job, Role, Score
from .pipeline.filters import dedupe_key, normalise_url
from .pipeline.node2 import local_day, rank_day

if TYPE_CHECKING:
    from .context import AppContext


class JobNotFound(KeyError):
    pass


class DuplicateJob(ValueError):
    def __init__(self, job_id: int) -> None:
        super().__init__("This job is already in your tracker")
        self.job_id = job_id


@dataclass
class JobFilters:
    status: list[str] | None = None
    role_id: int | None = None
    city: str | None = None
    source: str | None = None
    score_min: int | None = None
    score_max: int | None = None
    date_from: datetime | None = None  # first seen, inclusive
    date_to: datetime | None = None  # first seen, exclusive
    q: str | None = None
    sort: str = "score"  # score | posted | found | company | status
    direction: str = "desc"


SORTS = {
    "score": Job.score,
    "posted": Job.posted_at,
    "found": Job.first_seen_at,
    "company": Job.company,
    "status": Application.status,
}


def _score_dict(sc: Score | None) -> dict | None:
    if sc is None:
        return None
    return {
        "id": sc.id, "score": sc.score, "matched_skills": sc.matched_skills, "missing_skills": sc.missing_skills,
        "fresher_fit": sc.fresher_fit, "location_fit": sc.location_fit, "red_flags": sc.red_flags,
        "reason": sc.reason, "based_on": sc.based_on, "model": sc.model, "prompt_version": sc.prompt_version,
        "created_at": sc.created_at,
    }


def job_dict(j: Job, app: Application | None, sc: Score | None, role_name: str | None) -> dict:
    return {
        "id": j.id, "title": j.title, "company": j.company, "city": j.city, "location": j.location,
        "source": j.source, "url": j.url, "posted_at": j.posted_at, "first_seen_at": j.first_seen_at,
        "salary_min": j.salary_min, "salary_max": j.salary_max, "salary_predicted": j.salary_predicted,
        "role_id": j.role_id, "role": role_name, "experience_note": j.experience_note,
        "score_status": j.score_status or "pending", "score_detail": j.score_detail, "score": j.score,
        "has_full_description": bool(j.full_description), "top_date": j.top_date, "top_rank": j.top_rank,
        "docs_status": j.docs_status or "none", "docs_detail": j.docs_detail,
        "latest_score": _score_dict(sc),
        "application": {
            "status": app.status if app else "New",
            "applied_at": app.applied_at if app else None,
            "replied_at": app.replied_at if app else None,
            "followups_sent": app.followups_sent if app else 0,
            "notes": app.notes if app else "",
        },
    }


class JobsService:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx

    # ---- queries ------------------------------------------------------------------------------

    def _base(self) -> Select:
        return (select(Job, Application, Score, Role.name)
                .join(Application, Application.job_id == Job.id)
                .outerjoin(Score, Score.id == Job.latest_score_id)
                .outerjoin(Role, Role.id == Job.role_id))

    def _filtered(self, f: JobFilters) -> Select:
        q = self._base()
        if f.status:
            q = q.where(Application.status.in_(f.status))
        if f.role_id:
            q = q.where(Job.role_id == f.role_id)
        if f.city:
            q = q.where(Job.city == f.city)
        if f.source:
            q = q.where(Job.source == f.source)
        if f.score_min is not None:
            q = q.where(Job.score >= f.score_min)
        if f.score_max is not None:
            q = q.where(Job.score <= f.score_max)
        if f.date_from:
            q = q.where(Job.first_seen_at >= f.date_from)
        if f.date_to:
            q = q.where(Job.first_seen_at < f.date_to)
        if f.q:
            like = f"%{f.q.strip()}%"
            q = q.where(or_(Job.title.ilike(like), Job.company.ilike(like), Application.notes.ilike(like)))
        col = SORTS.get(f.sort, Job.score)
        order = desc if f.direction == "desc" else asc
        # Unscored jobs sort after scored ones whichever way you sort by score.
        return q.order_by(col.is_(None), order(col), desc(Job.first_seen_at), desc(Job.id))

    def list(self, f: JobFilters, limit: int = 100, offset: int = 0) -> dict:
        with self.ctx.sf() as s:
            q = self._filtered(f)
            total = s.scalar(select(func.count()).select_from(q.order_by(None).subquery()))
            rows = s.execute(q.limit(limit).offset(offset)).all()
            return {"total": total, "items": [job_dict(*r) for r in rows]}

    def get(self, job_id: int) -> dict:
        with self.ctx.sf() as s:
            row = s.execute(self._base().where(Job.id == job_id)).first()
            if row is None:
                raise JobNotFound(job_id)
            j = row[0]
            history = [_score_dict(x) for x in s.scalars(select(Score).where(Score.job_id == job_id)
                                                          .order_by(Score.id.desc()))]
            out = {**job_dict(*row), "description": j.description, "full_description": j.full_description,
                   "search_keyword": j.search_keyword, "score_history": history}
        return {**out, **self.ctx.documents.for_job(job_id)}

    def today(self) -> dict:
        settings = self.ctx.settings.get()
        day, start, end = local_day(self.ctx.now(), settings.general.timezone)
        with self.ctx.sf() as s:
            shown_day = day if s.scalar(select(Job.id).where(Job.top_date == day).limit(1)) else \
                s.scalar(select(func.max(Job.top_date)))
            top = s.execute(self._base().where(Job.top_date == shown_day).order_by(Job.top_rank)).all() \
                if shown_day else []
            added = s.execute(self._base().where(Job.source == "manual", Job.first_seen_at >= start,
                                                 Job.first_seen_at < end).order_by(Job.id.desc())).all()
            counts = dict(s.execute(
                select(func.coalesce(Job.score_status, "pending"), func.count())
                .where(Job.first_seen_at >= start, Job.first_seen_at < end).group_by(Job.score_status)
            ).all())
            waiting_all = s.scalar(select(func.count()).where(Job.score_status == "waiting_for_claude_limit"))
        def with_docs(r):
            return {**job_dict(*r), **self.ctx.documents.for_job(r[0].id)}

        return {
            "date": day, "shown_date": shown_day, "top_n": settings.general.top_n,
            "top": [with_docs(r) for r in top], "added_by_you": [with_docs(r) for r in added],
            "found_today": sum(counts.values()), "status_counts": counts, "waiting_for_claude_limit": waiting_all,
        }

    # ---- changes ------------------------------------------------------------------------------

    def _app(self, s, job_id: int) -> Application:
        if s.get(Job, job_id) is None:
            raise JobNotFound(job_id)
        app = s.get(Application, job_id)
        if app is None:
            app = Application(job_id=job_id, status="New", notes="", followups_sent=0)
            s.add(app)
        return app

    def set_status(self, job_id: int, status: str) -> dict:
        if status not in APPLICATION_STATUSES:
            raise ValueError(f"Unknown status: {status}")
        now = self.ctx.now()
        with self.ctx.sf.begin() as s:
            app = self._app(s, job_id)
            app.status = status
            if status in ("Applied", "Followed up", "Replied", "Interview", "Offer", "Rejected", "Ghosted") and not app.applied_at:
                app.applied_at = now
            if status == "Replied" and not app.replied_at:
                app.replied_at = now
            if status == "New":
                app.applied_at = app.replied_at = None
        return self.get(job_id)

    def mark_replied(self, job_id: int) -> dict:
        return self.set_status(job_id, "Replied")

    def set_notes(self, job_id: int, notes: str) -> dict:
        with self.ctx.sf.begin() as s:
            self._app(s, job_id).notes = notes
        return self.get(job_id)

    def set_full_description(self, job_id: int, text: str | None) -> dict:
        with self.ctx.sf.begin() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise JobNotFound(job_id)
            job.full_description = (text or "").strip() or None
        return self.get(job_id)

    def rescore_in_background(self, job_id: int) -> None:
        with self.ctx.sf.begin() as s:
            job = s.get(Job, job_id)
            if job is None:
                raise JobNotFound(job_id)
            job.score_status, job.score_detail = "pending", None

        def work():
            self.ctx.scorer.score([job_id], run_id=None)
            settings = self.ctx.settings.get()
            day, start, end = local_day(self.ctx.now(), settings.general.timezone)
            with self.ctx.sf() as s:
                j = s.get(Job, job_id)
                today = j is not None and start <= j.first_seen_at < end
            if today and not self.ctx.runs.busy:
                rank_day(self.ctx, self.ctx.now(), settings)

        threading.Thread(target=work, name=f"rescore-{job_id}", daemon=True).start()

    def add_manual(self, *, url: str, title: str, company: str, city: str, role_id: int, description: str) -> int:
        """Paste a job: you found it yourself (for example on LinkedIn or Indeed). JobPilot never
        opens the link; it scores the text you pasted."""
        url = normalise_url(url)
        key = dedupe_key(title, company, city)
        now = self.ctx.now()
        with self.ctx.sf.begin() as s:
            if s.get(Role, role_id) is None:
                raise ValueError("Pick one of your roles")
            existing = s.scalar(select(Job.id).where(or_(Job.url == url, Job.dedupe_key == key)).limit(1))
            if existing is not None:
                raise DuplicateJob(existing)
            job = Job(
                source="manual", source_id=hashlib.sha256(url.encode()).hexdigest()[:24], url=url,
                title=title.strip()[:300], company=company.strip()[:300], location=city, city=city,
                posted_at=now, description=description[:600], full_description=description,
                dedupe_key=key[:400], role_id=role_id, experience_note="added by you",
                status="New", score_status="pending", first_seen_at=now,
            )
            s.add(job)
            s.flush()
            s.add(Application(job_id=job.id, status="New", notes="", followups_sent=0))
            job_id = job.id
        self.rescore_in_background(job_id)
        return job_id

    # ---- CSV ----------------------------------------------------------------------------------------

    CSV_COLUMNS = [
        "id", "title", "company", "city", "location", "source", "role", "score", "score_based_on",
        "fresher_fit", "location_fit", "matched_skills", "missing_skills", "red_flags", "reason", "status",
        "applied_at", "replied_at", "followups_sent", "notes", "posted_at", "first_seen_at", "url",
    ]

    def csv(self, f: JobFilters) -> str:
        with self.ctx.sf() as s:
            rows = s.execute(self._filtered(f)).all()
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(self.CSV_COLUMNS)
        for j, app, sc, role in rows:
            w.writerow([_cell(v) for v in [
                j.id, j.title, j.company, j.city, j.location, j.source, role, j.score,
                sc.based_on if sc else "", sc.fresher_fit if sc else "", sc.location_fit if sc else "",
                "; ".join(sc.matched_skills) if sc else "", "; ".join(sc.missing_skills) if sc else "",
                "; ".join(sc.red_flags) if sc else "", sc.reason if sc else "", app.status,
                app.applied_at, app.replied_at, app.followups_sent, app.notes, j.posted_at, j.first_seen_at, j.url,
            ]])
        return buf.getvalue()


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.isoformat()
    text = str(v)
    # Stop spreadsheet apps from running a cell as a formula (CSV injection).
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        text = "'" + text
    return text
