"""One ATS-safe template -> matching DOCX and PDF.

The DOCX is single column with standard headings, plain paragraphs and bullet styles: no
tables, images, text boxes, columns, headers or footers. The PDF is LibreOffice's headless
conversion of that same DOCX, so both always match.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

from docx import Document as Docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

INK = RGBColor(0x17, 0x1A, 0x33)
FONT = "Calibri"

SOFFICE_CANDIDATES = (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    "/opt/homebrew/bin/soffice",
    "/usr/local/bin/soffice",
)


class PdfError(RuntimeError):
    pass


def safe_filename(*parts: str) -> str:
    text = " - ".join(p.strip() for p in parts if p and p.strip())
    text = re.sub(r"[^\w\s.-]", "", text).strip()
    return re.sub(r"\s+", " ", text)[:90] or "Resume"


def _bottom_border(paragraph) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "9AA0B8")):
        bottom.set(qn(k), v)
    borders.append(bottom)
    p_pr.append(borders)


def _span(a: str | None, b: str | None) -> str:
    a, b = (a or "").strip(), (b or "").strip()
    return f"{a} – {b}" if a and b else a or b


def render_docx(resume: dict, path: Path) -> Path:
    doc = Docx()
    sec = doc.sections[0]
    sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)  # A4
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Cm(1.9))
    sec.top_margin = sec.bottom_margin = Cm(1.6)

    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size, normal.font.color.rgb = FONT, Pt(10.5), INK
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.paragraph_format.space_after, normal.paragraph_format.space_before = Pt(1), Pt(0)
    normal.paragraph_format.line_spacing = 1.08
    bullet = doc.styles["List Bullet"]
    bullet.font.name, bullet.font.size = FONT, Pt(10.5)
    bullet.paragraph_format.space_after = Pt(1)

    def para(text: str = "", *, bold: bool = False, size: float | None = None, style: str | None = None,
             align=None, space_before: float | None = None):
        p = doc.add_paragraph(style=style)
        if text:
            r = p.add_run(text)
            r.bold = bold
            if size:
                r.font.size = Pt(size)
        if align is not None:
            p.alignment = align
        if space_before is not None:
            p.paragraph_format.space_before = Pt(space_before)
        return p

    def heading(text: str):
        p = para(text, bold=True, size=11.5, space_before=9)
        p.paragraph_format.space_after = Pt(3)
        p.paragraph_format.keep_with_next = True
        _bottom_border(p)

    def entry(main: str, rest: str = ""):
        p = para(space_before=4)
        p.add_run(main).bold = True
        if rest:
            p.add_run(f" | {rest}")
        p.paragraph_format.keep_with_next = True
        return p

    def bullets(items: list[str]):
        for b in items:
            if b and b.strip():
                para(b.strip(), style="List Bullet")

    name = (resume.get("name") or "").strip()
    para(name, bold=True, size=20, align=WD_ALIGN_PARAGRAPH.LEFT).paragraph_format.space_after = Pt(2)
    c = resume.get("contact") or {}
    contact = [c.get(k) for k in ("email", "phone", "location", "linkedin", "github", "portfolio") if c.get(k)]
    if contact:
        para(" | ".join(contact), size=9.5)

    if (resume.get("summary") or "").strip():
        heading("Summary")
        para(resume["summary"].strip())

    skills = [g for g in resume.get("skills") or [] if g.get("items")]
    if skills:
        heading("Skills")
        for g in skills:
            p = para()
            if g.get("category"):
                p.add_run(f"{g['category']}: ").bold = True
            p.add_run(", ".join(g["items"]))

    if resume.get("education"):
        heading("Education")
        for e in resume["education"]:
            entry(e.get("institution") or "", " | ".join(x for x in (e.get("location"), _span(e.get("start"), e.get("end"))) if x))
            line = ", ".join(x for x in (" in ".join(y for y in (e.get("degree"), e.get("field")) if y), e.get("grade")) if x)
            if line:
                para(line)

    if resume.get("experience"):
        heading("Experience")
        for e in resume["experience"]:
            entry(", ".join(x for x in (e.get("title"), e.get("company")) if x),
                  " | ".join(x for x in (e.get("location"), _span(e.get("start"), e.get("end"))) if x))
            bullets(e.get("bullets") or [])

    if resume.get("projects"):
        heading("Projects")
        for p in resume["projects"]:
            rest = " | ".join(x for x in (", ".join(p.get("tech") or []), p.get("link")) if x)
            entry(p.get("name") or "", rest)
            bullets(p.get("bullets") or [])

    if resume.get("certifications"):
        heading("Certifications")
        bullets([", ".join(x for x in (c.get("name"), c.get("issuer"), c.get("date")) if x) for c in resume["certifications"]])

    if resume.get("achievements"):
        heading("Achievements")
        bullets(resume["achievements"])

    for o in resume.get("other_sections") or []:
        if o.get("items"):
            heading(o.get("heading") or "Other")
            bullets(o["items"])

    doc.core_properties.author = name
    doc.core_properties.title = f"{name} resume".strip()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    return path


def find_soffice(custom: str | None = None) -> str | None:
    if custom:
        p = Path(custom).expanduser()
        return str(p) if p.is_file() and os.access(p, os.X_OK) else None
    found = shutil.which("soffice")
    if found:
        return found
    return next((c for c in SOFFICE_CANDIDATES if os.path.isfile(c) and os.access(c, os.X_OK)), None)


def soffice_version(soffice: str, profile_dir: Path) -> str | None:
    try:
        out = subprocess.run([soffice, f"-env:UserInstallation={profile_dir.resolve().as_uri()}", "--version"],
                             capture_output=True, text=True, timeout=60, env=_env())
        return out.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _env() -> dict[str, str]:
    keep = ("HOME", "USER", "LOGNAME", "PATH", "LANG", "LC_ALL", "TMPDIR")
    return {k: os.environ[k] for k in keep if k in os.environ}


def convert_pdf(soffice: str, docx_path: Path, profile_dir: Path, timeout: int = 120) -> Path:
    """LibreOffice headless conversion with its own profile, so it never clashes with a
    LibreOffice window you have open."""
    out_dir = docx_path.parent
    profile_dir.mkdir(parents=True, exist_ok=True)
    cmd = [soffice, f"-env:UserInstallation={profile_dir.resolve().as_uri()}", "--headless", "--norestore",
           "--nologo", "--nodefault", "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_path)]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=_env())
    except subprocess.TimeoutExpired:
        raise PdfError(f"LibreOffice took longer than {timeout}s") from None
    except OSError as exc:
        raise PdfError(f"Could not start LibreOffice: {exc}") from None
    pdf = docx_path.with_suffix(".pdf")
    if res.returncode != 0 or not pdf.exists():
        msg = " ".join((res.stderr or res.stdout or "").split())[:300]
        raise PdfError(f"LibreOffice could not convert the file{': ' + msg if msg else ''}")
    return pdf
