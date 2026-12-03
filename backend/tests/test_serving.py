"""Phase 8: the backend serves the built dashboard from the same 127.0.0.1 address."""

from fastapi.testclient import TestClient

from jobpilot.main import create_app


def make_client(tmp_path, dist):
    app = create_app(tmp_path / "data", startup_check=False, log_to_file=False, scheduler=False, frontend_dir=dist)
    return TestClient(app, base_url="http://127.0.0.1")


def test_serves_built_dashboard(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root></div>")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside dist")
    with make_client(tmp_path, dist) as c:
        r = c.get("/")
        assert r.status_code == 200 and "root" in r.text and r.headers["cache-control"] == "no-cache"
        assert c.get("/tracker").text == r.text  # client-side routes fall back to index.html
        a = c.get("/assets/index-abc123.js")
        assert a.status_code == 200 and "immutable" in a.headers["cache-control"]
        assert "outside dist" not in c.get("/../secret.txt").text  # no path escape
        assert c.get("/api/nope").status_code == 404 and c.get("/api/nope").json() == {"detail": "Not Found"}
        assert c.get("/api/health").json()["ok"] is True


def test_explains_when_dashboard_not_built(tmp_path):
    with make_client(tmp_path, tmp_path / "missing") as c:
        r = c.get("/")
        assert r.status_code == 503 and "./jobpilot" in r.text
        assert c.get("/api/health").status_code == 200
