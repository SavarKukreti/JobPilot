"""Phase 4: Node 2 scoring (batching, validation + retry, usage limit), ranking, Today,
Tracker, statuses, full JD re-score, Paste a job, CSV, Retry. Fake `claude`, no network."""

import json
import stat
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from jobpilot.context import AppContext
from jobpilot.main import create_app
from jobpilot.models import Application, Job, PromptVersion, Resume, ResumeVersion, Role, Run, Score
from jobpilot.paths import AppPaths
from jobpilot.pipeline.node2 import rank_day, text_red_flags

NOW = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)  # 09:30 IST
FAKE_SRC = Path(__file__).with_name("fake_claude.py")
MASTER = {"name": "Asha Patil", "skills": [{"category": "Languages", "items": ["Python", "SQL"]}]}
AUTO = {"auto_score": {"default": 60, "by_title": {}}}


class Fake:
    def __init__(self, cfg: Path):
        self.cfg = cfg

    def respond(self, *responses):
        (self.cfg / "fake_responses.json").write_text(json.dumps(list(responses)))
        (self.cfg / "fake_counter").unlink(missing_ok=True)

    def prompts(self) -> list[dict]:
        f = self.cfg / "fake_calls.jsonl"
        calls = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
        return [c for c in calls if "-p" in c["argv"]]


def _setup(ctx: AppContext, tmp: Path) -> Fake:
    exe = tmp / "bin" / "claude"
    exe.parent.mkdir(parents=True, exist_ok=True)
    exe.write_text(f"#!{sys.executable}\n" + FAKE_SRC.read_text())
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
    s = ctx.settings.get()
    s.claude.cli_path = str(exe)
    ctx.settings.save(s)
    ctx.now = lambda: NOW
    with ctx.sf.begin() as db:
        db.execute(delete(Role))
        r = Resume(name="Py", original_filename="p.pdf", stored_file="p.pdf", file_type="pdf", file_sha256="0" * 64,
                   extracted_text="t", status="ready", active_version=1)
        db.add(r)
        db.flush()
        db.add(ResumeVersion(resume_id=r.id, version=1, master_json=MASTER, source="edited"))
        db.add(Role(id=1, name="Python", keywords=["python developer"], resume_id=r.id, sort_order=0))
        db.add(Role(id=2, name="Data", keywords=["data analyst"], resume_id=r.id, sort_order=1))
        db.add(Role(id=3, name="BI", keywords=["power bi"], resume_id=None, sort_order=2))
    return Fake(ctx.paths.claude_config_dir)


@pytest.fixture
def env(tmp_path):
    ctx = AppContext.create(AppPaths(tmp_path / "data"))
    return ctx, _setup(ctx, tmp_path)


_n = 0


def add_job(ctx, title="Python Developer", role_id=1, hours_ago=1, desc="Freshers welcome. Python, SQL.",
            source="adzuna", city="Mumbai", company=None, status="New"):
    global _n
    _n += 1
    with ctx.sf.begin() as s:
        j = Job(source=source, source_id=f"s{_n}", url=f"https://x/{_n}", title=title, company=company or f"Co {_n}",
                location=city, city=city, posted_at=NOW - timedelta(hours=hours_ago), description=desc,
                dedupe_key=f"k{_n}", role_id=role_id, score_status="pending", status="New",
                first_seen_at=NOW - timedelta(hours=hours_ago))
        s.add(j)
        s.flush()
        s.add(Application(job_id=j.id, status=status, notes="", followups_sent=0))
        return j.id


def job(ctx, jid) -> Job:
    with ctx.sf() as s:
        return s.get(Job, jid)


# ---- batching ------------------------------------------------------------------------------

def test_batches_of_up_to_10_per_role(env):
    ctx, fake = env
    py = [add_job(ctx, role_id=1) for _ in range(23)]
    da = [add_job(ctx, "Data Analyst", role_id=2) for _ in range(4)]
    fake.respond(AUTO)
    res = ctx.scorer.score(ctx.scorer.pending_ids(), run_id=None)
    sizes = [len([ln for ln in c["stdin"].splitlines() if ln.startswith("job_id: J")]) for c in fake.prompts()]
    assert sizes == [10, 10, 3, 4] and res.calls == 4 and res.scored == 27
    assert all(job(ctx, i).score_status == "scored" and job(ctx, i).score == 60 for i in py + da)
    p = fake.prompts()[0]
    assert "<<<UNTRUSTED JOBS" in p["stdin"] and "<<<UNTRUSTED RESUME" in p["stdin"] and "SHORT SNIPPET ONLY" in p["stdin"]
    assert p["argv"][p["argv"].index("--model") + 1] == "haiku"
    with ctx.sf() as s:
        sc = s.get(Score, job(ctx, py[0]).latest_score_id)
    assert (sc.based_on, sc.matched_skills, sc.fresher_fit, sc.resume_version) == ("snippet", ["Python"], "yes", 1)


