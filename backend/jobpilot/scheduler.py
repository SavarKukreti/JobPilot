"""Daily run at the time in Settings (default 08:00 Asia/Kolkata), plus catch-up on startup.

* One run at a time: a scheduled run that finds another run in progress is skipped (logged).
* Missed while the Mac slept but the app was open: APScheduler still fires it when the Mac
  wakes, up to 12 hours late.
* Missed while the app was closed: at startup, if today's run time has passed and no run has
  finished (or is running) since then, a catch-up run starts.
* Weekly report (Node 7): Sundays at 20:00 in your time zone, with the same catch-up.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, time
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from .insights import REPORT_HOUR
from .models import Run
from .pipeline.runner import RunInProgress

if TYPE_CHECKING:
    from .context import AppContext

log = logging.getLogger(__name__)

JOB_ID = "daily-run"
WEEKLY_ID = "weekly-report"
COUNTS_AS_RUN = ("running", "done", "done_with_errors")  # interrupted/failed runs do not


def scheduled_time_today(now: datetime, run_time: str, tz: str) -> datetime:
    zone = ZoneInfo(tz)
    hh, mm = (int(x) for x in run_time.split(":"))
    local = now.astimezone(zone)
    return datetime.combine(local.date(), time(hh, mm), tzinfo=zone)


def run_missed(ctx: "AppContext", now: datetime | None = None) -> bool:
    """True if today's scheduled time has passed and no full run started since then."""
    settings = ctx.settings.get()
    now = now or ctx.now()
    due = scheduled_time_today(now, settings.general.run_time, settings.general.timezone)
    if now < due:
        return False
    with ctx.sf() as s:
        done = s.scalar(select(Run.id).where(Run.started_at >= due, Run.trigger != "retry",
                                             Run.status.in_(COUNTS_AS_RUN)).limit(1))
    return done is None


class DailyScheduler:
    def __init__(self, ctx: "AppContext") -> None:
        self.ctx = ctx
        self._sched: BackgroundScheduler | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        with self._lock:
            if self._sched is None:
                self._sched = BackgroundScheduler(daemon=True)
                self._sched.start()
        self.reschedule()

    def shutdown(self) -> None:
        with self._lock:
            if self._sched is not None:
                self._sched.shutdown(wait=False)
                self._sched = None

    def reschedule(self) -> None:
        """Apply the run time and time zone from Settings (called after every settings save)."""
        if self._sched is None:
            return
        g = self.ctx.settings.get().general
        hh, mm = (int(x) for x in g.run_time.split(":"))
        trigger = CronTrigger(hour=hh, minute=mm, timezone=ZoneInfo(g.timezone))
        self._sched.add_job(self.scheduled_run, trigger, id=JOB_ID, replace_existing=True,
                            coalesce=True, max_instances=1, misfire_grace_time=12 * 3600)
        weekly = CronTrigger(day_of_week="sun", hour=REPORT_HOUR, minute=0, timezone=ZoneInfo(g.timezone))
        self._sched.add_job(self.weekly_report, weekly, id=WEEKLY_ID, replace_existing=True,
                            coalesce=True, max_instances=1, misfire_grace_time=24 * 3600)
        log.info("Daily run scheduled at %s %s; weekly report Sundays %02d:00", g.run_time, g.timezone, REPORT_HOUR)

    def next_run_at(self, job_id: str = JOB_ID) -> datetime | None:
        if self._sched is None:
            return None
        job = self._sched.get_job(job_id)
        return job.next_run_time if job else None

    def weekly_report(self, trigger: str = "scheduled") -> int | None:
        try:
            return self.ctx.insights.make_report(trigger)
        except Exception:  # noqa: BLE001 - a scheduler job must never crash the scheduler
            log.exception("Weekly report failed")
            return None

    def scheduled_run(self, trigger: str = "scheduled") -> int | None:
        try:
            return self.ctx.runs.start(trigger)
        except RunInProgress:
            log.warning("%s run skipped: another run is in progress", trigger.capitalize())
            return None

    def catch_up(self) -> int | None:
        """At startup: run now if today's run was missed; make last week's report if it is
        missing and you have applied to anything."""
        run_id = None
        if run_missed(self.ctx):
            log.info("Today's run was missed; starting a catch-up run")
            run_id = self.scheduled_run("catchup")
        if self.ctx.insights.weekly_missed() and self._has_applications():
            self.weekly_report("catchup")
        return run_id

    def _has_applications(self) -> bool:
        from .insights import APPLIED_STATES
        from .models import Application

        with self.ctx.sf() as s:
            return s.scalar(select(Application.job_id).where(Application.status.in_(APPLIED_STATES)).limit(1)) is not None
