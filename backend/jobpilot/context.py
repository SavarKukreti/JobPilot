"""Shared app state: paths, DB, services, Claude client factory."""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

import httpx
from sqlalchemy import Engine, insert, literal, select, update
from sqlalchemy.orm import sessionmaker

from .claude.check import check_claude
from .claude.cli import CallRecord, ClaudeClient
from .db import init_db, make_engine, make_session_factory
from .models import AiCall, Application, Job, Resume, utcnow
from .pipeline.node2 import Scorer
from .jobs_service import JobsService
from .documents.service import DocumentService
from .followups import FollowupService
from .scheduler import DailyScheduler
from .insights import InsightsService
from .resumes.service import ResumeService
from .paths import AppPaths
from .pipeline.runner import RunManager
from .prompts import PromptService
from .secret_store import SecretStore, load_or_create_key
from .settings_service import SettingsService

log = logging.getLogger(__name__)


@dataclass
class AppContext:
    paths: AppPaths
    engine: Engine
    sf: sessionmaker
    settings: SettingsService
    secrets: SecretStore
    prompts: PromptService
    claude_status: dict | None = None
    claude_checking: bool = False
    http_transport: httpx.BaseTransport | None = None  # tests inject a mock transport
    now: Callable[[], datetime] = utcnow
    runs: "RunManager" = None  # type: ignore[assignment]
    resumes: "ResumeService" = None  # type: ignore[assignment]
    scorer: "Scorer" = None  # type: ignore[assignment]
    jobs: "JobsService" = None  # type: ignore[assignment]
    documents: "DocumentService" = None  # type: ignore[assignment]
    followups: "FollowupService" = None  # type: ignore[assignment]
    scheduler: "DailyScheduler" = None  # type: ignore[assignment]
    insights: "InsightsService" = None  # type: ignore[assignment]
    _check_lock: threading.Lock = field(default_factory=threading.Lock)

    def http_client(self) -> httpx.Client:
        return httpx.Client(timeout=20.0, transport=self.http_transport,
                            headers={"User-Agent": "JobPilot/0.1 (personal job search)"})

    @classmethod
    def create(cls, paths: AppPaths, *, http_transport: httpx.BaseTransport | None = None) -> "AppContext":
        paths.ensure()
        engine = make_engine(paths.db)
        init_db(engine)
        sf = make_session_factory(engine)
        ctx = cls(
            paths=paths, engine=engine, sf=sf,
            settings=SettingsService(sf),
            secrets=SecretStore(sf, load_or_create_key(paths.secret_key)),
            prompts=PromptService(sf),
            http_transport=http_transport,
        )
        ctx.runs = RunManager(ctx)
        ctx.runs.mark_interrupted()
        ctx.resumes = ResumeService(ctx)
        ctx.scorer = Scorer(ctx)
        ctx.jobs = JobsService(ctx)
        ctx.documents = DocumentService(ctx)
        ctx.followups = FollowupService(ctx)
        ctx.scheduler = DailyScheduler(ctx)
        ctx.insights = InsightsService(ctx)
        with sf.begin() as s:  # app quit while Claude was reading a resume
            s.execute(update(Resume).where(Resume.status == "reading")
                      .values(status="parse_failed", status_detail="Interrupted when the app stopped. Press Retry."))
            s.execute(update(Job).where(Job.score_status == "scoring").values(score_status="pending"))
            s.execute(update(Job).where(Job.docs_status == "preparing")
                      .values(docs_status="needs_review", docs_detail="Interrupted when the app stopped. Prepare again."))
            # Jobs stored before phase 4 have no application row yet.
            s.execute(insert(Application).from_select(
                ["job_id", "status", "followups_sent", "notes"],
                select(Job.id, literal("New"), literal(0), literal("")).where(~Job.id.in_(select(Application.job_id))),
            ))
        ctx.settings.seed_roles()
        ctx.prompts.ensure_defaults()
        ctx.prompts.upgrade_defaults()
        ctx.secrets.prime_redactor()
        return ctx

    # ---- Claude -----------------------------------------------------------------

    def record_ai_call(self, rec: CallRecord) -> None:
        with self.sf.begin() as s:
            s.add(AiCall(
                run_id=rec.run_id, node=rec.node, model=rec.model, attempt=rec.attempt,
                duration_ms=rec.duration_ms, success=rec.success, error_kind=rec.error_kind,
                error_message=rec.error_message, usage=rec.usage,
            ))

    def claude_client(self) -> ClaudeClient:
        cfg = self.settings.get().claude
        return ClaudeClient(
            config_dir=self.paths.claude_config_dir,
            workdir=self.paths.claude_workdir,
            cli_path=cfg.cli_path,
            timeout_seconds=cfg.timeout_seconds,
            record=self.record_ai_call,
        )

    def run_claude_check(self) -> dict:
        """Run Check Claude. Concurrent callers wait for the one in progress."""
        with self._check_lock:
            self.claude_checking = True
            try:
                models = self.settings.get().claude.models.model_dump()
                self.claude_status = check_claude(self.claude_client(), list(models.values()))
            except Exception as exc:  # noqa: BLE001 - surface, never crash
                log.exception("Check Claude failed")
                self.claude_status = {"ok": False, "warnings": [f"Check failed: {exc}"], "tests": []}
            finally:
                self.claude_checking = False
            return self.claude_status

    def start_background_check(self) -> None:
        threading.Thread(target=self.run_claude_check, name="claude-startup-check", daemon=True).start()
