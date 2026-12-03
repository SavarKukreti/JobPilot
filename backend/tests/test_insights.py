"""Phase 7: weekly report (stats in code + Claude summary) and Teach node 2 (suggest, accept,
reject, stale, roll back), weekly schedule and catch-up. Fake `claude`; no network."""

import json
import stat
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from jobpilot.insights import band, message_type, week_bounds
from jobpilot.main import create_app
from jobpilot.models import Application, Job, Message, Role, Score, TeachSuggestion, WeeklyReport

NOW = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)  # Thursday 09:30 IST
IST = timezone(timedelta(hours=5, minutes=30))
FAKE_SRC = Path(__file__).with_name("fake_claude.py")

SUMMARY = {"result": json.dumps({"summary": "Python roles from Adzuna replied most, mainly where the score was 80 or more.",
                                 "highlights": ["2 of 3 high-score applications got a reply"]})}
FIND = "- Location: up to 10 (inside the accepted cities, on-site or hybrid)"
TEACH = {"result": json.dumps({"suggestions": [
    {"type": "rubric", "change": "Give more weight to location.", "find": FIND,
     "replace": "- Location: up to 15 (inside the accepted cities, on-site or hybrid; Andheri and Powai count fully)",
     "reason": "Both interviews were in Andheri."},
    {"type": "prompt", "change": "Mention Power BI.", "find": "Red flags:", "replace": "Red flags (check twice):",
     "reason": "BI jobs with fees got no reply."},
]})}
BAD_TEACH = {"result": json.dumps({"suggestions": [
    {"type": "rubric", "change": "x x x", "find": "text that is not in the prompt", "replace": "y", "reason": "because"}]})}


# ---- pure helpers -------------------------------------------------------------------------------

def test_band_and_message_type():
    assert [band(s) for s in (100, 80, 79, 65, 50, 49, 0, None)] == ["80-100", "80-100", "65-79", "65-79", "50-64", "0-49", "0-49", "Not scored"]
    assert message_type({"linkedin", "email"}) == "LinkedIn note and email"
    assert message_type({"email"}) == "Email" and message_type(set()) == "No draft copied"


@pytest.mark.parametrize("now, end", [
    (NOW, datetime(2026, 11, 29, 20, 0, tzinfo=IST)),                                  # Thursday -> last Sunday
    (datetime(2026, 12, 6, 21, 0, tzinfo=IST), datetime(2026, 12, 6, 20, 0, tzinfo=IST)),  # Sunday after 20:00
    (datetime(2026, 12, 6, 19, 0, tzinfo=IST), datetime(2026, 11, 29, 20, 0, tzinfo=IST)),  # Sunday before 20:00
])
def test_week_bounds(now, end):
    start, e = week_bounds(now, "Asia/Kolkata")
    assert e == end and start == datetime.combine((end - timedelta(days=6)).date(), datetime.min.time(), tzinfo=e.tzinfo)


# ---- fixtures ---------------------------------------------------------------------------------------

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
            db.add(Role(id=1, name="Python", keywords=["python developer"], sort_order=0))
            db.add(Role(id=2, name="Data", keywords=["data analyst"], sort_order=1))
        tc.ctx = ctx
        yield tc


def respond(ctx, **route):
    cfg = ctx.paths.claude_config_dir
    (cfg / "fake_responses.json").write_text(json.dumps([{"route": route}]))
    for f in cfg.glob("fake_counter*"):
        f.unlink()


def prompts(ctx, contains=""):
    f = ctx.paths.claude_config_dir / "fake_calls.jsonl"
    calls = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    return [c for c in calls if "-p" in c["argv"] and contains in c["stdin"]]


_n = 0


def applied(ctx, *, role=1, source="adzuna", score=85, status="Applied", days_ago=3, replied=False, copied=()):
    global _n
    _n += 1
    at = NOW - timedelta(days=days_ago)
    with ctx.sf.begin() as s:
        j = Job(source=source, source_id=f"i{_n}", url=f"https://x/i{_n}", title=f"Job {_n}", company=f"Co {_n}",
                location="Andheri, Mumbai", city="Mumbai", posted_at=at, description="d", dedupe_key=f"ik{_n}", role_id=role,
                status="New", score_status="scored", score=score, first_seen_at=at)
        s.add(j)
        s.flush()
        sc = Score(job_id=j.id, score=score, matched_skills=["Python"], missing_skills=["Docker"], fresher_fit="yes",
                   location_fit="yes", red_flags=[], reason="ok", based_on="snippet", model="haiku", prompt_version=1)
        s.add(sc)
        s.flush()
        j.latest_score_id = sc.id
        s.add(Application(job_id=j.id, status=status, applied_at=at if status != "New" else None, notes="",
                          followups_sent=0, replied_at=at + timedelta(days=2) if replied else None))
        for kind in copied:
            s.add(Message(job_id=j.id, kind=kind, body="draft", copied_at=at))
        return j.id