def test_batch_size_setting(env):
    ctx, fake = env
    s = ctx.settings.get()
    s.general.batch_size = 5
    ctx.settings.save(s)
    for _ in range(12):
        add_job(ctx)
    fake.respond(AUTO)
    assert ctx.scorer.score(ctx.scorer.pending_ids(), run_id=None).calls == 3


# ---- validation + retry ---------------------------------------------------------------------

def test_invalid_reply_retried_once_then_scored(env):
    ctx, fake = env
    jid = add_job(ctx)
    fake.respond({"result": "I think these jobs are great!"}, AUTO)
    res = ctx.scorer.score([jid], run_id=None)
    assert res.scored == 1 and res.calls == 2
    assert "could not be used" in fake.prompts()[1]["stdin"]


def test_bad_batch_needs_review_others_continue(env):
    ctx, fake = env
    a = [add_job(ctx, role_id=1) for _ in range(2)]
    b = add_job(ctx, "Data Analyst", role_id=2)
    only_j1 = {"result": json.dumps({"scores": [{"job_id": "J1", "score": 50, "fresher_fit": "yes",
                                                  "location_fit": "yes", "reason": "ok"}]})}
    fake.respond(only_j1, only_j1, AUTO)  # role 1 batch is missing J2 twice; role 2 batch fine
    res = ctx.scorer.score(ctx.scorer.pending_ids(), run_id=None)
    assert (res.needs_review, res.scored, res.calls) == (2, 1, 3)
    assert {job(ctx, i).score_status for i in a} == {"needs_review"} and job(ctx, b).score_status == "scored"
    assert "missing ['J2']" in job(ctx, a[0]).score_detail


def test_reply_schema_rules(env):
    ctx, fake = env
    jid = add_job(ctx)
    long_reason = " ".join(["word"] * 40)
    bad = {"result": json.dumps({"scores": [{"job_id": "J1", "score": 140, "fresher_fit": "yes", "location_fit": "yes",
                                             "reason": "x"}]})}
    good = {"result": json.dumps({"scores": [{"job_id": "J1", "score": 77, "fresher_fit": "unclear",
                                              "location_fit": "yes", "reason": long_reason, "red_flags": None}]})}
    fake.respond(bad, good)
    ctx.scorer.score([jid], run_id=None)
    with ctx.sf() as s:
        sc = s.get(Score, job(ctx, jid).latest_score_id)
    assert sc.score == 77 and len(sc.reason.split()) == 25 and sc.red_flags == []


# ---- usage limit -------------------------------------------------------------------------------

def test_usage_limit_stops_and_retry_resumes(env):
    ctx, fake = env
    ids = [add_job(ctx) for _ in range(25)]  # 3 batches
    fake.respond(AUTO, {"result": "You've hit your usage limit · resets 2pm", "is_error": True})
    run_id = ctx.runs.run_now_blocking("manual")
    with ctx.sf() as s:
        run = s.get(Run, run_id)
    assert len(fake.prompts()) == 2  # no retry after the limit, third batch never sent
    statuses = [job(ctx, i).score_status for i in ids]
    assert statuses.count("scored") == 10 and statuses.count("waiting_for_claude_limit") == 15
    assert run.scored == 10 and run.stats["scoring"]["waiting_for_claude_limit"] == 15
    assert "usage limit" in run.stats["scoring"]["stopped"] and run.status == "done_with_errors"

    fake.respond(AUTO)
    retry = ctx.runs.run_now_blocking("retry")
    with ctx.sf() as s:
        r2 = s.get(Run, retry)
    assert r2.trigger == "retry" and r2.fetched == 0 and r2.scored == 15
    assert all(job(ctx, i).score_status == "scored" for i in ids)


def test_role_without_ready_resume_waits_without_calls(env):
    ctx, fake = env
    jid = add_job(ctx, "Power BI Analyst", role_id=3)
    fake.respond(AUTO)
    res = ctx.scorer.score([jid], run_id=None)
    assert res.no_resume == 1 and res.calls == 0 and fake.prompts() == []
    assert "no approved resume" in job(ctx, jid).score_detail
    with ctx.sf.begin() as s:
        s.get(Role, 3).resume_id = s.scalar(select(Resume.id))
    assert ctx.scorer.score(ctx.scorer.pending_ids(), run_id=None).scored == 1


# ---- ranking ------------------------------------------------------------------------------------

