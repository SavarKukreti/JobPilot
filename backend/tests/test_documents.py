"""Phase 5: resume truth check, tailoring, verification, DOCX/PDF, approval, messages,
usage limit and run integration. Fake `claude` and fake `soffice`; no network."""

import copy
import io
import json
import stat
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import docx
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from jobpilot.documents.render import render_docx
from jobpilot.documents.truth import check, line_paths, lock_identity
from jobpilot.main import create_app
from jobpilot.models import Application, Document, Job, Message, Resume, ResumeVersion, Role, Run

NOW = datetime(2026, 12, 3, 4, 0, tzinfo=timezone.utc)
FAKE_SRC = Path(__file__).with_name("fake_claude.py")

MASTER = {
    "name": "Asha Patil",
    "contact": {"email": "asha@example.com", "phone": "+91 98765 43210", "location": "Mumbai",
                "linkedin": "linkedin.com/in/asha", "github": None, "portfolio": None},
    "summary": None,
    "skills": [{"category": "Languages", "items": ["Python", "SQL", "JavaScript"]},
               {"category": "Frameworks", "items": ["FastAPI", "Django"]}],
    "education": [{"institution": "University of Mumbai", "degree": "B.Tech", "field": "Computer Engineering",
                   "start": "2022", "end": "2026", "grade": "CGPA 8.4", "location": None}],
    "experience": [{"title": "Python Intern", "company": "Acme Labs", "location": None, "start": "Jun 2025", "end": "Aug 2025",
                    "bullets": ["Automated weekly sales reports with pandas, saving 6 hours a week",
                                "Built a Flask dashboard used by 3 teams"]}],
    "projects": [{"name": "JobBoard API", "tech": ["FastAPI", "PostgreSQL"], "link": None,
                  "bullets": ["Built a REST API serving 2,000 requests per day"]}],
    "certifications": [], "achievements": [], "other_sections": [],
}

GOOD = copy.deepcopy(MASTER)
GOOD["skills"] = [{"category": "Backend", "items": ["Python", "FastAPI", "Django", "SQL"]}]
GOOD["experience"][0]["bullets"] = ["Saved 6 hours a week by automating weekly sales reports with pandas",
                                    "Built a Flask dashboard used by 3 teams"]
GOOD["contact"]["email"] = "changed@evil.example"  # must be overridden by the master

BAD = copy.deepcopy(MASTER)
BAD["skills"][0]["items"].append("Kubernetes")
BAD["projects"][0]["bullets"][0] = "Built a REST API serving 5,000 requests per day"
BAD["experience"][0]["end"] = "Sep 2025"
BAD["experience"].append({"title": "Software Engineer", "company": "Google", "location": None, "start": "2024",
                          "end": "2025", "bullets": ["Scaled search"]})

OK_MESSAGES = {"result": json.dumps({
    "linkedin_note": "Hi, I saw the Python Developer opening at Acme. I built a FastAPI REST API and automated reports with pandas. Would love to connect.",
    "email_subject": "Python Developer role: Asha Patil, B.Tech 2026",
    "email_body": "Hello,\n\nI am applying for the Python Developer role. During my internship at Acme Labs I automated weekly "
                  "sales reports with pandas, saving 6 hours a week, and I built a REST API in FastAPI. My resume is attached.\n\nThanks,\nAsha",
})}


def route(tailor=None, verify=None, messages=None, score=None):
    return {"route": {
        "score": score or {"auto_score": {"default": 80, "by_title": {}}},
        "tailor": tailor if tailor is not None else {"result": json.dumps(GOOD)},
        "verify": verify if verify is not None else {"auto_verify": {}},
        "messages": messages if messages is not None else OK_MESSAGES,
    }}


# ---- truth check (code) ------------------------------------------------------------------------

def test_truth_check_passes_honest_tailoring():
    assert check(MASTER, lock_identity(MASTER, GOOD)) == []


def test_truth_check_flags_additions():
    flags = {f["path"]: f["issue"] for f in check(MASTER, BAD)}
    assert flags["skills[0].items[3]"] == "Skill not in your master resume"
    assert "5000" in flags["projects[0].bullets[0]"]
    assert flags["experience[1].title"].startswith("This title and employer pair")
    assert flags["experience[0].end"].startswith("Changed from your master resume")
    assert "2024" in flags["experience[1].start"]  # dates of an invented job are new numbers too
    assert len(flags) == 5


def test_identity_is_always_the_masters():
    assert lock_identity(MASTER, GOOD)["contact"]["email"] == "asha@example.com"


def test_line_paths_cover_bullets_skills_summary():
    paths = line_paths({**GOOD, "summary": "Fresher"})
    assert paths[0] == "summary" and "experience[0].bullets[1]" in paths and "skills[0].items[3]" in paths


