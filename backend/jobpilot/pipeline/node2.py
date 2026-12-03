"""Node 2 - Score (AI): score jobs in batches of up to 10 per call against the master resume
linked to each job's role, then rank them and pick the day's top N.

Rules that apply here:
* hard rule 2f: a usage limit stops all AI work for this run; every job not yet scored is
  marked "waiting_for_claude_limit" and picked up by the next run or by Retry. Never retried.
* hard rule 2g: up to 10 jobs per call (Settings, batch size).
* hard rule 6: job text goes inside an untrusted-data block (done by the prompt renderer).
* hard rule 7: the reply is validated; invalid -> one retry -> "needs_review". One bad batch
  never stops the others.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import or_, select, update

from ..claude.cli import ClaudeUsageLimit
from ..models import Application, Job, Role, Score
from ..prompts import render
from ..settings_schema import AppSettings

if TYPE_CHECKING:
    from ..context import AppContext

log = logging.getLogger(__name__)

SCORABLE = ("pending", "waiting_for_claude_limit", "no_resume")


# ---- reply schema ---------------------------------------------------------------------------

class JobScoreOut(BaseModel):
    job_id: str
    score: int
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    fresher_fit: Literal["yes", "unclear", "no"]
    location_fit: Literal["yes", "unclear", "no"]
    red_flags: list[str] = Field(default_factory=list)
    reason: str

    @field_validator("score")
    @classmethod
    def in_range(cls, v: int) -> int:
        if not 0 <= v <= 100:
            raise ValueError("score must be 0-100")
        return v

    @field_validator("reason")
    @classmethod
    def max_25_words(cls, v: str) -> str:
        words = v.split()
        return " ".join(words[:25])

    @field_validator("matched_skills", "missing_skills", "red_flags", mode="before")
    @classmethod
    def none_list(cls, v):
        return [] if v is None else v


class ScoreBatchOut(BaseModel):
    scores: list[JobScoreOut]


def batch_schema(expected: set[str]) -> type[ScoreBatchOut]:
    """Schema that also checks the reply covers exactly the jobs that were sent."""

    class Batch(ScoreBatchOut):
        @model_validator(mode="after")
        def all_jobs_once(self):
            ids = [s.job_id for s in self.scores]
            if len(ids) != len(set(ids)):
                raise ValueError("a job_id appears twice")
            if set(ids) != expected:
                missing, extra = sorted(expected - set(ids)), sorted(set(ids) - expected)
                raise ValueError(f"job_ids do not match: missing {missing}, unknown {extra}")
            return self

    return Batch


# ---- red flags the text itself shows (a backstop, not a replacement for scoring) --------------

RED_FLAG_PATTERNS: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\b(registration|training|joining|processing|security|application)\s+(fee|fees|charge|charges|deposit)\b", re.I),
     "Mentions a fee or deposit"),
    (re.compile(r"\bunpaid\b", re.I), "Says unpaid"),
    (re.compile(r"\b(service\s+)?bond\b|\bservice agreement\b", re.I), "Mentions a bond or service agreement"),
    (re.compile(r"\bpenalty\b", re.I), "Mentions a penalty"),
]


def text_red_flags(text: str) -> list[str]:
    return [label for pat, label in RED_FLAG_PATTERNS if pat.search(text)]


# ---- prompt pieces --------------------------------------------------------------------------------

def job_text(job: Job) -> tuple[str, str]:
    """(text, based_on). The pasted full description wins over the source snippet."""
    if job.full_description and job.full_description.strip():
        return job.full_description.strip(), "full_description"
    return job.description or "", "snippet"


def format_job(label: str, job: Job) -> str:
    text, based_on = job_text(job)
    salary = ""
    if job.salary_min or job.salary_max:
        salary = f"{int(job.salary_min or job.salary_max):,} - {int(job.salary_max or job.salary_min):,} INR a year"
        if job.salary_predicted:
            salary += " (estimate)"
    lines = [
        f"job_id: {label}",
        f"title: {job.title}",
        f"company: {job.company or 'not given'}",
        f"location: {job.location or job.city}",
        f"salary: {salary or 'not given'}",
        f"text shown: {'FULL DESCRIPTION' if based_on == 'full_description' else 'SHORT SNIPPET ONLY'}",
        f"text: {text}",
    ]
    return "\n".join(lines)


# ---- scoring ---------------------------------------------------------------------------------------

@dataclass
class ScoringResult:
    scored: int = 0
    needs_review: int = 0
    waiting_for_claude_limit: int = 0
    no_resume: int = 0
    calls: int = 0
    stopped: str | None = None
    errors: list[str] = field(default_factory=list)

    def as_stats(self) -> dict:
        return {k: getattr(self, k) for k in
                ("scored", "needs_review", "waiting_for_claude_limit", "no_resume", "calls", "stopped")}


class Scorer:
    """Scores jobs. Thread-safe: a job being scored is never picked up twice at once."""

    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx
        self._busy: set[int] = set()
        self._lock = threading.Lock()

    def pending_ids(self) -> list[int]:
        with self.ctx.sf() as s:
            return list(s.scalars(select(Job.id).where(or_(Job.score_status.is_(None), Job.score_status.in_(SCORABLE)))
                                  .order_by(Job.id)))

    def _set(self, ids: list[int], status: str, detail: str | None) -> None:
        if ids:
            with self.ctx.sf.begin() as s:
                s.execute(update(Job).where(Job.id.in_(ids)).values(score_status=status, score_detail=detail))

    def score(self, job_ids: list[int], *, run_id: int | None, settings: AppSettings | None = None) -> ScoringResult:
        settings = settings or self.ctx.settings.get()
        result = ScoringResult()
        with self._lock:
            ids = [i for i in job_ids if i not in self._busy]
            self._busy.update(ids)
        try:
            self._score(ids, run_id, settings, result)
        finally:
            with self._lock:
                self._busy.difference_update(ids)
        return result

    def _score(self, ids: list[int], run_id: int | None, settings: AppSettings, result: ScoringResult) -> None:
        if not ids:
            return
        with self.ctx.sf() as s:
            jobs = list(s.scalars(select(Job).where(Job.id.in_(ids)).order_by(Job.id)))
            roles = {r.id: r for r in s.scalars(select(Role))}
        self._set([j.id for j in jobs], "scoring", None)

        # Group by role: one prompt carries one resume.
        groups: dict[int | None, list[Job]] = {}
        for j in jobs:
            groups.setdefault(j.role_id, []).append(j)

        template = self.ctx.prompts.active("score_jobs")
        client = self.ctx.claude_client()
        model = settings.claude.models.score
        cities = ", ".join(settings.search.cities)
        size = settings.general.batch_size

        batches: list[tuple[Role, dict, tuple[int | None, int | None], list[Job]]] = []
        for role_id, group in groups.items():
            role = roles.get(role_id) if role_id else None
            resume = self.ctx.resumes.ready_resume_for_role(role_id) if role_id else None
            if role is None or resume is None:
                detail = ("This job has no role." if role is None else
                          f"Role “{role.name}” has no approved resume. Link one in Settings, Roles.")
                self._set([j.id for j in group], "no_resume", detail)
                result.no_resume += len(group)
                continue
            master, resume_ref = resume
            for i in range(0, len(group), size):
                batches.append((role, master, resume_ref, group[i:i + size]))

        for n, (role, master, resume_ref, batch) in enumerate(batches):
            labels = {f"J{k + 1}": job for k, job in enumerate(batch)}
            prompt = render("score_jobs", template.content, {
                "role": role.name,
                "cities": cities,
                "resume": json.dumps(master, ensure_ascii=False, indent=1),
                "jobs": "\n\n".join(format_job(lbl, job) for lbl, job in labels.items()),
            })
            try:
                res = client.call_json(node="score", model=model, prompt=prompt,
                                       schema=batch_schema(set(labels)), run_id=run_id)
            except ClaudeUsageLimit as exc:
                result.calls += 1
                rest = [j.id for _, _, _, b in batches[n:] for j in b]
                self._set(rest, "waiting_for_claude_limit",
                          "Claude usage limit reached. Scored at the next run, or press Retry once the limit resets.")
                result.waiting_for_claude_limit += len(rest)
                result.stopped = f"Claude usage limit reached: {exc}"
                log.warning("Scoring stopped at usage limit; %s jobs waiting", len(rest))
                return
            result.calls += res.attempts
            if not res.ok:
                self._set([j.id for j in batch], "needs_review", f"Claude's reply could not be used twice: {res.error}")
                result.needs_review += len(batch)
                result.errors.append(f"Scoring {len(batch)} {role.name} jobs: {res.error}")
                continue
            self._save(res.data.scores, labels, model, template.version, resume_ref, run_id)
            result.scored += len(batch)

    def _save(self, scores: list[JobScoreOut], labels: dict[str, Job], model: str, prompt_version: int,
              resume_ref: tuple[int | None, int | None], run_id: int | None) -> None:
        with self.ctx.sf.begin() as s:
            for sc in scores:
                job = s.get(Job, labels[sc.job_id].id)
                text, based_on = job_text(job)
                flags = list(sc.red_flags)
                for extra in text_red_flags(f"{job.title} {text}"):
                    if not any(extra.split()[-1].lower() in f.lower() for f in flags):
                        flags.append(f"{extra} (found by JobPilot's text check)")
                row = Score(
                    job_id=job.id, run_id=run_id, score=sc.score, matched_skills=sc.matched_skills,
                    missing_skills=sc.missing_skills, fresher_fit=sc.fresher_fit, location_fit=sc.location_fit,
                    red_flags=flags, reason=sc.reason, based_on=based_on, model=model,
                    prompt_version=prompt_version, resume_id=resume_ref[0], resume_version=resume_ref[1],
                )
                s.add(row)
                s.flush()
                job.score, job.latest_score_id, job.score_status, job.score_detail = sc.score, row.id, "scored", None


# ---- ranking -----------------------------------------------------------------------------------------

def local_day(now: datetime, tz: str) -> tuple[str, datetime, datetime]:
    """(YYYY-MM-DD, start, end) of `now`'s calendar day in your time zone, as UTC datetimes."""
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return local.strftime("%Y-%m-%d"), start.astimezone(ZoneInfo("UTC")), (start + timedelta(days=1)).astimezone(ZoneInfo("UTC"))


def rank_day(ctx: "AppContext", now: datetime, settings: AppSettings | None = None) -> list[int]:
    """Pick today's top N (Settings) among jobs found today and scored. Jobs you added yourself
    and jobs you skipped are not ranked. Returns job ids in rank order."""
    settings = settings or ctx.settings.get()
    day, start, end = local_day(now, settings.general.timezone)
    with ctx.sf.begin() as s:
        s.execute(update(Job).where(Job.top_date == day).values(top_date=None, top_rank=None))
        rows = s.execute(
            select(Job.id).join(Application, Application.job_id == Job.id)
            .where(Job.first_seen_at >= start, Job.first_seen_at < end, Job.score_status == "scored",
                   Job.source != "manual", Application.status != "Skipped")
            .order_by(Job.score.desc(), Job.posted_at.desc(), Job.id)
            .limit(settings.general.top_n)
        ).scalars().all()
        for rank, job_id in enumerate(rows, 1):
            s.execute(update(Job).where(Job.id == job_id).values(top_date=day, top_rank=rank))
    return list(rows)
