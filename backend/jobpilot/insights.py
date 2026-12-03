"""Node 7 - Replies and learning.

* Replies come only from your own clicks: "Mark replied" (and Interview or Offer, which imply
  one). JobPilot never reads your email or any site.
* Weekly report: reply rates by role, score band, source and message type, computed in code,
  plus a short Claude summary of who replied and why.
* Teach node 2: Claude proposes exact edits to the scoring prompt. Nothing changes until you
  accept one; an accepted edit becomes a new prompt version that can be rolled back.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, time, timedelta
from typing import TYPE_CHECKING, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select

from .claude.cli import ClaudeUsageLimit
from .models import Application, Job, Message, PromptVersion, Role, Score, TeachSuggestion, WeeklyReport
from .prompts import PROMPTS, missing_placeholders, render

if TYPE_CHECKING:
    from .context import AppContext

log = logging.getLogger(__name__)

APPLIED_STATES = ("Applied", "Followed up", "Replied", "Interview", "Offer", "Rejected", "Ghosted")
REPLY_STATES = ("Replied", "Interview", "Offer")
SCORE_BANDS = [(80, 100, "80-100"), (65, 79, "65-79"), (50, 64, "50-64"), (0, 49, "0-49")]
MIN_FOR_SUMMARY = 3
MIN_FOR_TEACH = 5
SOURCE_NAMES = {"adzuna": "Adzuna", "jooble": "Jooble", "manual": "Added by you"}
REPORT_HOUR = 20  # Sunday 20:00 in your time zone


def band(score: int | None) -> str:
    if score is None:
        return "Not scored"
    return next(label for lo, hi, label in SCORE_BANDS if lo <= score <= hi)


def message_type(kinds_copied: set[str]) -> str:
    if {"linkedin", "email"} <= kinds_copied:
        return "LinkedIn note and email"
    if "linkedin" in kinds_copied:
        return "LinkedIn note"
    if "email" in kinds_copied:
        return "Email"
    return "No draft copied"


def week_bounds(now: datetime, tz: str) -> tuple[datetime, datetime]:
    """Monday 00:00 to Sunday 20:00 (your time zone) of the week that ended most recently."""
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    sunday = local.date() - timedelta(days=(local.weekday() + 1) % 7)  # today if Sunday
    end = datetime.combine(sunday, time(REPORT_HOUR), tzinfo=zone)
    if end > local:
        end -= timedelta(days=7)
    start = datetime.combine(end.date() - timedelta(days=6), time(0), tzinfo=zone)
    return start, end


# ---- stats ---------------------------------------------------------------------------------------

def _rows(ctx: "AppContext", start: datetime | None, end: datetime) -> list[dict]:
    """One row per application you made in [start, end)."""
    with ctx.sf() as s:
        q = (select(Job, Application, Role.name)
             .join(Application, Application.job_id == Job.id)
             .outerjoin(Role, Role.id == Job.role_id)
             .where(Application.status.in_(APPLIED_STATES), Application.applied_at.is_not(None),
                    Application.applied_at < end))
        if start is not None:
            q = q.where(Application.applied_at >= start)
        rows = s.execute(q).all()
        ids = [j.id for j, _, _ in rows]
        copied: dict[int, set[str]] = {}
        for m in s.scalars(select(Message).where(Message.job_id.in_(ids), Message.copied_at.is_not(None),
                                                 Message.kind.in_(["linkedin", "email"]))):
            copied.setdefault(m.job_id, set()).add(m.kind)
    out = []
    for job, app, role in rows:
        replied = app.replied_at is not None or app.status in REPLY_STATES
        out.append({
            "job_id": job.id, "title": job.title, "company": job.company, "role": role or "No role",
            "source": SOURCE_NAMES.get(job.source, job.source), "score": job.score, "score_band": band(job.score),
            "message_type": message_type(copied.get(job.id, set())), "status": app.status,
            "replied": replied, "interview": app.status in ("Interview", "Offer"), "offer": app.status == "Offer",
            "followups_sent": app.followups_sent,
            "days_to_reply": (app.replied_at - app.applied_at).days if app.replied_at and app.applied_at else None,
        })
    return out


def _breakdown(rows: list[dict], key: str) -> list[dict]:
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(r[key], []).append(r)
    out = [{"key": k, "applied": len(v), "replied": sum(r["replied"] for r in v),
            "rate": round(sum(r["replied"] for r in v) / len(v), 3)} for k, v in groups.items()]
    if key == "score_band":
        order = [b[2] for b in SCORE_BANDS] + ["Not scored"]
        return sorted(out, key=lambda x: order.index(x["key"]))
    return sorted(out, key=lambda x: (-x["applied"], x["key"]))


def summarise(rows: list[dict]) -> dict:
    applied = len(rows)
    replied = sum(r["replied"] for r in rows)
    days = [r["days_to_reply"] for r in rows if r["days_to_reply"] is not None]
    return {
        "applied": applied, "replied": replied, "rate": round(replied / applied, 3) if applied else None,
        "interviews": sum(r["interview"] for r in rows), "offers": sum(r["offer"] for r in rows),
        "avg_days_to_reply": round(sum(days) / len(days), 1) if days else None,
        "by_role": _breakdown(rows, "role"), "by_score_band": _breakdown(rows, "score_band"),
        "by_source": _breakdown(rows, "source"), "by_message_type": _breakdown(rows, "message_type"),
    }


def compute_stats(ctx: "AppContext", start: datetime, end: datetime) -> dict:
    week = _rows(ctx, start, end)
    total = _rows(ctx, None, end)
    return {
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "week": summarise(week), "all_time": summarise(total),
        "replied_jobs": [r for r in total if r["replied"]][-25:],
        "no_reply_jobs": [r for r in total if not r["replied"]][-25:],
    }


# ---- reply schemas ----------------------------------------------------------------------------------

class SummaryOut(BaseModel):
    summary: str = Field(min_length=10)
    highlights: list[str] = Field(default_factory=list)

    @field_validator("summary")
    @classmethod
    def max_120_words(cls, v: str) -> str:
        n = len(v.split())
        if n > 140:  # 120 asked; small slack before rejecting
            raise ValueError(f"summary is {n} words; keep it to 120")
        return v.strip()

    @field_validator("highlights")
    @classmethod
    def max_five(cls, v: list[str]) -> list[str]:
        return [h.strip() for h in v if h and h.strip()][:5]


class SuggestionIn(BaseModel):
    type: Literal["rubric", "prompt"]
    change: str = Field(min_length=5, max_length=400)
    find: str = Field(min_length=3)
    replace: str = Field(min_length=1)
    reason: str = Field(min_length=5, max_length=800)


def teach_schema(current_prompt: str):
    class TeachOut(BaseModel):
        suggestions: list[SuggestionIn] = Field(default_factory=list, max_length=5)

        @model_validator(mode="after")
        def applicable(self):
            for i, sug in enumerate(self.suggestions):
                if sug.find not in current_prompt:
                    raise ValueError(f"suggestion {i + 1}: 'find' is not copied exactly from the current prompt")
                if sug.find == sug.replace:
                    raise ValueError(f"suggestion {i + 1}: 'replace' is the same as 'find'")
                new = current_prompt.replace(sug.find, sug.replace, 1)
                if missing_placeholders(PROMPTS["score_jobs"], new):
                    raise ValueError(f"suggestion {i + 1}: it removes a {{{{placeholder}}}}")
            return self

    return TeachOut


# ---- service ----------------------------------------------------------------------------------------------

class InsightsService:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx
        self._lock = threading.Lock()

    def tz(self) -> str:
        return self.ctx.settings.get().general.timezone

    def live_stats(self) -> dict:
        """This week so far (Monday 00:00 until now), for the Insights page."""
        now = self.ctx.now()
        zone = ZoneInfo(self.tz())
        local = now.astimezone(zone)
        start = datetime.combine(local.date() - timedelta(days=local.weekday()), time(0), tzinfo=zone)
        return compute_stats(self.ctx, start, now)

    def make_report(self, trigger: str = "manual", *, teach: bool = True) -> int:
        """Weekly report for the week that ended last (manual: this week so far). One at a time."""
        with self._lock:
            now = self.ctx.now()
            if trigger == "manual":
                stats = self.live_stats()
                start, end = datetime.fromisoformat(stats["period"]["start"]), now
            else:
                start, end = week_bounds(now, self.tz())
                stats = compute_stats(self.ctx, start, end)
            status, summary, highlights = self._summary(stats)
            with self.ctx.sf.begin() as s:
                rep = WeeklyReport(trigger=trigger, period_start=start, period_end=end, stats=stats,
                                   summary_status=status, summary=summary, highlights=highlights)
                s.add(rep)
                s.flush()
                report_id = rep.id
        if teach and status != "waiting_for_claude_limit":
            try:
                self.teach(report_id)
            except ClaudeUsageLimit:
                log.warning("Teach node 2 skipped: Claude usage limit")
        return report_id

    def _summary(self, stats: dict) -> tuple[str, str | None, list[str]]:
        if stats["all_time"]["applied"] < MIN_FOR_SUMMARY:
            return ("not_enough_data",
                    f"Not enough applications yet for a useful summary (at least {MIN_FOR_SUMMARY} needed).", [])
        settings = self.ctx.settings.get()
        slim = {k: v for k, v in stats.items() if k != "period"}
        try:
            res = self.ctx.claude_client().call_json(
                node="weekly", model=settings.claude.models.weekly, schema=SummaryOut,
                prompt=render("weekly_summary", self.ctx.prompts.active("weekly_summary").content,
                              {"stats": json.dumps(slim, ensure_ascii=False, indent=1, default=str)}))
        except ClaudeUsageLimit:
            return "waiting_for_claude_limit", "Claude usage limit reached. Press Make report again once it resets.", []
        if not res.ok:
            return "needs_review", f"Claude's summary could not be used twice: {res.error}", []
        return "ok", res.data.summary, res.data.highlights

    # ---- Teach node 2 ----------------------------------------------------------------------------------

    def _outcomes(self) -> list[dict]:
        with self.ctx.sf() as s:
            rows = s.execute(
                select(Job, Application, Score, Role.name).join(Application, Application.job_id == Job.id)
                .outerjoin(Score, Score.id == Job.latest_score_id).outerjoin(Role, Role.id == Job.role_id)
                .where(Application.status.in_(APPLIED_STATES), Job.score.is_not(None))
                .order_by(Application.applied_at.desc()).limit(60)).all()
        return [{
            "title": j.title, "company": j.company, "role": role, "score": j.score,
            "matched_skills": sc.matched_skills if sc else [], "missing_skills": sc.missing_skills if sc else [],
            "fresher_fit": sc.fresher_fit if sc else None, "red_flags": sc.red_flags if sc else [],
            "based_on": sc.based_on if sc else None,
            "outcome": "interview" if a.status in ("Interview", "Offer") else
                       "replied" if (a.replied_at or a.status == "Replied") else "no reply",
        } for j, a, sc, role in rows]

    def teach(self, report_id: int | None = None) -> dict:
        """Ask Claude for scoring-prompt changes. Raises ClaudeUsageLimit."""
        outcomes = self._outcomes()
        if len(outcomes) < MIN_FOR_TEACH:
            return {"status": "not_enough_data",
                    "detail": f"Teach node 2 needs at least {MIN_FOR_TEACH} applications with scores; you have {len(outcomes)}."}
        current = self.ctx.prompts.active("score_jobs")
        settings = self.ctx.settings.get()
        res = self.ctx.claude_client().call_json(
            node="teach", model=settings.claude.models.weekly, schema=teach_schema(current.content),
            prompt=render("teach_node2", self.ctx.prompts.active("teach_node2").content,
                          {"current_prompt": current.content,
                           "outcomes": json.dumps(outcomes, ensure_ascii=False, indent=1)}))
        if not res.ok:
            return {"status": "needs_review", "detail": f"Claude's suggestions could not be used twice: {res.error}"}
        added = 0
        with self.ctx.sf.begin() as s:
            for sug in res.data.suggestions:
                twin = s.scalar(select(TeachSuggestion.id).where(
                    TeachSuggestion.status == "pending", TeachSuggestion.find == sug.find,
                    TeachSuggestion.replace == sug.replace).limit(1))
                if twin is not None:  # the same edit is already waiting for you
                    continue
                s.add(TeachSuggestion(report_id=report_id, prompt_name="score_jobs", base_version=current.version,
                                      kind=sug.type, change=sug.change, find=sug.find, replace=sug.replace,
                                      reason=sug.reason, status="pending"))
                added += 1
        return {"status": "ok", "count": added}

    def accept(self, suggestion_id: int) -> dict:
        with self.ctx.sf() as s:
            sug = s.get(TeachSuggestion, suggestion_id)
            if sug is None:
                raise KeyError(suggestion_id)
            if sug.status != "pending":
                raise ValueError(f"This suggestion is already {sug.status}")
            find, replace, change = sug.find, sug.replace, sug.change
        current = self.ctx.prompts.active("score_jobs").content
        if find not in current:
            self._decide(suggestion_id, "stale", "The scoring prompt changed since this was suggested, so it no longer applies.")
            raise ValueError("The scoring prompt changed since this was suggested; it was marked out of date")
        row = self.ctx.prompts.save("score_jobs", current.replace(find, replace, 1), source="teach",
                                    note=f"Teach node 2 #{suggestion_id}: {change}")
        self._decide(suggestion_id, "accepted", None, applied_version=row.version)
        return self.suggestion(suggestion_id)

    def reject(self, suggestion_id: int) -> dict:
        with self.ctx.sf() as s:
            sug = s.get(TeachSuggestion, suggestion_id)
            if sug is None:
                raise KeyError(suggestion_id)
            if sug.status != "pending":
                raise ValueError(f"This suggestion is already {sug.status}")
        self._decide(suggestion_id, "rejected", None)
        return self.suggestion(suggestion_id)

    def rollback(self, version: int) -> dict:
        """Make an earlier scoring-prompt version active again (accepted changes stay in history)."""
        row = self.ctx.prompts.activate("score_jobs", version)
        return {"active_version": row.version}

    def _decide(self, suggestion_id: int, status: str, detail: str | None, applied_version: int | None = None) -> None:
        with self.ctx.sf.begin() as s:
            sug = s.get(TeachSuggestion, suggestion_id)
            sug.status, sug.status_detail, sug.decided_at = status, detail, self.ctx.now()
            if applied_version is not None:
                sug.applied_version = applied_version

    # ---- read -------------------------------------------------------------------------------------------

    @staticmethod
    def _sug(x: TeachSuggestion) -> dict:
        return {"id": x.id, "report_id": x.report_id, "base_version": x.base_version, "type": x.kind, "change": x.change,
                "find": x.find, "replace": x.replace, "reason": x.reason, "status": x.status,
                "status_detail": x.status_detail, "applied_version": x.applied_version,
                "created_at": x.created_at, "decided_at": x.decided_at}

    def suggestion(self, suggestion_id: int) -> dict:
        with self.ctx.sf() as s:
            return self._sug(s.get(TeachSuggestion, suggestion_id))

    def overview(self) -> dict:
        with self.ctx.sf() as s:
            reports = list(s.scalars(select(WeeklyReport).order_by(WeeklyReport.id.desc()).limit(12)))
            sugs = list(s.scalars(select(TeachSuggestion).order_by(TeachSuggestion.id.desc()).limit(50)))
            versions = list(s.scalars(select(PromptVersion).where(PromptVersion.name == "score_jobs")
                                      .order_by(PromptVersion.version.desc())))
        return {
            "this_week": self.live_stats(),
            "reports": [{"id": r.id, "trigger": r.trigger, "period_start": r.period_start, "period_end": r.period_end,
                         "summary_status": r.summary_status, "summary": r.summary, "highlights": r.highlights,
                         "stats": r.stats, "created_at": r.created_at} for r in reports],
            "suggestions": [self._sug(x) for x in sugs],
            "scoring_prompt_versions": [{"version": v.version, "source": v.source, "note": v.note,
                                         "is_active": v.is_active, "created_at": v.created_at} for v in versions],
            "min_for_summary": MIN_FOR_SUMMARY, "min_for_teach": MIN_FOR_TEACH,
        }

    def weekly_missed(self) -> bool:
        """At startup: is the report for the week that ended last missing?"""
        _, end = week_bounds(self.ctx.now(), self.tz())
        with self.ctx.sf() as s:
            got = s.scalar(select(WeeklyReport.id).where(WeeklyReport.trigger != "manual",
                                                         WeeklyReport.period_end >= end).limit(1))
        return got is None
