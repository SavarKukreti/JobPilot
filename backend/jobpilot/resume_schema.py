"""Master resume JSON: the single source of truth for tailoring (hard rule 5)."""

from __future__ import annotations

from typing import get_origin

from pydantic import BaseModel, ConfigDict, Field, field_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("*", mode="before")
    @classmethod
    def normalise(cls, v, info):
        """null list -> [], drop blank list items, blank optional text -> null."""
        field = cls.model_fields[info.field_name]
        if v is None and get_origin(field.annotation) is list:
            return []
        if isinstance(v, list):
            return [x for x in v if not (isinstance(x, str) and not x.strip())]
        if isinstance(v, str) and not v.strip() and field.default is None:
            return None
        return v


class Contact(_Strict):
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    linkedin: str | None = None
    github: str | None = None
    portfolio: str | None = None


class SkillGroup(_Strict):
    category: str
    items: list[str] = Field(default_factory=list)


class Education(_Strict):
    institution: str
    degree: str | None = None
    field: str | None = None
    start: str | None = None
    end: str | None = None
    grade: str | None = None
    location: str | None = None


class Experience(_Strict):
    title: str
    company: str
    location: str | None = None
    start: str | None = None
    end: str | None = None
    bullets: list[str] = Field(default_factory=list)


class Project(_Strict):
    name: str
    tech: list[str] = Field(default_factory=list)
    link: str | None = None
    bullets: list[str] = Field(default_factory=list)


class Certification(_Strict):
    name: str
    issuer: str | None = None
    date: str | None = None


class OtherSection(_Strict):
    heading: str
    items: list[str] = Field(default_factory=list)


class MasterResume(_Strict):
    name: str
    contact: Contact = Field(default_factory=Contact)
    summary: str | None = None
    skills: list[SkillGroup] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    achievements: list[str] = Field(default_factory=list)
    other_sections: list[OtherSection] = Field(default_factory=list)