def test_rank_top_n_today(env):
    ctx, fake = env
    ids = [add_job(ctx, f"Job {k}") for k in range(10)]
    skipped = add_job(ctx, "Job skipped", status="Skipped")
    old = add_job(ctx, "Job old", hours_ago=30)  # found yesterday (IST)
    manual = add_job(ctx, "Job manual", source="manual")
    fake.respond({"auto_score": {"default": 10, "by_title": {**{f"Job {k}": 50 + k for k in range(10)},
                                                              "Job skipped": 99, "Job old": 99, "Job manual": 99}}})
    ctx.scorer.score(ctx.scorer.pending_ids(), run_id=None)
    top = rank_day(ctx, NOW)
    assert top == list(reversed(ids))[:7]
    assert [job(ctx, i).top_rank for i in top] == [1, 2, 3, 4, 5, 6, 7]
    assert all(job(ctx, i).top_rank is None for i in (skipped, old, manual))
    assert job(ctx, top[0]).top_date == "2026-12-03"


def test_text_red_flags():
    assert text_red_flags("Pay a registration fee of Rs 2000") == ["Mentions a fee or deposit"]
    assert text_red_flags("2 year service bond, penalty 1 lakh") == ["Mentions a bond or service agreement", "Mentions a penalty"]
    assert text_red_flags("Great team, Python") == []


def test_red_flag_backstop_added_to_score(env):
    ctx, fake = env
    jid = add_job(ctx, desc="Fresher Python developer. Registration fee Rs 1500 payable at joining.")
    fake.respond(AUTO)
    ctx.scorer.score([jid], run_id=None)
    with ctx.sf() as s:
        flags = s.get(Score, job(ctx, jid).latest_score_id).red_flags
    assert flags == ["Mentions a fee or deposit (found by JobPilot's text check)"]


def test_default_prompt_upgrade_respects_edits(tmp_path):
    ctx = AppContext.create(AppPaths(tmp_path / "d"))
    with ctx.sf.begin() as s:
        s.execute(delete(PromptVersion).where(PromptVersion.name.in_(["score_jobs", "followup"])))
        s.add(PromptVersion(name="score_jobs", version=1, content="old default {{role}} {{cities}} {{resume}} {{jobs}}",
                            source="default", is_active=True))
        s.add(PromptVersion(name="followup", version=1, content="mine {{candidate_name}} {{applied_date}} {{job}}",
                            source="user", is_active=True))
    assert ctx.prompts.upgrade_defaults() == ["score_jobs"]
    assert ctx.prompts.active("score_jobs").version == 2 and ctx.prompts.active("followup").content.startswith("mine")


# ---- API: Today, Tracker, statuses, full JD, Paste a job, CSV, Retry ----------------------------------

