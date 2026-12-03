"""Database tables."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base, UTCDateTime


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Setting(Base):
    """Key/value JSON settings. The whole app config lives under key 'app'."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Secret(Base):
    """Encrypted API keys (Fernet). Plaintext never touches the DB or the logs."""

    __tablename__ = "secrets"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    keywords: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    # Master resume this role is scored and tailored against. Several roles may share one.
    resume_id: Mapped[int | None] = mapped_column(ForeignKey("resumes.id", ondelete="SET NULL"), nullable=True)


class AiCall(Base):
    """One row per `claude -p` invocation (hard rule 8). Prompt text is never stored."""

    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    node: Mapped[str] = mapped_column(String(40), nullable=False)
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    error_kind: Mapped[str | None] = mapped_column(String(40), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    usage: Mapped[dict | None] = mapped_column(JSON, nullable=True)


class PromptVersion(Base):
    """Versioned prompt templates. Exactly one active version per name."""

    __tablename__ = "prompt_versions"
    __table_args__ = (UniqueConstraint("name", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # default | user | reset | teach
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ApiCallCounter(Base):
    """Calls made to a job source in one quota period (Adzuna: month, Jooble: day; UTC)."""

    __tablename__ = "api_call_counters"

    source: Mapped[str] = mapped_column(String(20), primary_key=True)
    period: Mapped[str] = mapped_column(String(10), primary_key=True)  # 2026-12 or 2026-12-03
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)  # manual | scheduled | catchup
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    # running | done | done_with_errors | failed | interrupted
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    kept: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scored: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tailored: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    stats: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    errors: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class Job(Base):
    """One job ad that passed Node 1 (24h, location, fresher and exclusion filters)."""

    __tablename__ = "jobs"
    __table_args__ = (UniqueConstraint("source", "source_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    source_id: Mapped[str] = mapped_column(String(120), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    company: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    location: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    city: Mapped[str] = mapped_column(String(80), nullable=False)
    salary_min: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_max: Mapped[float | None] = mapped_column(Float, nullable=True)
    salary_predicted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    posted_at: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")  # snippet from the source
    dedupe_key: Mapped[str] = mapped_column(String(400), nullable=False, index=True)
    role_id: Mapped[int | None] = mapped_column(ForeignKey("roles.id", ondelete="SET NULL"), nullable=True, index=True)
    search_keyword: Mapped[str | None] = mapped_column(String(120), nullable=True)
    experience_note: Mapped[str | None] = mapped_column(String(120), nullable=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("runs.id", ondelete="SET NULL"), nullable=True, index=True)
    # Superseded by applications.status (phase 4); kept so phase 2 databases still load.
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="New")
    first_seen_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    # ---- Node 2 (scoring) ----
    # pending | scoring | scored | needs_review | waiting_for_claude_limit | no_resume  (NULL = pending)
    score_status: Mapped[str | None] = mapped_column(String(30), nullable=True, index=True)
    score_detail: Mapped[str | None] = mapped_column(Text, nullable=True)  # why it is not scored
    score: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    latest_score_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    full_description: Mapped[str | None] = mapped_column(Text, nullable=True)  # pasted by you
    top_date: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)  # YYYY-MM-DD, your time zone
    top_rank: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # ---- Nodes 3 and 4 ----
    # none | preparing | done | needs_review | waiting_for_claude_limit  (NULL = none)
    docs_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    docs_detail: Mapped[str | None] = mapped_column(Text, nullable=True)


class Resume(Base):
    """An uploaded resume. Its master JSON lives in versions; `active_version` is the one in use."""

    __tablename__ = "resumes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_file: Mapped[str] = mapped_column(String(255), nullable=False)  # file name under <data>/resumes
    file_type: Mapped[str] = mapped_column(String(10), nullable=False)  # pdf | docx
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    extracted_text: Mapped[str] = mapped_column(Text, nullable=False)
    # reading | needs_review | ready | parse_failed | waiting_for_claude
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="reading")
    status_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (UniqueConstraint("resume_id", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    resume_id: Mapped[int] = mapped_column(ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    master_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False)  # parsed | edited | restored
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


APPLICATION_STATUSES = (
    "New", "Applied", "Followed up", "Replied", "Interview", "Offer", "Rejected", "Ghosted", "Skipped",
)


class Score(Base):
    """One scoring of one job (Node 2). Re-scores add rows; jobs.latest_score_id is the current one."""

    __tablename__ = "scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    matched_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    missing_skills: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    fresher_fit: Mapped[str] = mapped_column(String(10), nullable=False)
    location_fit: Mapped[str] = mapped_column(String(10), nullable=False)
    red_flags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    based_on: Mapped[str] = mapped_column(String(20), nullable=False)  # snippet | full_description
    model: Mapped[str] = mapped_column(String(80), nullable=False)
    prompt_version: Mapped[int] = mapped_column(Integer, nullable=False)
    resume_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resume_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Application(Base):
    """Where you are with a job. Replies come only from your own "Mark replied" clicks."""

    __tablename__ = "applications"

    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="New")
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    followups_sent: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_followup_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    replied_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Document(Base):
    """A tailored resume for one job (Node 3). The newest row per job is the current one.

    status: tailoring | needs_approval | ready | failed | waiting_for_claude_limit
    flags: [{path, text, issue, source: "check"|"verify", resolved: null|"approved"|"edited"}]
    Downloads are refused while any flag is unresolved (hard rule 5).
    """

    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resume_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resume_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="tailoring")
    status_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    master_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # copy used, for the diff
    tailored_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    verification: Mapped[list | None] = mapped_column(JSON, nullable=True)  # raw items from the verify call
    flags: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    docx_file: Mapped[str | None] = mapped_column(String(300), nullable=True)
    pdf_file: Mapped[str | None] = mapped_column(String(300), nullable=True)
    pdf_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    tailor_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    verify_model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Message(Base):
    """Outreach drafts (Node 4). Drafts only: JobPilot never sends anything."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # linkedin | email | followup
    subject: Mapped[str | None] = mapped_column(String(300), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str | None] = mapped_column(String(80), nullable=True)
    copied_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)  # when you copied it
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)  # follow-ups: when you clicked Sent
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class WeeklyReport(Base):
    """Node 7 weekly report. Numbers come from your own clicks; the summary from Claude."""

    __tablename__ = "weekly_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trigger: Mapped[str] = mapped_column(String(20), nullable=False)  # scheduled | catchup | manual
    period_start: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False)
    period_end: Mapped[datetime] = mapped_column(UTCDateTime(), nullable=False, index=True)
    stats: Mapped[dict] = mapped_column(JSON, nullable=False)
    # ok | not_enough_data | needs_review | waiting_for_claude_limit
    summary_status: Mapped[str] = mapped_column(String(30), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    highlights: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class TeachSuggestion(Base):
    """Teach node 2: one proposed edit to the scoring prompt. Nothing changes until you accept."""

    __tablename__ = "teach_suggestions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    report_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    prompt_name: Mapped[str] = mapped_column(String(60), nullable=False, default="score_jobs")
    base_version: Mapped[int] = mapped_column(Integer, nullable=False)  # prompt version it was written against
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # rubric | prompt
    change: Mapped[str] = mapped_column(Text, nullable=False)
    find: Mapped[str] = mapped_column(Text, nullable=False)
    replace: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")  # pending | accepted | rejected | stale
    status_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    applied_version: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
