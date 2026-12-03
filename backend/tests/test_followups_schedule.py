"""Phase 6: follow-up due logic, drafts, Sent; daily scheduler, catch-up run, run lock."""

import json
import stat
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from jobpilot.followups import applied_on, due_at, is_due
from jobpilot.main import create_app
from jobpilot.models import Application, Job, Message, Resume, ResumeVersion, Role, Run
from jobpilot.pipeline.runner import RunInProgress
from jobpilot.scheduler import JOB_ID, run_missed, scheduled_time_today
from jobpilot.settings_schema import FollowupSettings

NOW = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)  # 09:30 IST
FAKE_SRC = Path(__file__).with_name("fake_claude.py")
CFG = FollowupSettings(days=5, max_followups=1)


def app_row(status="Applied", days_ago=6, sent=0, replied=False, last_days_ago=None):
    return Application(job_id=1, status=status, applied_at=NOW - timedelta(days=days_ago), followups_sent=sent,
                       replied_at=NOW if replied else None, notes="",
                       last_followup_at=NOW - timedelta(days=last_days_ago) if last_days_ago is not None else None)


# ---- due logic --------------------------------------------------------------------------------

@pytest.mark.parametrize("row, due", [
    (app_row(days_ago=5), True),                       # exactly 5 days
    (app_row(days_ago=4, ), False),                    # too early
    (app_row(days_ago=30), True),
    (app_row(replied=True), False),                    # reply marked
    (app_row(status="Replied"), False),
    (app_row(status="Interview"), False),
    (app_row(status="Rejected"), False),
    (app_row(status="Skipped"), False),
    (app_row(status="New"), False),
    (app_row(sent=1, status="Followed up", last_days_ago=6), False),  # max 1 reached
])
def test_due_logic(row, due):
    assert is_due(row, CFG, NOW) is due


def test_second_follow_up_waits_from_last_one():
    cfg = FollowupSettings(days=5, max_followups=2)
    row = app_row(status="Followed up", days_ago=12, sent=1, last_days_ago=3)
    assert not is_due(row, cfg, NOW)
    assert due_at(row, cfg) == NOW + timedelta(days=2)
    assert is_due(app_row(status="Followed up", days_ago=12, sent=1, last_days_ago=5), cfg, NOW)


def test_applied_on_uses_your_time_zone():
    row = Application(job_id=1, status="Applied", applied_at=datetime(2026, 11, 27, 20, 0, tzinfo=timezone.utc))
    assert applied_on(row, "Asia/Kolkata") == "28 November 2026"  # 01:30 IST next day


# ---- API + Node 5 with fake Claude ------------------------------------------------------------

GOOD = {"result": json.dumps({"subject": "Following up: Python Developer application",
                              "body": "Hello, I applied for the Python Developer role at Acme on 27 November 2026 and wanted to "
                                      "check whether my application is still under consideration. Thank you for your time. Asha"})}
NO_DATE = {"result": json.dumps({"subject": "Following up on my application",
                                 "body": "Hello, I applied for the Python Developer role at Acme recently and wanted to check in. Thanks, Asha"})}