@pytest.fixture
def api(tmp_path):
    app = create_app(tmp_path / "api", startup_check=False, log_to_file=False, scheduler=False,
                     http_transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        ctx = app.state.ctx
        fake = _setup(ctx, tmp_path)
        tc.ctx, tc.fake = ctx, fake
        yield tc


def wait_scored(ctx, jid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        st = job(ctx, jid).score_status
        if st not in ("pending", "scoring"):
            return st
        time.sleep(0.05)
    raise AssertionError("not scored")


def test_today_and_status_flow(api):
    ctx = api.ctx
    api.fake.respond({"auto_score": {"default": 40, "by_title": {"Python Developer": 91}}})
    best = add_job(ctx, "Python Developer")
    other = add_job(ctx, "Data Analyst", role_id=2)
    ctx.runs.run_now_blocking("retry")
    t = api.get("/api/today").json()
    assert t["date"] == "2026-12-03" and [x["id"] for x in t["top"]] == [best, other]
    card = t["top"][0]
    assert card["score"] == 91 and card["latest_score"]["based_on"] == "snippet" and card["application"]["status"] == "New"

    r = api.put(f"/api/jobs/{best}/status", json={"status": "Applied"}).json()
    assert r["application"]["status"] == "Applied" and r["application"]["applied_at"].startswith("2026-12-03T04:00")
    r = api.post(f"/api/jobs/{best}/replied").json()
    assert r["application"]["status"] == "Replied" and r["application"]["replied_at"]
    assert api.put(f"/api/jobs/{best}/status", json={"status": "Hired"}).status_code == 422
    assert api.put(f"/api/jobs/{other}/notes", json={"notes": "Asked a friend for a referral"}).json()["application"]["notes"]
    assert api.put(f"/api/jobs/{other}/status", json={"status": "Skipped"}).status_code == 200


def test_full_description_rescore(api):
    ctx = api.ctx
    api.fake.respond(AUTO)
    jid = add_job(ctx)
    ctx.scorer.score([jid], run_id=None)
    r = api.put(f"/api/jobs/{jid}/full-description", json={"text": "Full JD: Python, FastAPI, 0-1 years. " * 5})
    assert r.status_code == 202
    assert wait_scored(ctx, jid) == "scored"
    d = api.get(f"/api/jobs/{jid}").json()
    assert d["latest_score"]["based_on"] == "full_description" and len(d["score_history"]) == 2
    assert "FULL DESCRIPTION" in api.fake.prompts()[-1]["stdin"]


def test_paste_a_job(api):
    ctx = api.ctx
    api.fake.respond(AUTO)
    body = {"url": "https://www.linkedin.com/jobs/view/123456/", "title": "Junior Python Developer",
            "company": "Acme", "city": "Mumbai", "role_id": 1,
            "description": "We are hiring freshers for a Python developer role. FastAPI, SQL, Git. Mumbai office. " * 2}
    r = api.post("/api/jobs/manual", json=body)
    assert r.status_code == 201
    jid = r.json()["id"]
    assert r.json()["source"] == "manual" and r.json()["application"]["status"] == "New"
    assert wait_scored(ctx, jid) == "scored"
    assert api.get(f"/api/jobs/{jid}").json()["latest_score"]["based_on"] == "full_description"
    dup = api.post("/api/jobs/manual", json=body)
    assert dup.status_code == 409 and dup.json()["detail"]["job_id"] == jid
    assert api.post("/api/jobs/manual", json={**body, "url": "linkedin.com/x"}).status_code == 422
    assert api.post("/api/jobs/manual", json={**body, "url": "https://y/1", "description": "short"}).status_code == 422
    assert api.post("/api/jobs/manual", json={**body, "url": "https://y/2", "title": "Other", "role_id": 99}).status_code == 422
    t = api.get("/api/today").json()
    assert [x["id"] for x in t["added_by_you"]] == [jid] and t["top"] == []  # not ranked into the top


def test_tracker_filters_sort_and_csv(api):
    ctx = api.ctx
    api.fake.respond({"auto_score": {"default": 50, "by_title": {"A": 90, "B": 70}}})
    a = add_job(ctx, "A", city="Thane", company="=HYPERLINK(\"evil\")")
    b = add_job(ctx, "B", role_id=2, source="jooble")
    c = add_job(ctx, "C", hours_ago=50)
    ctx.scorer.score(ctx.scorer.pending_ids(), run_id=None)
    api.put(f"/api/jobs/{b}/status", json={"status": "Applied"})

    ids = lambda **p: [x["id"] for x in api.get("/api/jobs", params=p).json()["items"]]  # noqa: E731
    assert ids() == [a, b, c]
    assert ids(sort="score", direction="asc") == [c, b, a]
    assert ids(status="Applied") == [b] and ids(status=["New", "Applied"]) == [a, b, c]
    assert ids(city="Thane") == [a] and ids(source="jooble") == [b] and ids(role_id=2) == [b]
    assert ids(score_min=60) == [a, b] and ids(score_max=60) == [c]
    assert ids(date_from="2026-12-03") == [a, b] and ids(date_to="2026-12-01") == [c]
    assert ids(q="hyperlink") == [a]
    assert api.get("/api/jobs", params={"limit": 1}).json()["total"] == 3

    r = api.get("/api/jobs/export.csv")
    assert r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"]
    text = r.content.decode("utf-8-sig")
    lines = text.splitlines()
    assert lines[0].startswith("id,title,company,city")
    assert len(lines) == 4 and "'=HYPERLINK" in text  # formula neutralised
    assert api.get("/api/jobs/export.csv", params={"status": "Applied"}).content.decode("utf-8-sig").count("\n") == 2


def test_retry_endpoint(api):
    ctx = api.ctx
    api.fake.respond(AUTO)
    add_job(ctx)
    ctx.runs._lock.acquire()
    try:
        assert api.post("/api/scoring/retry").status_code == 409
    finally:
        ctx.runs._lock.release()
    assert api.post("/api/scoring/retry").status_code == 202
    for _ in range(200):
        if not ctx.runs.busy:
            break
        time.sleep(0.05)
    with ctx.sf() as s:
        assert s.scalar(select(func.count()).select_from(Score)) == 1


def test_phase2_jobs_get_applications_on_startup(tmp_path):
    paths = AppPaths(tmp_path / "old")
    c = AppContext.create(paths)
    with c.sf.begin() as s:
        s.add(Job(source="adzuna", source_id="1", url="u", title="t", company="c", location="Mumbai", city="Mumbai",
                  posted_at=NOW, description="d", dedupe_key="k", status="New"))
    c2 = AppContext.create(paths)
    with c2.sf() as s:
        assert s.scalar(select(Application.status)) == "New"