def seed(ctx):
    applied(ctx, score=90, replied=True, status="Replied", copied=("email",))              # this week
    applied(ctx, score=85, status="Interview", copied=("linkedin", "email"))               # this week, counts as reply
    applied(ctx, score=82, days_ago=2)                                                     # this week, no reply
    applied(ctx, role=2, source="jooble", score=55, days_ago=10, copied=("linkedin",))     # last week, no reply
    applied(ctx, role=2, source="jooble", score=60, days_ago=12, replied=True, status="Replied")
    applied(ctx, score=40, status="New")                                                   # never applied: ignored
    applied(ctx, score=70, status="Skipped")                                               # ignored


# ---- stats + report ------------------------------------------------------------------------------------

def test_stats_breakdowns(env):
    ctx = env.ctx
    seed(ctx)
    o = env.get("/api/insights").json()
    week, total = o["this_week"]["week"], o["this_week"]["all_time"]
    assert (week["applied"], week["replied"], week["interviews"]) == (3, 2, 1)
    assert (total["applied"], total["replied"], total["rate"]) == (5, 3, 0.6)
    by = lambda rows: {r["key"]: (r["applied"], r["replied"]) for r in rows}  # noqa: E731
    assert by(total["by_role"]) == {"Python": (3, 2), "Data": (2, 1)}
    assert by(total["by_source"]) == {"Adzuna": (3, 2), "Jooble": (2, 1)}
    assert by(total["by_score_band"]) == {"80-100": (3, 2), "50-64": (2, 1)}
    assert [r["key"] for r in total["by_score_band"]] == ["80-100", "50-64"]  # band order
    assert by(total["by_message_type"]) == {"Email": (1, 1), "LinkedIn note and email": (1, 1),
                                            "No draft copied": (2, 1), "LinkedIn note": (1, 0)}
    assert total["avg_days_to_reply"] == 2.0


def test_report_with_summary_and_teach(env):
    ctx = env.ctx
    seed(ctx)
    respond(ctx, weekly=SUMMARY, teach=TEACH)
    o = env.post("/api/insights/report").json()
    rep = o["reports"][0]
    assert rep["summary_status"] == "ok" and rep["summary"].startswith("Python roles") and rep["trigger"] == "manual"
    call = prompts(ctx, "job-search numbers")[0]
    assert "<<<UNTRUSTED STATS" in call["stdin"] and call["argv"][call["argv"].index("--model") + 1] == "sonnet"
    teach = prompts(ctx, "improving the job-scoring prompt")[0]
    assert "<<<UNTRUSTED OUTCOMES" in teach["stdin"] and '"outcome": "interview"' in teach["stdin"]
    assert [s["status"] for s in o["suggestions"]] == ["pending", "pending"]
    assert o["suggestions"][0]["report_id"] == rep["id"]


def test_not_enough_data_makes_no_calls(env):
    ctx = env.ctx
    applied(ctx)
    respond(ctx, weekly=SUMMARY, teach=TEACH)
    rep = env.post("/api/insights/report").json()["reports"][0]
    assert rep["summary_status"] == "not_enough_data" and prompts(ctx) == []
    assert env.post("/api/insights/teach").json()["teach"]["status"] == "not_enough_data"


def test_usage_limit_in_report(env):
    ctx = env.ctx
    seed(ctx)
    respond(ctx, weekly={"result": "You've hit your usage limit", "is_error": True}, teach=TEACH)
    rep = env.post("/api/insights/report").json()["reports"][0]
    assert rep["summary_status"] == "waiting_for_claude_limit"
    assert len(prompts(ctx)) == 1  # not retried, Teach node 2 not attempted


def test_scheduled_report_covers_last_week(env):
    ctx = env.ctx
    seed(ctx)
    respond(ctx, weekly=SUMMARY, teach=TEACH)
    rid = ctx.insights.make_report("scheduled", teach=False)
    with ctx.sf() as s:
        rep = s.get(WeeklyReport, rid)
    assert rep.period_end == datetime(2026, 11, 29, 14, 30, tzinfo=timezone.utc)  # Sunday 20:00 IST
    assert rep.stats["week"]["applied"] == 1  # only the job applied 10 days ago falls in Mon 23 - Sun 29 Nov
    assert ctx.insights.weekly_missed() is False


