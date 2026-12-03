"""Runs: one at a time (lock), executed in a background thread, recorded in `runs`.

Phase 2 runs Node 1 only. Later phases add Nodes 2-5 to `_execute`.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import TYPE_CHECKING

from sqlalchemy import or_, select, update

from ..models import Run, utcnow
from ..secret_store import redactor
from .node1 import run_node1
from .node2 import rank_day
from ..claude.cli import ClaudeUsageLimit
from ..models import Job

if TYPE_CHECKING:
    from ..context import AppContext

log = logging.getLogger(__name__)


class RunInProgress(Exception):
    def __init__(self, run_id: int | None) -> None:
        super().__init__("A run is already in progress")
        self.run_id = run_id


class RunManager:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx
        self._lock = threading.Lock()
        self.current_run_id: int | None = None

    @property
    def busy(self) -> bool:
        return self._lock.locked()

    def mark_interrupted(self) -> None:
        """A run still marked running at startup was cut off (app quit or crashed)."""
        with self.ctx.sf.begin() as s:
            s.execute(update(Run).where(Run.status == "running")
                      .values(status="interrupted", finished_at=utcnow()))

    def _begin(self, trigger: str) -> int:
        """trigger: manual | scheduled | catchup | retry (retry skips fetching, only scores)."""
        if not self._lock.acquire(blocking=False):
            raise RunInProgress(self.current_run_id)
        try:
            with self.ctx.sf.begin() as s:
                run = Run(trigger=trigger, status="running", started_at=self.ctx.now(), stats={}, errors=[])
                s.add(run)
                s.flush()
                self.current_run_id = run.id
            return run.id
        except Exception:
            self._lock.release()
            raise

    def start(self, trigger: str = "manual") -> int:
        """Start a run in the background. Raises RunInProgress if one is running."""
        run_id = self._begin(trigger)
        threading.Thread(target=self._execute, args=(run_id, trigger), name=f"run-{run_id}", daemon=True).start()
        return run_id

    def run_now_blocking(self, trigger: str = "manual") -> int:
        """Same as start() but in the calling thread (tests, catch-up)."""
        run_id = self._begin(trigger)
        self._execute(run_id, trigger)
        return run_id

    def _documents(self, run_id: int, top: list[int], *, stop_now: bool) -> dict:
        """Prepare documents for today's top jobs that have none yet, plus any job left waiting
        for the Claude limit. Stops at the first usage limit; the rest wait for the next run."""
        with self.ctx.sf() as s:
            todo = list(s.scalars(select(Job.id).where(or_(
                Job.id.in_(top) & (Job.docs_status.is_(None) | (Job.docs_status == "waiting_for_claude_limit")),
                Job.docs_status == "waiting_for_claude_limit",
            ))))
        order = [j for j in top if j in todo] + [j for j in todo if j not in top]
        out = {"prepared": 0, "needs_review": 0, "waiting_for_claude_limit": 0, "stopped": None}

        def wait_rest(rest: list[int]) -> None:
            with self.ctx.sf.begin() as s:
                s.execute(update(Job).where(Job.id.in_(rest)).values(
                    docs_status="waiting_for_claude_limit",
                    docs_detail="Claude usage limit reached. Prepared at the next run, or press Retry once it resets."))
            out["waiting_for_claude_limit"] += len(rest)

        if stop_now:  # scoring already hit the limit: make no more Claude calls this run
            wait_rest(order)
            return out
        for n, job_id in enumerate(order):
            try:
                status = self.ctx.documents.prepare(job_id, run_id)
            except ClaudeUsageLimit as exc:
                wait_rest(order[n:])
                out["stopped"] = f"Claude usage limit reached while preparing documents: {exc}"
                break
            out["prepared" if status == "done" else "needs_review"] += 1
        return out

    def _execute(self, run_id: int, trigger: str = "manual") -> None:
        t0 = time.monotonic()
        values: dict = {}
        try:
            settings = self.ctx.settings.get()
            started = self.ctx.now()
            stats: dict = {"durations_ms": {}}
            errors: list[str] = []
            fetched = kept = 0
            if trigger != "retry":
                n1 = run_node1(self.ctx, settings, run_id, started)
                stats = n1.as_stats()
                errors += n1.errors
                fetched, kept = n1.fetched, n1.kept

            # Node 2: everything not scored yet, including jobs left waiting by an earlier run.
            t1 = time.monotonic()
            scoring = self.ctx.scorer.score(self.ctx.scorer.pending_ids(), run_id=run_id, settings=settings)
            stats["scoring"] = scoring.as_stats()
            errors += scoring.errors
            if scoring.stopped:
                errors.append(scoring.stopped)
            top = rank_day(self.ctx, self.ctx.now(), settings)
            stats["top_job_ids"] = top
            stats["durations_ms"]["score"] = int((time.monotonic() - t1) * 1000)

            # Nodes 3 and 4: documents and messages for the top N (and any left waiting).
            t2 = time.monotonic()
            docs = self._documents(run_id, top, stop_now=bool(scoring.stopped))
            stats["documents"] = docs
            if docs.get("stopped"):
                errors.append(docs["stopped"])
            stats["durations_ms"]["documents"] = int((time.monotonic() - t2) * 1000)

            # Node 5: follow-up drafts, daily with the main run (no Claude calls after a limit).
            t3 = time.monotonic()
            if scoring.stopped or docs.get("stopped"):
                fu = {"due": None, "drafted": 0, "failed": 0, "stopped": "Skipped: Claude usage limit reached earlier in this run"}
            else:
                fu = self.ctx.followups.draft_due(run_id).as_stats()
                if fu["stopped"]:
                    errors.append(fu["stopped"])
            stats["followups"] = fu
            stats["durations_ms"]["followups"] = int((time.monotonic() - t3) * 1000)
            stats["durations_ms"]["total"] = int((time.monotonic() - t0) * 1000)
            values = {
                "fetched": fetched, "kept": kept, "scored": scoring.scored, "tailored": docs["prepared"],
                "error_count": len(errors),
                "stats": stats, "errors": errors,
                "status": "done_with_errors" if errors else "done",
            }
        except Exception as exc:  # noqa: BLE001 - a run must always finish its record
            log.exception("Run %s failed", run_id)
            values = {"status": "failed", "error_count": 1,
                      "errors": [redactor.scrub(f"Run failed: {type(exc).__name__}: {exc}")[:500]],
                      "stats": {"durations_ms": {"total": int((time.monotonic() - t0) * 1000)}}}
        finally:
            try:
                with self.ctx.sf.begin() as s:
                    s.execute(update(Run).where(Run.id == run_id).values(finished_at=utcnow(), **values))
            finally:
                self.current_run_id = None
                self._lock.release()
