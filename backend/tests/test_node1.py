"""Node 1, sources, call caps and runs, with mocked Adzuna/Jooble (no network)."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from jobpilot.context import AppContext
from jobpilot.main import create_app
from jobpilot.models import ApiCallCounter, Job, Role, Run, Setting
from jobpilot.paths import AppPaths
from jobpilot.pipeline.runner import RunInProgress
from jobpilot.sources import AdzunaClient, CallBudget, JoobleClient, QuotaReached, SourceRateLimited

NOW = datetime(2026, 12, 3, 2, 30, tzinfo=timezone.utc)  # 08:00 IST
ADZ_KEY = "adz-secret-key-123456"
JOO_KEY = "jooble-secret-key-987654"


def iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def adz(id_, title, company, loc, hours_ago=2, desc="Freshers welcome", **extra):
    return {"id": str(id_), "title": title, "company": {"display_name": company},
            "location": {"display_name": loc, "area": ["India", "Maharashtra", loc.split(",")[0]]},
            "created": iso(NOW - timedelta(hours=hours_ago)), "description": desc,
            "redirect_url": f"https://www.adzuna.in/land/ad/{id_}", "salary_min": 300000, "salary_max": 450000,
            "salary_is_predicted": "0", **extra}


def joo(id_, title, company, loc, hours_ago=3, snippet="<b>Fresher</b>&nbsp;role"):
    return {"id": id_, "title": title, "company": company, "location": loc, "snippet": snippet,
            "salary": "₹25k - ₹30k a month", "source": "x", "type": "Full-time",
            "link": f"https://in.jooble.org/desc/{id_}",
            "updated": (NOW - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S.3870000")}


class FakeSources:
    """httpx MockTransport serving scripted Adzuna/Jooble answers and recording requests."""

    def __init__(self):
        self.adzuna: dict[str, list] = {}  # where -> results
        self.jooble: dict[str, list] = {}
        self.requests: list[httpx.Request] = []
        self.adzuna_status = 200
        self.jooble_status = 200

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.host == "api.adzuna.com":
            if self.adzuna_status != 200:
                return httpx.Response(self.adzuna_status, json={"exception": "x"})
            page = int(request.url.path.rsplit("/", 1)[1])
            results = self.adzuna.get(request.url.params["where"], []) if page == 1 else []
            return httpx.Response(200, json={"count": len(results), "results": results})
        if request.url.host.endswith("jooble.org"):
            if self.jooble_status != 200:
                return httpx.Response(self.jooble_status, text="limit")
            body = json.loads(request.content)
            results = self.jooble.get(body["location"], []) if body["page"] == 1 else []
            return httpx.Response(200, json={"totalCount": len(results), "jobs": results})
        return httpx.Response(404)

    def calls(self, host_part: str) -> list[httpx.Request]:
        return [r for r in self.requests if host_part in r.url.host]


@pytest.fixture
def fake():
    return FakeSources()


@pytest.fixture
def ctx(tmp_path, fake):
    c = AppContext.create(AppPaths(tmp_path / "data"), http_transport=httpx.MockTransport(fake))
    c.now = lambda: NOW
    with c.sf.begin() as s:  # one role, one keyword -> 3 searches per source
        s.execute(delete(Role))
        s.add(Role(name="Python", keywords=["python developer"], enabled=True, sort_order=0))
    c.secrets.set("adzuna_app_id", "adz-app-id")
    c.secrets.set("adzuna_app_key", ADZ_KEY)
    c.secrets.set("jooble_api_key", JOO_KEY)
    return c


def budget(ctx, source, cap, hard):
    return CallBudget(ctx.sf, source, cap, hard_stop=hard, now=lambda: NOW)


# ---- source clients ---------------------------------------------------------------------------

def test_adzuna_request_and_parse(ctx, fake):
    fake.adzuna["Mumbai"] = [adz(1, "Python Developer", "Acme Pvt Ltd", "Andheri, Mumbai")]
    with ctx.http_client() as http:
        jobs, total = AdzunaClient("id", ADZ_KEY, budget(ctx, "adzuna", 900, True), http).search("python developer", "Mumbai")
    (req,) = fake.calls("adzuna")
    p = req.url.params
    assert req.url.path == "/v1/api/jobs/in/search/1"
    assert (p["what"], p["where"], p["max_days_old"], p["sort_by"], p["results_per_page"]) == (
        "python developer", "Mumbai", "1", "date", "50")
    assert total == 1 and jobs[0].company == "Acme Pvt Ltd" and jobs[0].posted_at == NOW - timedelta(hours=2)
    assert jobs[0].location_area[-1] == "Andheri"


def test_adzuna_cap_stops_before_any_request(ctx, fake):
    b = budget(ctx, "adzuna", 2, True)
    with ctx.http_client() as http:
        client = AdzunaClient("id", ADZ_KEY, b, http)
        client.search("a", "Mumbai")
        client.search("a", "Thane")
        with pytest.raises(QuotaReached):
            client.search("a", "Navi Mumbai")
    assert len(fake.calls("adzuna")) == 2 and b.used() == 2


def test_counters_are_per_period(ctx):
    b_dec = CallBudget(ctx.sf, "adzuna", 900, hard_stop=True, now=lambda: NOW)
    b_jan = CallBudget(ctx.sf, "adzuna", 900, hard_stop=True, now=lambda: NOW + timedelta(days=30))
    b_dec.take()
    b_dec.take()
    b_jan.take()
    assert (b_dec.used(), b_jan.used()) == (2, 1)
    with ctx.sf() as s:
        assert {r.period for r in s.scalars(select(ApiCallCounter))} == {"2026-12", "2027-01"}


def test_jooble_request_parse_and_soft_cap(ctx, fake):
    fake.jooble["Thane"] = [joo(77, "Data Analyst", "Beta", "Thane West, Maharashtra")]
    b = budget(ctx, "jooble", 1, False)
    with ctx.http_client() as http:
        client = JoobleClient(JOO_KEY, "https://in.jooble.org", b, http)
        jobs, _ = client.search("data analyst", "Thane")
        client.search("data analyst", "Thane")  # over the cap: still allowed, only warned about
    req = fake.calls("jooble")[0]
    assert req.method == "POST" and req.url.path == f"/api/{JOO_KEY}"
    assert json.loads(req.content) == {"keywords": "data analyst", "location": "Thane", "page": 1, "ResultOnPage": 50}
    j = jobs[0]
    assert j.description == "Fresher role" and j.salary_min == 300000
    assert abs(j.posted_at - (NOW - timedelta(hours=3))) < timedelta(seconds=1)
    assert b.used() == 2


def test_jooble_429_is_rate_limited(ctx, fake):
    fake.jooble_status = 429
    with ctx.http_client() as http, pytest.raises(SourceRateLimited):
        JoobleClient(JOO_KEY, "https://in.jooble.org", budget(ctx, "jooble", 100, False), http).search("a", "Mumbai")


# ---- full run ------------------------------------------------------------------------------------

def seed_market(fake):
    fake.adzuna["Mumbai"] = [
        adz(1, "Python Developer", "Acme Technologies Pvt Ltd", "Andheri East, Mumbai"),
        adz(2, "Python Developer", "Old Co", "Mumbai", hours_ago=30),                  # older than 24h
        adz(3, "Senior Python Developer", "Big Co", "Powai, Mumbai"),                  # senior
        adz(4, "Python Developer", "Pune Co", "Pune, Maharashtra"),                    # outside cities
        adz(5, "Python Developer (Remote)", "Cloud Co", "Remote"),                     # remote
        adz(6, "Backend Developer", "Exp Co", "Mumbai", desc="Minimum 3 years of experience"),
        adz(7, "Python Developer", "Globex", "Mumbai"),                                # excluded company
    ]
    fake.adzuna["Navi Mumbai"] = [adz(8, "Python Trainee", "Gamma", "Vashi, Navi Mumbai")]
    fake.adzuna["Thane"] = [adz(1, "Python Developer", "Acme Technologies Pvt Ltd", "Andheri East, Mumbai")]  # same id again
    fake.jooble["Mumbai"] = [
        joo(100, "Python Developer", "Acme Technologies Private Limited", "Mumbai, Maharashtra"),  # cross-source dup
        joo(101, "Junior Python Developer", "Delta", "Thane West"),
    ]


def test_run_end_to_end(ctx, fake):
    seed_market(fake)
    s = ctx.settings.get()
    s.search.excluded_companies = ["Globex"]
    ctx.settings.save(s)

    run_id = ctx.runs.run_now_blocking("manual")
    with ctx.sf() as db:
        run = db.get(Run, run_id)
        jobs = {j.source_id: j for j in db.scalars(select(Job))}
    assert run.status == "done" and run.finished_at is not None
    assert set(jobs) == {"1", "8", "101"}
    assert (jobs["1"].city, jobs["8"].city, jobs["101"].city) == ("Mumbai", "Navi Mumbai", "Thane")
    assert jobs["1"].run_id == run_id and jobs["1"].status == "New" and jobs["8"].experience_note == "says 'freshers'"
    dropped = run.stats["dropped"]
    assert dropped == {"older_than_24h": 1, "senior_title": 1, "outside_cities": 1, "remote": 1,
                       "needs_experience": 1, "excluded_company": 1, "duplicate_in_run": 2}
    assert run.fetched == 11 and run.kept == 3  # 9 from Adzuna + 2 from Jooble
    src = run.stats["sources"]
    assert (src["adzuna"]["calls"], src["jooble"]["calls"]) == (3, 3)
    # Keys never stored in run records.
    assert ADZ_KEY not in json.dumps(run.stats) + json.dumps(run.errors)


def test_second_run_skips_stored_jobs(ctx, fake):
    seed_market(fake)
    ctx.runs.run_now_blocking()
    second = ctx.runs.run_now_blocking()
    with ctx.sf() as db:
        run = db.get(Run, second)
        assert db.scalar(select(Job.id).where(Job.run_id == second)) is None
    assert run.kept == 0 and run.stats["dropped"]["already_seen"] == 4  # 1, 8, 101 + Globex (not excluded here)


def test_adzuna_cap_reached_mid_run(ctx, fake):
    seed_market(fake)
    s = ctx.settings.get()
    s.sources.adzuna.call_cap = 1
    ctx.settings.save(s)
    run_id = ctx.runs.run_now_blocking()
    with ctx.sf() as db:
        run = db.get(Run, run_id)
    assert run.stats["sources"]["adzuna"]["calls"] == 1
    assert "1/1 calls used this month" in run.stats["sources"]["adzuna"]["stopped"]
    assert run.status == "done" and len(fake.calls("adzuna")) == 1


def test_source_errors_are_recorded_without_keys(ctx, fake):
    fake.adzuna_status = 500
    fake.jooble_status = 403
    run_id = ctx.runs.run_now_blocking()
    with ctx.sf() as db:
        run = db.get(Run, run_id)
    assert run.status == "done_with_errors"
    assert run.stats["sources"]["adzuna"]["errors"] == 3  # each search failed, run continued
    assert "rejected the key" in run.stats["sources"]["jooble"]["stopped"]
    assert len(fake.calls("jooble")) == 1  # auth failure stops that source
    blob = json.dumps(run.errors) + json.dumps(run.stats)
    assert ADZ_KEY not in blob and JOO_KEY not in blob


def test_sources_without_keys_are_skipped(ctx, fake):
    ctx.secrets.delete("jooble_api_key")
    s = ctx.settings.get()
    s.sources.adzuna.enabled = False
    ctx.settings.save(s)
    run_id = ctx.runs.run_now_blocking()
    with ctx.sf() as db:
        run = db.get(Run, run_id)
    assert run.stats["sources"]["adzuna"]["skipped"] == "turned off in Settings"
    assert run.stats["sources"]["jooble"]["skipped"] == "API key not set"
    assert fake.requests == []


def test_mumbai_radius_mode_uses_one_search(ctx, fake):
    fake.adzuna["Mumbai"] = [adz(8, "Python Trainee", "Gamma", "Vashi, Navi Mumbai")]
    s = ctx.settings.get()
    s.sources.adzuna.location_mode = "mumbai_radius"
    s.sources.jooble.enabled = False
    ctx.settings.save(s)
    ctx.runs.run_now_blocking()
    (req,) = fake.calls("adzuna")
    assert req.url.params["where"] == "Mumbai" and req.url.params["distance"] == "30"
    with ctx.sf() as db:
        assert db.scalar(select(Job.city)) == "Navi Mumbai"


# ---- run lock, interrupted runs, API -----------------------------------------------------------------

def test_run_lock(ctx):
    ctx.runs._lock.acquire()
    try:
        with pytest.raises(RunInProgress):
            ctx.runs.start()
    finally:
        ctx.runs._lock.release()


def test_stale_running_run_marked_interrupted(tmp_path):
    paths = AppPaths(tmp_path / "d")
    c = AppContext.create(paths)
    with c.sf.begin() as s:
        s.add(Run(trigger="manual", status="running", started_at=NOW, stats={}, errors=[]))
    c2 = AppContext.create(paths)
    with c2.sf() as s:
        assert s.scalar(select(Run.status)) == "interrupted"


def test_settings_from_phase1_are_migrated(tmp_path):
    c = AppContext.create(AppPaths(tmp_path / "m"))
    data = c.settings.get().model_dump(mode="json")
    data["sources"] = {"adzuna": {"enabled": True, "monthly_cap": 700, "warn_pct": 80},
                       "jooble": {"enabled": True, "monthly_cap": 500, "warn_pct": 80}}
    with c.sf.begin() as db:
        db.add(Setting(key="app", value=data))
    s = c.settings.get()
    assert (s.sources.adzuna.call_cap, s.sources.jooble.call_cap) == (700, 100)


def test_runs_api(tmp_path, fake):
    seed_market(fake)
    app = create_app(tmp_path / "api", startup_check=False, log_to_file=False, scheduler=False, http_transport=httpx.MockTransport(fake))
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        c = app.state.ctx
        c.now = lambda: NOW
        tc.put("/api/secrets/jooble_api_key", json={"value": JOO_KEY})
        r = tc.post("/api/runs")
        assert r.status_code == 202
        run_id = r.json()["run_id"]
        for _ in range(200):  # background thread
            if not c.runs.busy:
                break
            import time
            time.sleep(0.02)
        runs = tc.get("/api/runs").json()
        assert runs["busy"] is False and runs["runs"][0]["id"] == run_id
        detail = tc.get(f"/api/runs/{run_id}").json()
        assert detail["status"] == "done" and detail["stats"]["sources"]["adzuna"]["skipped"] == "app ID or key not set"
        assert {j["title"] for j in detail["jobs"]} == {"Python Developer", "Junior Python Developer"}

        usage = {u["source"]: u for u in tc.get("/api/sources/usage").json()}
        # default roles: 6 keywords x 3 cities = 18 Jooble searches
        assert usage["jooble"]["used"] == 18 and usage["jooble"]["period"] == "day" and not usage["jooble"]["warn"]
        assert usage["adzuna"]["keys_set"] is False

        c.runs._lock.acquire()
        try:
            assert tc.post("/api/runs").status_code == 409
        finally:
            c.runs._lock.release()


def test_usage_warns_at_threshold(ctx):
    from jobpilot.sources.service import usage

    s = ctx.settings.get()
    s.sources.jooble.call_cap = 10
    ctx.settings.save(s)
    b = budget(ctx, "jooble", 10, False)
    for _ in range(8):
        b.take()
    u = {x["source"]: x for x in usage(ctx)}["jooble"]
    assert u["warn"] and not u["at_cap"] and u["used"] == 8


def test_probe_reports_labels(ctx, fake):
    from jobpilot.sources.service import probe

    fake.adzuna["Navi Mumbai"] = [adz(8, "Dev", "G", "Vashi, Navi Mumbai"), adz(9, "Dev", "H", "Navi Mumbai, Maharashtra")]
    report = probe(ctx, "adzuna")
    by_where = {(x["where"], x["distance_km"]): x for x in report["searches"]}
    assert set(by_where) == {("Mumbai", None), ("Navi Mumbai", None), ("Thane", None), ("Mumbai", 30)}
    nm = by_where[("Navi Mumbai", None)]
    assert nm["total"] == 2 and dict(nm["matched_as"]) == {"Navi Mumbai": 2}
    assert ("Vashi, Navi Mumbai", 1) in [tuple(x) for x in nm["labels"]]
    assert fake.calls("adzuna")[0].url.params["max_days_old"] == "7"