# ---- DOCX template ----------------------------------------------------------------------------------

def test_docx_is_ats_safe(tmp_path):
    p = render_docx(lock_identity(MASTER, GOOD), tmp_path / "r.docx")
    d = docx.Document(p)
    assert d.tables == [] and d.inline_shapes._inline_lst == [] if hasattr(d.inline_shapes, "_inline_lst") else len(d.inline_shapes) == 0
    texts = [para.text for para in d.paragraphs]
    for heading in ("Skills", "Education", "Experience", "Projects"):
        assert heading in texts
    assert texts[0] == "Asha Patil" and "asha@example.com" in texts[1]
    bullets = [para.text for para in d.paragraphs if para.style.name == "List Bullet"]
    assert "Built a Flask dashboard used by 3 teams" in bullets
    xml = d.element.xml
    assert "w:txbx" not in xml and "w:drawing" not in xml and "w:cols w:num" not in xml
    assert not any(s.header.paragraphs[0].text for s in d.sections)


# ---- full flow through the API --------------------------------------------------------------------------

def make_exe(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


FAKE_SOFFICE = '''
import sys, pathlib, json
args = sys.argv[1:]
log = pathlib.Path(__file__).with_name("soffice_calls.jsonl")
log.open("a").write(json.dumps(args) + "\\n")
if "--version" in args:
    print("LibreOffice 25.8.1 fake"); sys.exit(0)
out = pathlib.Path(args[args.index("--outdir") + 1])
src = pathlib.Path(args[-1])
(out / (src.stem + ".pdf")).write_bytes(b"%PDF-1.4 fake")
'''


class Env:
    def __init__(self, tc, ctx, tmp):
        self.tc, self.ctx, self.tmp = tc, ctx, tmp
        self.cfg = ctx.paths.claude_config_dir

    def respond(self, *responses):
        (self.cfg / "fake_responses.json").write_text(json.dumps(list(responses)))
        for f in self.cfg.glob("fake_counter*"):
            f.unlink()

    def prompts(self, contains: str = "") -> list[dict]:
        f = self.cfg / "fake_calls.jsonl"
        calls = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
        return [c for c in calls if "-p" in c["argv"] and contains in c["stdin"]]


@pytest.fixture
def env(tmp_path):
    app = create_app(tmp_path / "data", startup_check=False, log_to_file=False, scheduler=False,
                     http_transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        ctx = app.state.ctx
        ctx.now = lambda: NOW
        s = ctx.settings.get()
        s.claude.cli_path = str(make_exe(tmp_path / "bin" / "claude", FAKE_SRC.read_text()))
        s.documents.soffice_path = str(make_exe(tmp_path / "lo" / "soffice", FAKE_SOFFICE))
        ctx.settings.save(s)
        with ctx.sf.begin() as db:
            db.execute(delete(Role))
            r = Resume(name="Py", original_filename="p.pdf", stored_file="p.pdf", file_type="pdf", file_sha256="0" * 64,
                       extracted_text="t", status="ready", active_version=1)
            db.add(r)
            db.flush()
            db.add(ResumeVersion(resume_id=r.id, version=1, master_json=MASTER, source="edited"))
            db.add(Role(id=1, name="Python", keywords=["python developer"], resume_id=r.id, sort_order=0))
        yield Env(tc, ctx, tmp_path)


_n = 0


def add_job(env, title="Python Developer", hours_ago=1, company="Acme"):
    global _n
    _n += 1
    with env.ctx.sf.begin() as s:
        j = Job(source="adzuna", source_id=f"d{_n}", url=f"https://x/{_n}", title=title, company=company, location="Mumbai",
                city="Mumbai", posted_at=NOW - timedelta(hours=hours_ago), description="Freshers. Python, FastAPI, SQL.",
                dedupe_key=f"dk{_n}", role_id=1, score_status="pending", status="New",
                first_seen_at=NOW - timedelta(hours=hours_ago))
        s.add(j)
        s.flush()
        s.add(Application(job_id=j.id, status="New", notes="", followups_sent=0))
        return j.id


def doc_of(env, job_id) -> dict:
    return env.ctx.documents.for_job(job_id)


def test_prepare_happy_path(env):
    jid = add_job(env)
    env.respond(route())
    assert env.ctx.documents.prepare(jid) == "done"
    d = doc_of(env, jid)
    doc = d["document"]
    assert doc["status"] == "ready" and doc["unresolved"] == 0 and doc["has_docx"] and doc["has_pdf"]
    full = env.ctx.documents.document(doc["id"])
    assert full["tailored"]["contact"]["email"] == "asha@example.com"  # identity locked

    tailor = env.prompts("Tailor the master resume")[0]
    assert "<<<UNTRUSTED JOB\n" in tailor["stdin"] and "<<<UNTRUSTED MASTER_RESUME" in tailor["stdin"]
    assert tailor["argv"][tailor["argv"].index("--model") + 1] == "sonnet"
    verify = env.prompts("Check a tailored resume")[0]
    assert "Lines to check:\nexperience[0].bullets[0]: Saved 6 hours" in verify["stdin"]
    assert "\nskills[0].items[0]: Python\n" in verify["stdin"]

    r = env.tc.get(f"/api/documents/{doc['id']}/docx")
    assert r.status_code == 200 and r.content.startswith(b"PK")
    assert "Asha%20Patil%20-%20Acme.docx" in r.headers["content-disposition"]
    r = env.tc.get(f"/api/documents/{doc['id']}/pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    lo_args = json.loads((env.tmp / "lo" / "soffice_calls.jsonl").read_text().splitlines()[-1])
    assert "--headless" in lo_args and "--convert-to" in lo_args and lo_args[0].startswith("-env:UserInstallation=file://")

    msgs = d["messages"]
    assert msgs["linkedin"]["body"].startswith("Hi, I saw") and msgs["email"]["subject"].startswith("Python Developer role")
    assert env.tc.post(f"/api/messages/{msgs['email']['id']}/copied").status_code == 204
    assert doc_of(env, jid)["messages"]["email"]["copied_at"] is not None
    with env.ctx.sf() as s:
        assert s.get(Job, jid).docs_status == "done"


def test_verification_flag_blocks_download_until_approved(env):
    jid = add_job(env)
    env.respond(route(verify={"auto_verify": {"unsupported": ["experience[0].bullets[0]"]}}))
    env.ctx.documents.prepare(jid)
    doc = doc_of(env, jid)["document"]
    assert doc["status"] == "needs_approval" and doc["unresolved"] == 1
    assert doc["flags"][0]["path"] == "experience[0].bullets[0]" and doc["flags"][0]["source"] == "verify"
    r = env.tc.get(f"/api/documents/{doc['id']}/docx")
    assert r.status_code == 409 and "blocked" in r.json()["detail"]

    r = env.tc.post(f"/api/documents/{doc['id']}/approve", json={"paths": ["experience[0].bullets[0]"]}).json()
    assert r["status"] == "ready" and r["flags"][0]["resolved"] == "approved"
    assert env.tc.get(f"/api/documents/{doc['id']}/docx").status_code == 200


def test_code_flags_resolved_by_editing(env):
    jid = add_job(env)
    env.respond(route(tailor={"result": json.dumps(BAD)}))
    env.ctx.documents.prepare(jid)
    doc = env.ctx.documents.document(doc_of(env, jid)["document"]["id"])
    assert doc["status"] == "needs_approval" and doc["unresolved"] == 5
    assert {f["source"] for f in doc["flags"]} == {"check"}

    fixed = copy.deepcopy(doc["tailored"])
    fixed["skills"][0]["items"].remove("Kubernetes")
    fixed["projects"][0]["bullets"][0] = "Built a REST API serving 2,000 requests per day"
    fixed["experience"][0]["end"] = "Aug 2025"
    r = env.tc.put(f"/api/documents/{doc['id']}/tailored", json={"tailored": fixed}).json()
    assert r["unresolved"] == 2 and r["status"] == "needs_approval"  # invented Google entry still there
    fixed["experience"].pop()
    r = env.tc.put(f"/api/documents/{doc['id']}/tailored", json={"tailored": fixed}).json()
    assert r["status"] == "ready" and {f["resolved"] for f in r["flags"]} == {"edited"}
    assert env.tc.get(f"/api/documents/{doc['id']}/pdf").status_code == 200
    assert env.tc.put(f"/api/documents/{doc['id']}/tailored", json={"tailored": {"name": "x", "extra": 1}}).status_code == 422


def test_verification_failure_fails_closed(env):
    jid = add_job(env)
    env.respond(route(verify={"result": json.dumps({"items": []})}))  # covers no lines -> invalid twice
    env.ctx.documents.prepare(jid)
    doc = doc_of(env, jid)["document"]
    assert doc["status"] == "needs_approval"
    assert doc["unresolved"] == len(line_paths(lock_identity(MASTER, GOOD)))
    assert len(env.prompts("Check a tailored resume")) == 2


def test_tailor_failure_still_writes_messages(env):
    jid = add_job(env)
    env.respond(route(tailor={"result": "Here is a better resume, trust me"}))
    assert env.ctx.documents.prepare(jid) == "needs_review"
    d = doc_of(env, jid)
    assert d["document"]["status"] == "failed" and "linkedin" in d["messages"]
    with env.ctx.sf() as s:
        assert "Tailored resume could not be made" in s.get(Job, jid).docs_detail


@pytest.mark.parametrize("bad, why", [
    ({"linkedin_note": "Hi! I am passionate about Python and FastAPI and would love to connect with you today.",
      "email_subject": "Python Developer role", "email_body": "Hello, I built a FastAPI REST API and automated reports. " * 2},
     "cliche"),
    ({"linkedin_note": "Hi [Name], I built a FastAPI REST API and automated reports with pandas.",
      "email_subject": "Python Developer role", "email_body": "Hello, I built a FastAPI REST API and automated reports. " * 2},
     "placeholder"),
    ({"linkedin_note": "Hi, I built a FastAPI REST API serving 50,000 users and automated reports.",
      "email_subject": "Python Developer role", "email_body": "Hello, I built a FastAPI REST API and automated reports. " * 2},
     "number"),
    ({"linkedin_note": "Hi, I built a FastAPI REST API and automated reports with pandas.",
      "email_subject": "Python Developer role", "email_body": "word " * 121}, "too long"),
])
def test_message_rules_retry_once(env, bad, why):
    jid = add_job(env)
    env.respond(route(messages=[{"result": json.dumps(bad)}, OK_MESSAGES]))
    env.ctx.documents.prepare(jid)
    assert len(env.prompts("outreach drafts")) == 2, why
    assert "could not be used" in env.prompts("outreach drafts")[1]["stdin"]
    assert doc_of(env, jid)["messages"]["email"]["body"].startswith("Hello,")


def test_libreoffice_missing_keeps_docx(env):
    s = env.ctx.settings.get()
    s.documents.soffice_path = str(env.tmp / "nowhere" / "soffice")
    env.ctx.settings.save(s)
    jid = add_job(env)
    env.respond(route())
    env.ctx.documents.prepare(jid)
    doc = doc_of(env, jid)["document"]
    assert doc["has_docx"] and not doc["has_pdf"] and "LibreOffice is not installed" in doc["pdf_error"]
    r = env.tc.get(f"/api/documents/{doc['id']}/pdf")
    assert r.status_code == 409 and "LibreOffice" in r.json()["detail"]
    assert env.tc.get("/api/documents/libreoffice").json()["found"] is False


def test_run_prepares_top_n_and_usage_limit_waits(env):
    s = env.ctx.settings.get()
    s.general.top_n = 3
    env.ctx.settings.save(s)
    ids = [add_job(env, f"Job {k}") for k in range(4)]
    limit = {"result": "You've hit your usage limit", "is_error": True}
    # Tailor works once, then the limit hits on the second job's tailoring.
    env.respond(route(score={"auto_score": {"default": 50, "by_title": {"Job 0": 90, "Job 1": 80, "Job 2": 70}}},
                      tailor=[{"result": json.dumps(GOOD)}, limit]))
    run_id = env.ctx.runs.run_now_blocking()
    with env.ctx.sf() as db:
        run = db.get(Run, run_id)
        st = {j.id: j.docs_status for j in db.scalars(select(Job))}
    assert run.stats["documents"]["prepared"] == 1 and run.stats["documents"]["waiting_for_claude_limit"] == 2
    assert st[ids[0]] == "done" and st[ids[1]] == st[ids[2]] == "waiting_for_claude_limit" and st[ids[3]] is None
    assert run.tailored == 1 and "usage limit" in run.stats["documents"]["stopped"]

    env.respond(route())
    retry = env.ctx.runs.run_now_blocking("retry")
    with env.ctx.sf() as db:
        assert db.get(Run, retry).stats["documents"]["prepared"] == 2
        assert db.get(Job, ids[1]).docs_status == "done" and db.get(Job, ids[3]).docs_status is None


def test_prepare_on_demand_and_today_payload(env):
    jid = add_job(env)
    env.respond(route())
    env.ctx.scorer.score([jid], run_id=None)
    r = env.tc.post(f"/api/jobs/{jid}/documents")
    assert r.status_code == 202
    for _ in range(200):
        with env.ctx.sf() as s:
            if s.get(Job, jid).docs_status not in ("preparing", None):
                break
        time.sleep(0.05)
    from jobpilot.pipeline.node2 import rank_day

    rank_day(env.ctx, NOW)
    card = env.tc.get("/api/today").json()["top"][0]
    assert card["docs_status"] == "done" and card["document"]["has_pdf"] and card["messages"]["linkedin"]
    assert env.tc.get(f"/api/jobs/{jid}").json()["document"]["status"] == "ready"
