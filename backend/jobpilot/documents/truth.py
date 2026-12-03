"""Resume truth rule (hard rule 5), the part checked by code.

Tailoring may only reorder, rephrase, shorten or emphasise what is in the master resume. This
module compares the tailored JSON with the master and flags anything that looks added:
skills, tools, employers, titles, institutions, projects, certifications, dates and numbers.
The verification call (AI) then maps every line back to the master; both sets of flags block
downloads until you approve or edit the line.
"""

from __future__ import annotations

import copy
import re
from typing import Iterator


def norm(s: str | None) -> str:
    return " ".join(re.sub(r"[^a-z0-9+#.]+", " ", (s or "").lower()).split()).strip(" .")


_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(s: str) -> set[str]:
    return {n.replace(",", "") for n in _NUM.findall(s or "")}


def leaves(obj, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from leaves(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from leaves(v, f"{path}[{i}]")
    elif isinstance(obj, str) and obj.strip():
        yield path, obj


def _flag(path: str, text: str, issue: str) -> dict:
    return {"path": path, "text": text, "issue": issue, "source": "check", "resolved": None}


def lock_identity(master: dict, tailored: dict) -> dict:
    """Name and contact details are never tailored: always copied from the master."""
    out = copy.deepcopy(tailored)
    out["name"] = master.get("name", "")
    out["contact"] = copy.deepcopy(master.get("contact") or {})
    return out


def check(master: dict, tailored: dict) -> list[dict]:
    flags: list[dict] = []
    master_text = " ".join(v for _, v in leaves(master))
    master_norm = f" {norm(master_text)} "
    master_nums = numbers(master_text)

    def in_master(value: str) -> bool:
        v = norm(value)
        return not v or f" {v} " in master_norm or v.replace(" ", "") in master_norm.replace(" ", "")

    # Employers and titles, with their dates.
    m_exp = {(norm(e.get("title")), norm(e.get("company"))): e for e in master.get("experience") or []}
    for i, e in enumerate(tailored.get("experience") or []):
        key = (norm(e.get("title")), norm(e.get("company")))
        src = m_exp.get(key)
        if src is None:
            flags.append(_flag(f"experience[{i}].title", f"{e.get('title')}, {e.get('company')}",
                               "This title and employer pair is not in your master resume"))
            continue
        for k in ("start", "end", "location"):
            if norm(e.get(k)) and norm(e.get(k)) != norm(src.get(k)):
                flags.append(_flag(f"experience[{i}].{k}", e.get(k), f"Changed from your master resume ({src.get(k)})"))

    # Education.
    m_edu = {norm(e.get("institution")): e for e in master.get("education") or []}
    for i, e in enumerate(tailored.get("education") or []):
        src = m_edu.get(norm(e.get("institution")))
        if src is None:
            flags.append(_flag(f"education[{i}].institution", e.get("institution"), "Institution not in your master resume"))
            continue
        for k in ("degree", "field", "start", "end", "grade", "location"):
            if norm(e.get(k)) and norm(e.get(k)) != norm(src.get(k)):
                flags.append(_flag(f"education[{i}].{k}", e.get(k), f"Changed from your master resume ({src.get(k)})"))

    # Projects and their tools.
    m_proj = {norm(p.get("name")): p for p in master.get("projects") or []}
    for i, p in enumerate(tailored.get("projects") or []):
        src = m_proj.get(norm(p.get("name")))
        if src is None:
            flags.append(_flag(f"projects[{i}].name", p.get("name"), "Project not in your master resume"))
            continue
        if norm(p.get("link")) and norm(p.get("link")) != norm(src.get("link")):
            flags.append(_flag(f"projects[{i}].link", p.get("link"), "Link differs from your master resume"))
        for k, t in enumerate(p.get("tech") or []):
            if not in_master(t):
                flags.append(_flag(f"projects[{i}].tech[{k}]", t, "Tool not in your master resume"))

    # Certifications.
    m_cert = {norm(c.get("name")) for c in master.get("certifications") or []}
    for i, c in enumerate(tailored.get("certifications") or []):
        if norm(c.get("name")) not in m_cert:
            flags.append(_flag(f"certifications[{i}].name", c.get("name"), "Certification not in your master resume"))

    # Skills: every item must appear somewhere in the master.
    for g, grp in enumerate(tailored.get("skills") or []):
        for k, item in enumerate(grp.get("items") or []):
            if not in_master(item):
                flags.append(_flag(f"skills[{g}].items[{k}]", item, "Skill not in your master resume"))

    # Numbers anywhere (percentages, counts, years, grades).
    flagged = {f["path"] for f in flags}
    for path, value in leaves(tailored):
        if path in flagged or path.startswith("contact") or path == "name":
            continue
        new = numbers(value) - master_nums
        if new:
            flags.append(_flag(path, value, f"Number not in your master resume: {', '.join(sorted(new))}"))
    return flags


def value_at(obj, path: str):
    """Read a value by a path like experience[0].bullets[2]; None if it does not exist."""
    cur = obj
    for part in re.findall(r"[^.\[\]]+|\[\d+\]", path):
        try:
            cur = cur[int(part[1:-1])] if part.startswith("[") else cur[part]
        except (KeyError, IndexError, TypeError, ValueError):
            return None
    return cur


def line_paths(tailored: dict) -> list[str]:
    """Lines the verification call must cover: summary, bullets, skill items, achievements, other items."""
    out = []
    if (tailored.get("summary") or "").strip():
        out.append("summary")
    for i, e in enumerate(tailored.get("experience") or []):
        out += [f"experience[{i}].bullets[{k}]" for k in range(len(e.get("bullets") or []))]
    for i, p in enumerate(tailored.get("projects") or []):
        out += [f"projects[{i}].bullets[{k}]" for k in range(len(p.get("bullets") or []))]
    for g, grp in enumerate(tailored.get("skills") or []):
        out += [f"skills[{g}].items[{k}]" for k in range(len(grp.get("items") or []))]
    out += [f"achievements[{k}]" for k in range(len(tailored.get("achievements") or []))]
    for i, o in enumerate(tailored.get("other_sections") or []):
        out += [f"other_sections[{i}].items[{k}]" for k in range(len(o.get("items") or []))]
    return out


def merge_flags(*groups: list[dict]) -> list[dict]:
    """One flag per path; keep the first issue, mention the second source."""
    out: dict[str, dict] = {}
    for g in groups:
        for f in g:
            if f["path"] in out:
                if f["source"] not in out[f["path"]]["source"]:
                    out[f["path"]]["source"] += f"+{f['source']}"
                    out[f["path"]]["issue"] += f"; {f['issue']}"
            else:
                out[f["path"]] = dict(f)
    return list(out.values())
