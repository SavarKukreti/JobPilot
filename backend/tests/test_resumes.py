"""Phase 3: resume upload, text extraction, Claude parse, review, edit, versions, role links."""

import copy
import io
import json
import time

import docx
import pytest

from jobpilot.resumes.check import unverified
from jobpilot.resumes.extract import ExtractError, detect_type, extract_text

LINES = [
    "Asha Patil",
    "asha.patil@example.com | +91 98765 43210 | Mumbai",
    "Skills: Python, FastAPI, Django, SQL, Power BI",
    "B.Tech Computer Engineering, University of Mumbai, 2022 - 2026, CGPA 8.4",
    "JobBoard API: built a REST API with FastAPI and PostgreSQL serving 2,000 requests per day",
    "Python Intern, Acme Labs, Jun 2025 - Aug 2025",
    "Automated weekly sales reports with pandas, cutting manual work by 6 hours a week",
]

MASTER = {
    "name": "Asha Patil",
    "contact": {"email": "asha.patil@example.com", "phone": "+91-9876543210", "location": "Mumbai",
                "linkedin": "https://linkedin.com/in/asha-patil", "github": None, "portfolio": None},
    "summary": None,
    "skills": [{"category": "Skills", "items": ["Python", "FastAPI", "Django", "SQL", "Power BI", "Kubernetes"]}],
    "education": [{"institution": "University of Mumbai", "degree": "B.Tech", "field": "Computer Engineering",
                   "start": "2022", "end": "2026", "grade": "CGPA 8.4", "location": None}],
    "experience": [{"title": "Python Intern", "company": "Acme Labs", "location": None, "start": "Jun 2025",
                    "end": "Aug 2025",
                    "bullets": ["Automated weekly sales reports with pandas, cutting manual work by 6 hours per week"]}],
    "projects": [{"name": "JobBoard API", "tech": ["FastAPI", "PostgreSQL"], "link": None,
                  "bullets": ["Built a REST API with FastAPI and PostgreSQL serving 2,000 requests per day"]}],
    "certifications": [],
    "achievements": [],
    "other_sections": [],
}


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def make_pdf(lines: list[str], uri: str | None = "https://linkedin.com/in/asha-patil") -> bytes:
    """A minimal valid one-page PDF with real text (and a link annotation)."""
    stream = "BT /F1 11 Tf 14 TL 72 750 Td " + " ".join(f"({_esc(ln)}) Tj T*" for ln in lines) + " ET"
    annots = "/Annots [6 0 R]" if uri else ""
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> "
        f"/Contents 5 0 R {annots} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        f"<< /Type /Annot /Subtype /Link /Rect [72 740 200 752] /A << /S /URI /URI ({uri}) >> >>" if uri else "<< >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1"))
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def make_docx() -> bytes:
    d = docx.Document()
    d.sections[0].header.paragraphs[0].text = "Asha Patil, asha.patil@example.com"
    d.add_paragraph("Skills: Python, FastAPI, Django, SQL, Power BI")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text = "B.Tech Computer Engineering"
    t.cell(0, 1).text = "2022 - 2026"
    d.add_paragraph("Python Intern, Acme Labs, Jun 2025 - Aug 2025")
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


# ---- extraction ---------------------------------------------------------------------------------

def test_extract_pdf_text_and_hidden_links():
    text = extract_text("pdf", make_pdf(LINES))
    assert "Asha Patil" in text and "Power BI" in text and "Acme Labs" in text
    assert "Links in the file:\nhttps://linkedin.com/in/asha-patil" in text


def test_extract_docx_keeps_order_tables_and_header():
    text = extract_text("docx", make_docx())
    lines = text.splitlines()
    assert lines[0] == "Asha Patil, asha.patil@example.com"
    assert "B.Tech Computer Engineering | 2022 - 2026" in lines
    assert lines.index("Skills: Python, FastAPI, Django, SQL, Power BI") < lines.index("Python Intern, Acme Labs, Jun 2025 - Aug 2025")


