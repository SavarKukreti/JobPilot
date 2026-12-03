"""Flag master-resume values that do not appear in the uploaded file's text.

A plain text check (no AI) that helps you review what Claude parsed: anything flagged may
have been misread or invented. You fix or confirm it before the resume is used.
"""

from __future__ import annotations

import re
from typing import Iterator


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", s.lower()).split())


def _leaves(obj, path: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _leaves(v, f"{path}.{k}" if path else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _leaves(v, f"{path}[{i}]")
    elif isinstance(obj, str) and obj.strip():
        yield path, obj


def found_in(value: str, norm_text: str, squashed: str, tokens: set[str]) -> bool:
    v = _norm(value)
    if not v:
        return True
    if f" {v} " in f" {norm_text} " or v.replace(" ", "") in squashed:
        return True
    digits = re.sub(r"\D", "", value)
    if len(digits) >= 7 and digits in re.sub(r"\D", "", norm_text):
        return True  # phone numbers written differently
    words = v.split()
    if len(words) >= 4:  # long bullets: allow small differences (line breaks, hyphenation)
        return sum(w in tokens for w in words) / len(words) >= 0.85
    return False


def unverified(master: dict, text: str) -> list[dict]:
    """[{path, value}] for every text value not found in the file."""
    norm_text = _norm(text)
    squashed = norm_text.replace(" ", "")
    tokens = set(norm_text.split())
    return [{"path": p, "value": v} for p, v in _leaves(master) if not found_in(v, norm_text, squashed, tokens)]