# ---- Teach node 2 --------------------------------------------------------------------------------------

def test_teach_accept_reject_rollback(env):
    ctx = env.ctx
    seed(ctx)
    respond(ctx, teach=TEACH)
    o = env.post("/api/insights/teach").json()
    assert o["teach"] == {"status": "ok", "count": 2}
    assert env.post("/api/insights/teach").json()["teach"] == {"status": "ok", "count": 0}  # same edits not stored twice
    loc, red = sorted(o["suggestions"], key=lambda x: x["id"])
    v_before = ctx.prompts.active("score_jobs").version

    o = env.post(f"/api/insights/suggestions/{loc['id']}/accept").json()
    active = ctx.prompts.active("score_jobs")
    assert active.version == v_before + 1 and active.source == "teach" and "up to 15" in active.content
    assert FIND not in active.content and "Teach node 2" in active.note
    assert next(s for s in o["suggestions"] if s["id"] == loc["id"])["applied_version"] == active.version
    assert env.post(f"/api/insights/suggestions/{loc['id']}/accept").status_code == 409  # already decided

    o = env.post(f"/api/insights/suggestions/{red['id']}/reject").json()
    assert next(s for s in o["suggestions"] if s["id"] == red["id"])["status"] == "rejected"
    assert "Red flags (check twice)" not in ctx.prompts.active("score_jobs").content

    o = env.post("/api/insights/scoring-prompt/rollback", json={"version": v_before}).json()
    assert ctx.prompts.active("score_jobs").version == v_before and FIND in ctx.prompts.active("score_jobs").content
    assert [v["version"] for v in o["scoring_prompt_versions"] if v["is_active"]] == [v_before]
    assert env.post("/api/insights/scoring-prompt/rollback", json={"version": 99}).status_code == 404


def test_teach_suggestion_goes_stale(env):
    ctx = env.ctx
    seed(ctx)
    respond(ctx, teach=TEACH)
    env.post("/api/insights/teach")
    sug = env.get("/api/insights").json()["suggestions"][-1]
    current = ctx.prompts.active("score_jobs").content
    ctx.prompts.save("score_jobs", current.replace(FIND, "- Location: up to 12 (my own edit)"))  # you edited it meanwhile
    target = next(s for s in env.get("/api/insights").json()["suggestions"] if s["find"] == FIND)
    r = env.post(f"/api/insights/suggestions/{target['id']}/accept")
    assert r.status_code == 409 and "changed since" in r.json()["detail"]
    with ctx.sf() as s:
        assert s.get(TeachSuggestion, target["id"]).status == "stale"
    assert sug["status"] == "pending"


def test_teach_rejects_unapplicable_suggestions(env):
    ctx = env.ctx
    seed(ctx)
    respond(ctx, teach=[BAD_TEACH, BAD_TEACH])
    o = env.post("/api/insights/teach").json()
    assert o["teach"]["status"] == "needs_review" and "not copied exactly" in o["teach"]["detail"]
    assert len(prompts(ctx, "improving the job-scoring prompt")) == 2
    with ctx.sf() as s:
        assert s.scalar(select(func.count()).select_from(TeachSuggestion)) == 0


# ---- schedule ------------------------------------------------------------------------------------------

def test_weekly_job_is_sunday_evening(env):
    ctx = env.ctx
    ctx.scheduler.start()
    try:
        nxt = ctx.scheduler.next_run_at("weekly-report").astimezone(IST)
        assert nxt.weekday() == 6 and nxt.strftime("%H:%M") == "20:00"
        assert env.get("/api/insights").json()["next_report_at"]
    finally:
        ctx.scheduler.shutdown()


def test_weekly_catch_up_only_with_applications(env):
    ctx = env.ctx
    respond(ctx, weekly=SUMMARY, teach=TEACH)
    ctx.scheduler.catch_up()
    for _ in range(100):
        if not ctx.runs.busy:
            break
        import time
        time.sleep(0.02)
    with ctx.sf() as s:
        assert s.scalar(select(func.count()).select_from(WeeklyReport)) == 0  # nothing applied yet
    seed(ctx)
    ctx.scheduler.catch_up()
    for _ in range(100):
        if not ctx.runs.busy:
            break
        import time
        time.sleep(0.02)
    with ctx.sf() as s:
        assert s.scalar(select(WeeklyReport.trigger)) == "catchup"
