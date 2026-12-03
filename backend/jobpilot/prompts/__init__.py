"""Prompt templates: defaults ship as .md files; edits are versioned in prompt_versions.

Placeholders use {{name}}. Placeholders listed in ``untrusted`` are wrapped in
<<<UNTRUSTED ...>>> delimiters by code at render time, so editing a template can never
remove the injection guard (hard rule 6).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from importlib import resources

from sqlalchemy import func, select, update
from sqlalchemy.orm import sessionmaker

from ..claude.cli import untrusted
from ..models import PromptVersion

_PLACEHOLDER_RE = re.compile(r"\{\{\s*([a-z_]+)\s*\}\}")


@dataclass(frozen=True)
class PromptSpec:
    name: str
    title: str
    description: str
    placeholders: tuple[str, ...]
    untrusted: frozenset[str] = frozenset()


PROMPTS: dict[str, PromptSpec] = {
    p.name: p
    for p in (
        PromptSpec("resume_parse", "Resume → JSON", "Turns uploaded resume text into structured JSON.",
                   ("resume_text",), frozenset({"resume_text"})),
        PromptSpec("score_jobs", "Score jobs (Node 2)", "Scores up to 10 jobs per call against the linked resume.",
                   ("role", "cities", "resume", "jobs"), frozenset({"jobs", "resume"})),
        PromptSpec("tailor_resume", "Tailor resume (Node 3)", "Tailors the master resume to one job.",
                   ("master_resume", "job"), frozenset({"job", "master_resume"})),
        PromptSpec("verify_resume", "Verify resume (Node 3)", "Maps every tailored line back to the master resume.",
                   ("master_resume", "tailored_resume"), frozenset({"master_resume", "tailored_resume"})),
        PromptSpec("recruiter_messages", "Recruiter messages (Node 4)", "LinkedIn note and email drafts.",
                   ("master_resume", "job"), frozenset({"job", "master_resume"})),
        PromptSpec("followup", "Follow-up (Node 5)", "Polite follow-up after no reply.",
                   ("candidate_name", "applied_date", "job"), frozenset({"job"})),
        PromptSpec("weekly_summary", "Weekly summary (Node 7)", "Short summary of who replied and why.",
                   ("stats",), frozenset({"stats"})),
        PromptSpec("teach_node2", "Teach node 2 (Node 7)", "Proposes rubric/prompt changes for scoring.",
                   ("current_prompt", "outcomes"), frozenset({"outcomes"})),
    )
}


def default_content(name: str) -> str:
    return resources.files(__package__).joinpath(f"{name}.md").read_text(encoding="utf-8")


def missing_placeholders(spec: PromptSpec, content: str) -> list[str]:
    present = set(_PLACEHOLDER_RE.findall(content))
    return [p for p in spec.placeholders if p not in present]


def render(name: str, content: str, values: dict[str, str]) -> str:
    spec = PROMPTS[name]
    missing = [p for p in spec.placeholders if p not in values]
    if missing:
        raise KeyError(f"Missing values for {name}: {missing}")

    def sub(m: re.Match) -> str:
        key = m.group(1)
        if key not in values:
            return m.group(0)
        val = values[key]
        return untrusted(key, val) if key in spec.untrusted else val

    return _PLACEHOLDER_RE.sub(sub, content)


class PromptService:
    def __init__(self, session_factory: sessionmaker) -> None:
        self._sf = session_factory

    def ensure_defaults(self) -> None:
        with self._sf.begin() as s:
            for name in PROMPTS:
                exists = s.scalar(select(PromptVersion.id).where(PromptVersion.name == name).limit(1))
                if exists is None:
                    s.add(PromptVersion(name=name, version=1, content=default_content(name),
                                        source="default", is_active=True))

    def upgrade_defaults(self) -> list[str]:
        """When JobPilot ships a better default template, switch to it, but only for templates
        you have never edited (active version still a shipped default). Returns upgraded names."""
        upgraded = []
        for name in PROMPTS:
            row = self.active(name)
            if row.source == "default" and row.content != default_content(name):
                self.save(name, default_content(name), source="default", note="Updated default from a newer JobPilot")
                upgraded.append(name)
        return upgraded

    def active(self, name: str) -> PromptVersion:
        with self._sf() as s:
            row = s.scalar(select(PromptVersion).where(PromptVersion.name == name, PromptVersion.is_active))
            if row is None:
                raise KeyError(name)
            return row

    def list(self) -> list[dict]:
        out = []
        for name, spec in PROMPTS.items():
            row = self.active(name)
            out.append({
                "name": name, "title": spec.title, "description": spec.description,
                "placeholders": list(spec.placeholders), "version": row.version, "source": row.source,
                "content": row.content, "is_default": row.content == default_content(name),
                "updated_at": row.created_at,
            })
        return out

    def versions(self, name: str) -> list[PromptVersion]:
        with self._sf() as s:
            return list(s.scalars(select(PromptVersion).where(PromptVersion.name == name)
                                  .order_by(PromptVersion.version.desc())))

    def save(self, name: str, content: str, *, source: str = "user", note: str | None = None) -> PromptVersion:
        spec = PROMPTS[name]
        missing = missing_placeholders(spec, content)
        if missing:
            raise ValueError("Template must keep these placeholders: " + ", ".join("{{%s}}" % m for m in missing))
        with self._sf.begin() as s:
            current = s.scalar(select(PromptVersion).where(PromptVersion.name == name, PromptVersion.is_active))
            if current is not None and current.content == content:
                return current
            nxt = (s.scalar(select(func.max(PromptVersion.version)).where(PromptVersion.name == name)) or 0) + 1
            s.execute(update(PromptVersion).where(PromptVersion.name == name).values(is_active=False))
            row = PromptVersion(name=name, version=nxt, content=content, source=source, note=note, is_active=True)
            s.add(row)
        return row

    def reset(self, name: str) -> PromptVersion:
        return self.save(name, default_content(name), source="reset")

    def activate(self, name: str, version: int) -> PromptVersion:
        with self._sf.begin() as s:
            row = s.scalar(select(PromptVersion).where(PromptVersion.name == name, PromptVersion.version == version))
            if row is None:
                raise KeyError(f"{name} v{version}")
            s.execute(update(PromptVersion).where(PromptVersion.name == name).values(is_active=False))
            row.is_active = True
        return row