@pytest.fixture
def env(tmp_path):
    app = create_app(tmp_path / "d", startup_check=False, log_to_file=False, scheduler=False,
                     http_transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        ctx = app.state.ctx
        ctx.now = lambda: NOW
        exe = tmp_path / "bin" / "claude"
        exe.parent.mkdir()
        exe.write_text(f"#!{sys.executable}\n" + FAKE_SRC.read_text())
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        s = ctx.settings.get()
        s.claude.cli_path = str(exe)
        ctx.settings.save(s)
        with ctx.sf.begin() as db:
            db.execute(delete(Role))
            r = Resume(name="Py", original_filename="p.pdf", stored_file="p.pdf", file_type="pdf", file_sha256="0" * 64,
                       extracted_text="t", status="ready", active_version=1)
            db.add(r)
            db.flush()
            db.add(ResumeVersion(resume_id=r.id, version=1, source="edited", master_json={"name": "Asha Patil"}))
            db.add(Role(id=1, name="Python", keywords=["python developer"], resume_id=r.id, sort_order=0))
        tc.ctx = ctx
        yield tc


def respond(ctx, *responses):
    cfg = ctx.paths.claude_config_dir
    (cfg / "fake_responses.json").write_text(json.dumps([{"route": {"followup": list(responses)}}]))
    for f in cfg.glob("fake_counter*"):
        f.unlink()


def prompts(ctx):
    f = ctx.paths.claude_config_dir / "fake_calls.jsonl"
    return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []


_n = 0


def add_applied(ctx, days_ago=6, status="Applied"):
    global _n
    _n += 1
    with ctx.sf.begin() as s:
        j = Job(source="adzuna", source_id=f"f{_n}", url=f"https://x/f{_n}", title="Python Developer", company="Acme",
                location="Mumbai", city="Mumbai", posted_at=NOW - timedelta(days=10), description="d", dedupe_key=f"fk{_n}",
                role_id=1, status="New", score_status="scored", score=80, first_seen_at=NOW - timedelta(days=10))
        s.add(j)
        s.flush()
        s.add(Application(job_id=j.id, status=status, applied_at=datetime(2026, 11, 27, 5, 0, tzinfo=timezone.utc)
                          if days_ago == 6 else NOW - timedelta(days=days_ago), notes="", followups_sent=0))
        return j.id


def test_followups_overview_draft_and_sent(env):
    ctx = env.ctx
    due = add_applied(ctx, days_ago=6)
    soon = add_applied(ctx, days_ago=2)
    add_applied(ctx, days_ago=9, status="Replied")
    o = env.get("/api/followups").json()
    assert [x["job_id"] for x in o["due"]] == [due] and [x["job_id"] for x in o["upcoming"]] == [soon]
    assert o["due"][0]["applied_on"] == "27 November 2026" and o["due"][0]["draft"] is None

    respond(ctx, NO_DATE, GOOD)  # first reply misses the date -> retried once
    o = env.post(f"/api/followups/{due}/draft").json()
    draft = o["due"][0]["draft"]
    assert "27 November 2026" in draft["body"] and "Python Developer" in draft["subject"]
    calls = [c for c in prompts(ctx) if "-p" in c["argv"]]
    assert len(calls) == 2 and "say the date the candidate applied (27 November 2026)" in calls[1]["stdin"]
    assert "<<<UNTRUSTED JOB" in calls[0]["stdin"] and "Asha Patil" in calls[0]["stdin"]
    assert calls[0]["argv"][calls[0]["argv"].index("--model") + 1] == "haiku"

    o = env.post(f"/api/followups/{due}/sent").json()
    assert o["due"] == []  # max 1 follow-up reached
    job = env.get(f"/api/jobs/{due}").json()
    assert job["application"]["status"] == "Followed up" and job["application"]["followups_sent"] == 1
    with ctx.sf() as s:
        assert s.scalar(select(Message.sent_at).where(Message.job_id == due)) is not None
    assert env.post(f"/api/followups/{soon}/sent").status_code == 200  # recorded even before due
    assert env.post(f"/api/followups/{due}/sent").status_code == 200  # still Followed up -> counts again
    assert env.post(f"/api/followups/{add_applied(ctx, status='Rejected')}/sent").status_code == 409


def test_run_drafts_due_followups_once(env):
    ctx = env.ctx
    a = add_applied(ctx, days_ago=6)
    b = add_applied(ctx, days_ago=6)  # same applied date as the canned draft (27 November)
    respond(ctx, GOOD)
    run_id = ctx.runs.run_now_blocking()
    with ctx.sf() as s:
        run = s.get(Run, run_id)
        drafts = s.scalars(select(Message.job_id).where(Message.kind == "followup")).all()
    assert run.stats["followups"] == {"due": 2, "drafted": 2, "failed": 0, "stopped": None}
    assert sorted(drafts) == sorted([a, b])
    ctx.runs.run_now_blocking()  # a second run does not draft again
    with ctx.sf() as s:
        assert len(s.scalars(select(Message).where(Message.kind == "followup")).all()) == 2


def test_followups_stop_at_usage_limit(env):
    ctx = env.ctx
    add_applied(ctx)
    add_applied(ctx)
    respond(ctx, {"result": "You've hit your usage limit", "is_error": True})
    run_id = ctx.runs.run_now_blocking()
    with ctx.sf() as s:
        fu = s.get(Run, run_id).stats["followups"]
    assert fu["drafted"] == 0 and "usage limit" in fu["stopped"]
    assert len([c for c in prompts(ctx) if "-p" in c["argv"]]) == 1  # stopped, not retried


# ---- scheduler, catch-up, run lock -----------------------------------------------------------------

def test_scheduled_time_today():
    assert scheduled_time_today(NOW, "08:00", "Asia/Kolkata") == datetime(2026, 12, 3, 2, 30, tzinfo=timezone.utc)


def add_run(ctx, started, status="done", trigger="scheduled"):
    with ctx.sf.begin() as s:
        s.add(Run(trigger=trigger, status=status, started_at=started, stats={}, errors=[]))


@pytest.mark.parametrize("runs, now, missed", [
    ([], NOW, True),                                                        # 09:30 IST, nothing ran
    ([], NOW - timedelta(hours=2), False),                                  # 07:30 IST, not due yet
    ([(NOW - timedelta(minutes=30), "done", "scheduled")], NOW, False),     # ran at 09:00
    ([(NOW - timedelta(hours=3), "done", "manual")], NOW, True),            # 06:30 manual run is before 08:00
    ([(NOW - timedelta(minutes=50), "interrupted", "scheduled")], NOW, True),
    ([(NOW - timedelta(minutes=50), "failed", "scheduled")], NOW, True),
    ([(NOW - timedelta(minutes=50), "done", "retry")], NOW, True),          # a retry run does not count
    ([(NOW - timedelta(minutes=5), "running", "manual")], NOW, False),
])
def test_run_missed(env, runs, now, missed):
    for started, status, trigger in runs:
        add_run(env.ctx, started, status, trigger)
    assert run_missed(env.ctx, now) is missed


def test_catch_up_starts_one_run(env):
    ctx = env.ctx
    run_id = ctx.scheduler.catch_up()
    assert run_id is not None
    for _ in range(200):
        if not ctx.runs.busy:
            break
        time.sleep(0.02)
    with ctx.sf() as s:
        assert s.get(Run, run_id).trigger == "catchup"
    assert ctx.scheduler.catch_up() is None  # today's run now exists


def test_scheduled_run_skipped_while_another_runs(env):
    ctx = env.ctx
    ctx.runs._lock.acquire()
    try:
        assert ctx.scheduler.scheduled_run() is None
        with pytest.raises(RunInProgress):
            ctx.runs.start("manual")
        assert env.post("/api/runs").status_code == 409
        assert env.post("/api/scoring/retry").status_code == 409
    finally:
        ctx.runs._lock.release()


def test_run_lock_under_concurrent_starts(env):
    ctx = env.ctx
    started, refused = [], []
    gate = threading.Barrier(8)

    def go():
        gate.wait()
        try:
            started.append(ctx.runs.start("manual"))
        except RunInProgress:
            refused.append(1)

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(started) == 1 and len(refused) == 7
    for _ in range(200):
        if not ctx.runs.busy:
            break
        time.sleep(0.02)


def test_scheduler_follows_settings(env):
    ctx = env.ctx
    ctx.scheduler.start()
    try:
        nxt = ctx.scheduler.next_run_at()
        assert nxt.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%H:%M") == "08:00"
        s = env.get("/api/settings").json()
        s["general"]["run_time"] = "07:15"
        env.put("/api/settings", json=s)
        nxt = ctx.scheduler.next_run_at()
        assert nxt.astimezone(timezone(timedelta(hours=5, minutes=30))).strftime("%H:%M") == "07:15"
        assert ctx.scheduler._sched.get_job(JOB_ID).misfire_grace_time == 12 * 3600
        assert env.get("/api/schedule").json()["run_time"] == "07:15"
    finally:
        ctx.scheduler.shutdown()
