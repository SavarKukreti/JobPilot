"""Text extraction from uploaded PDF and DOCX resumes (no AI, no OCR)."""

from __future__ import annotations

import io
import re
import zipfile

MAX_BYTES = 5 * 1024 * 1024
ALLOWED = {".pdf": "pdf", ".docx": "docx"}


class ExtractError(ValueError):
    """The file cannot be used. The message tells the user what to do."""


def detect_type(filename: str, data: bytes) -> str:
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    kind = ALLOWED.get(ext)
    if not kind:
        raise ExtractError("Upload a PDF or a Word (.docx) file.")
    if kind == "pdf" and not data.startswith(b"%PDF"):
        raise ExtractError("This file ends in .pdf but is not a PDF.")
    if kind == "docx" and not data.startswith(b"PK"):
        raise ExtractError("This file ends in .docx but is not a Word document. Old .doc files: save as .docx first.")
    return kind


def _tidy(text: str) -> str:
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.replace("\r", "\n").split("\n")]
    out: list[str] = []
    for ln in lines:
        if ln or (out and out[-1]):
            out.append(ln)
    return "\n".join(out).strip()


def _with_links(text: str, links: list[str]) -> str:
    """Resumes often hide URLs behind words like 'LinkedIn'. List them so they are not lost."""
    seen = []
    for u in links:
        u = u.strip()
        if u and u not in seen and u not in text:
            seen.append(u)
    return text + ("\n\nLinks in the file:\n" + "\n".join(seen) if seen else "")


def extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise ExtractError("This PDF is password-protected. Remove the password and upload it again.")
        pages, links = [], []
        for page in reader.pages:
            pages.append(page.extract_text() or "")
            for annot in page.get("/Annots") or []:
                try:
                    obj = annot.get_object()
                    uri = (obj.get("/A") or {}).get("/URI")
                    if uri:
                        links.append(str(uri))
                except Exception:  # noqa: BLE001 - a broken link annotation is not fatal
                    continue
    except ExtractError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        raise ExtractError(f"Could not read this PDF ({type(exc).__name__}).") from None
    return _with_links(_tidy("\n".join(pages)), links)


def extract_docx(data: bytes) -> str:
    import docx
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    try:
        doc = docx.Document(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise ExtractError(f"Could not read this Word file ({type(exc).__name__}).") from None
    parts: list[str] = []
    body = doc.element.body
    # Keep document order: paragraphs and tables interleaved.
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            parts.append("".join(t.text or "" for t in child.iter() if t.tag.endswith("}t")))
        elif tag == "tbl":
            for row in child.iter():
                if row.tag.endswith("}tr"):
                    cells = []
                    for cell in row.iter():
                        if cell.tag.endswith("}tc"):
                            cells.append(" ".join(t.text or "" for t in cell.iter() if t.tag.endswith("}t")).strip())
                    parts.append(" | ".join(c for c in cells if c))
    for section in doc.sections:  # name and contact details often sit in the header
        for p in section.header.paragraphs:
            if p.text.strip():
                parts.insert(0, p.text)
    links = [r.target_ref for r in doc.part.rels.values() if r.reltype == RT.HYPERLINK and r.is_external]
    return _with_links(_tidy("\n".join(parts)), links)


def extract_text(kind: str, data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ExtractError("The file is larger than 5 MB.")
    text = extract_pdf(data) if kind == "pdf" else extract_docx(data)
    if len(re.sub(r"\W", "", text)) < 40:
        raise ExtractError(
            "No text found in this file. It may be a scanned image. Export your resume as a text PDF or .docx and try again."
        )
    return text
