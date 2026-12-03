"""Every user-editable option, with defaults from the spec. Stored as one JSON doc."""

from __future__ import annotations

import re
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-\[\]_]{0,79}$")


def _clean_list(values: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        v = v.strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GeneralSettings(_Section):
    run_time: str = Field("08:00", description="Daily run time, 24h HH:MM")
    timezone: str = "Asia/Kolkata"
    top_n: int = Field(7, ge=1, le=25, description="Jobs that get tailored documents")
    batch_size: int = Field(10, ge=1, le=10, description="Jobs scored per Claude call (max 10)")

    @field_validator("run_time")
    @classmethod
    def check_hhmm(cls, v: str) -> str:
        m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", v.strip())
        if not m:
            raise ValueError("Use 24-hour HH:MM, e.g. 08:00")
        return v.strip()

    @field_validator("timezone")
    @classmethod
    def check_tz(cls, v: str) -> str:
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"Unknown time zone: {v}") from exc
        return v


class SearchSettings(_Section):
    cities: list[str] = Field(default_factory=lambda: ["Mumbai", "Navi Mumbai", "Thane"])
    include_internships: bool = False
    excluded_companies: list[str] = Field(default_factory=list)
    excluded_keywords: list[str] = Field(default_factory=list)
    min_salary: int | None = Field(None, ge=0, description="Optional minimum yearly salary (INR)")

    @field_validator("cities", "excluded_companies", "excluded_keywords")
    @classmethod
    def clean_lists(cls, v: list[str]) -> list[str]:
        return _clean_list(v)

    @field_validator("cities")
    @classmethod
    def need_city(cls, v: list[str]) -> list[str]:
        v = _clean_list(v)
        if not v:
            raise ValueError("Keep at least one city")
        return v


class FresherSettings(_Section):
    """Fresher = minimum required experience is 0 years (fixed). These tune the text matching."""

    keep_keywords: list[str] = Field(
        default_factory=lambda: [
            "fresher", "freshers", "entry level", "entry-level", "trainee",
            "graduate", "0 years", "0 yrs", "no experience",
        ]
    )
    drop_title_keywords: list[str] = Field(
        default_factory=lambda: [
            "senior", "sr.", "lead", "manager", "principal", "head", "architect", "director",
        ]
    )
    keep_when_unstated: bool = Field(True, description="Experience not stated: keep and let scoring judge")

    @field_validator("keep_keywords", "drop_title_keywords")
    @classmethod
    def clean_lists(cls, v: list[str]) -> list[str]:
        return _clean_list(v)


class SourceSettings(_Section):
    enabled: bool = True
    warn_pct: int = Field(80, ge=1, le=100, description="Warn when this share of the cap is used")


class AdzunaSettings(SourceSettings):
    call_cap: int = Field(900, ge=1, le=100_000, description="Calls per calendar month (UTC). Searches stop here.")
    location_mode: Literal["per_city", "mumbai_radius"] = Field(
        "per_city", description="per_city: one search per city. mumbai_radius: one Mumbai search with a radius."
    )
    radius_km: int = Field(30, ge=5, le=100)


class JoobleSettings(SourceSettings):
    call_cap: int = Field(100, ge=1, le=100_000, description="Calls per day (resets 00:00 UTC). Free plan: 100.")
    host: str = Field("https://in.jooble.org", description="Jooble site your key belongs to")

    @field_validator("host")
    @classmethod
    def check_host(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not re.fullmatch(r"https://([a-z]{2}\.)?jooble\.org", v):
            raise ValueError("Use https://jooble.org or a country site such as https://in.jooble.org")
        return v


class SourcesSettings(_Section):
    adzuna: AdzunaSettings = Field(default_factory=AdzunaSettings)
    jooble: JoobleSettings = Field(default_factory=JoobleSettings)


class FollowupSettings(_Section):
    days: int = Field(5, ge=1, le=60, description="Days after applying with no reply")
    max_followups: int = Field(1, ge=0, le=5)


class ClaudeModels(_Section):
    """Model per task. Aliases (haiku/sonnet/opus/fable) or a full model name."""

    score: str = "haiku"
    resume_parse: str = "sonnet"
    tailor: str = "sonnet"
    verify: str = "sonnet"
    messages: str = "sonnet"
    followup: str = "haiku"
    weekly: str = "sonnet"

    @field_validator("*")
    @classmethod
    def check_model_name(cls, v: str) -> str:
        v = v.strip()
        if not _MODEL_RE.fullmatch(v):
            raise ValueError("Model must be an alias like 'sonnet' or a full model name")
        return v


class ClaudeSettings(_Section):
    models: ClaudeModels = Field(default_factory=ClaudeModels)
    timeout_seconds: int = Field(180, ge=20, le=900)
    cli_path: str | None = Field(None, description="Leave empty to find `claude` on PATH")

    @field_validator("cli_path")
    @classmethod
    def empty_to_none(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None


class DocumentSettings(_Section):
    soffice_path: str | None = Field(None, description="LibreOffice `soffice`; leave empty to find it")

    @field_validator("soffice_path")
    @classmethod
    def empty_to_none(cls, v: str | None) -> str | None:
        return v.strip() or None if v else None


class AppSettings(_Section):
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    search: SearchSettings = Field(default_factory=SearchSettings)
    fresher: FresherSettings = Field(default_factory=FresherSettings)
    sources: SourcesSettings = Field(default_factory=SourcesSettings)
    followups: FollowupSettings = Field(default_factory=FollowupSettings)
    claude: ClaudeSettings = Field(default_factory=ClaudeSettings)
    documents: DocumentSettings = Field(default_factory=DocumentSettings)