@pytest.mark.parametrize("filename, data, msg", [
    ("cv.txt", b"hello", "PDF or a Word"),
    ("cv.pdf", b"PK\x03\x04", "not a PDF"),
    ("cv.docx", b"%PDF-1.4", "not a Word document"),
    ("cv.doc", b"\xd0\xcf", "PDF or a Word"),
])
def test_detect_type_rejects_wrong_files(filename, data, msg):
    with pytest.raises(ExtractError, match=msg):
        detect_type(filename, data)


def test_scanned_pdf_without_text_is_rejected():
    with pytest.raises(ExtractError, match="No text found"):
        extract_text("pdf", make_pdf([], uri=None))


# ---- "not found in your file" check ------------------------------------------------------------

def test_unverified_flags_only_values_missing_from_file():
    text = extract_text("pdf", make_pdf(LINES))
    flagged = {f["path"]: f["value"] for f in unverified(MASTER, text)}
    # Invented skill is flagged; phone written differently and a lightly reworded bullet are not.
    assert flagged == {"skills[0].items[5]": "Kubernetes"}


# ---- API flow with fake Claude ---------------------------------------------------------------------

def wait_parsed(client, rid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/api/resumes/{rid}").json()
        if r["status"] != "reading":
            return r
        time.sleep(0.05)
    raise AssertionError("parse did not finish")


def upload(client, data=None, filename="Asha_Resume.pdf", name="Python resume"):
    return client.post("/api/resumes", files={"file": (filename, data or make_pdf(LINES), "application/pdf")},
                       data={"name": name})


def test_full_resume_flow(app_client, fake_claude):
    fake_claude.respond({"result": json.dumps(MASTER)})
    r = upload(app_client)
    assert r.status_code == 201
    rid = r.json()["id"]
    d = wait_parsed(app_client, rid)

    # Parsed by Claude: needs review, version 1, invented value flagged.
    assert d["status"] == "needs_review" and d["version"] == 1 and d["name"] == "Python resume"
    assert d["master"]["name"] == "Asha Patil"
    assert [f["value"] for f in d["unverified"]] == ["Kubernetes"]
    (call,) = fake_claude.prompt_calls()
    assert "<<<UNTRUSTED RESUME_TEXT\n" in call["stdin"] and "Acme Labs" in call["stdin"]
    assert all("Acme Labs" not in a for a in call["argv"])
    assert call["argv"][call["argv"].index("--model") + 1] == "sonnet"

    # Approve.
    assert app_client.post(f"/api/resumes/{rid}/approve").json()["status"] == "ready"
    assert app_client.post(f"/api/resumes/{rid}/approve").status_code == 409

    # Edit: remove the invented skill -> version 2, ready, nothing flagged.
    edited = copy.deepcopy(MASTER)
    edited["skills"][0]["items"].remove("Kubernetes")
    d = app_client.put(f"/api/resumes/{rid}/master", json={"master": edited, "note": "Removed Kubernetes"}).json()
    assert (d["version"], d["status"], d["unverified"]) == (2, "ready", [])

    # Invalid edits are refused.
    bad = copy.deepcopy(edited)
    bad["hobbies"] = ["chess"]
    assert app_client.put(f"/api/resumes/{rid}/master", json={"master": bad}).status_code == 422
    assert app_client.put(f"/api/resumes/{rid}/master", json={"master": {"skills": []}}).status_code == 422

    # Restore version 1 -> version 3; history keeps all.
    d = app_client.post(f"/api/resumes/{rid}/versions/1/restore").json()
    assert d["version"] == 3 and [v["version"] for v in d["versions"]] == [3, 2, 1]
    assert [v["source"] for v in d["versions"]] == ["restored", "edited", "parsed"]
    assert app_client.get(f"/api/resumes/{rid}?version=2").json()["master"] == edited

    # Rename and list.
    app_client.put(f"/api/resumes/{rid}", json={"name": "Python + FastAPI"})
    (item,) = app_client.get("/api/resumes").json()
    assert item["name"] == "Python + FastAPI" and item["original_filename"] == "Asha_Resume.pdf"

    # Original file can be downloaded.
    f = app_client.get(f"/api/resumes/{rid}/file")
    assert f.status_code == 200 and f.content.startswith(b"%PDF")


def test_roles_link_to_resumes_and_unlink_on_delete(app_client, fake_claude):
    fake_claude.respond({"result": json.dumps(MASTER)})
    rid = upload(app_client).json()["id"]
    wait_parsed(app_client, rid)
    roles = app_client.get("/api/roles").json()
    py, da = roles[0], roles[1]
    for role in (py, da):  # two roles share one resume
        r = app_client.put(f"/api/roles/{role['id']}", json={**role, "resume_id": rid})
        assert r.status_code == 200 and r.json()["resume_id"] == rid
    assert app_client.put(f"/api/roles/{py['id']}", json={**py, "resume_id": 999}).status_code == 422
    assert app_client.get("/api/resumes").json()[0]["roles"] == [py["name"], da["name"]]

    ctx = app_client.ctx
    assert ctx.resumes.master_for_role(py["id"]) is None  # not approved yet
    app_client.post(f"/api/resumes/{rid}/approve")
    assert ctx.resumes.master_for_role(py["id"])["name"] == "Asha Patil"

    stored = ctx.paths.resumes / next(iter(p.name for p in ctx.paths.resumes.iterdir()))
    assert app_client.delete(f"/api/resumes/{rid}").status_code == 204
    assert not stored.exists()
    assert all(r["resume_id"] is None for r in app_client.get("/api/roles").json())
    assert app_client.get(f"/api/resumes/{rid}").status_code == 404


def test_parse_failure_then_retry(app_client, fake_claude):
    fake_claude.respond({"result": "Sorry, here is a summary instead"})
    rid = upload(app_client).json()["id"]
    d = wait_parsed(app_client, rid)
    assert d["status"] == "parse_failed" and d["status_detail"].startswith("invalid_json")
    assert len(fake_claude.prompt_calls()) == 2  # one retry, then stop

    fake_claude.respond({"result": json.dumps(MASTER)})
    assert app_client.post(f"/api/resumes/{rid}/parse").status_code == 202
    d = wait_parsed(app_client, rid)
    assert d["status"] == "needs_review" and d["version"] == 1


def test_usage_limit_waits_and_is_not_retried(app_client, fake_claude):
    fake_claude.respond({"result": "You've hit your usage limit · resets 6pm", "is_error": True})
    rid = upload(app_client).json()["id"]
    d = wait_parsed(app_client, rid)
    assert d["status"] == "waiting_for_claude" and "Retry" in d["status_detail"]
    assert len(fake_claude.prompt_calls()) == 1


def test_failed_reparse_keeps_approved_version(app_client, fake_claude):
    fake_claude.respond({"result": json.dumps(MASTER)})
    rid = upload(app_client).json()["id"]
    wait_parsed(app_client, rid)
    app_client.post(f"/api/resumes/{rid}/approve")
    fake_claude.respond({"result": "not json"})
    app_client.post(f"/api/resumes/{rid}/parse")
    d = wait_parsed(app_client, rid)
    assert d["status"] == "needs_review" and d["version"] == 1 and "Re-reading failed" in d["status_detail"]


def test_docx_upload(app_client, fake_claude):
    fake_claude.respond({"result": json.dumps(MASTER)})
    r = upload(app_client, data=make_docx(), filename="cv.docx", name="")
    assert r.status_code == 201 and r.json()["name"] == "cv" and r.json()["file_type"] == "docx"


@pytest.mark.parametrize("filename, data, code", [
    ("cv.txt", b"plain text resume", 422),
    ("cv.pdf", b"not really a pdf", 422),
    ("cv.pdf", b"%PDF" + b"0" * (5 * 1024 * 1024 + 10), 413),
])
def test_upload_rejections(app_client, filename, data, code):
    assert upload(app_client, data=data, filename=filename).status_code == code
    assert app_client.get("/api/resumes").json() == []


def test_interrupted_parse_marked_on_startup(tmp_path):
    from jobpilot.context import AppContext
    from jobpilot.models import Resume
    from jobpilot.paths import AppPaths

    paths = AppPaths(tmp_path / "d")
    c = AppContext.create(paths)
    with c.sf.begin() as s:
        s.add(Resume(name="x", original_filename="x.pdf", stored_file="x.pdf", file_type="pdf",
                     file_sha256="0" * 64, extracted_text="t", status="reading"))
    c2 = AppContext.create(paths)
    assert c2.resumes.list()[0]["status"] == "parse_failed"
