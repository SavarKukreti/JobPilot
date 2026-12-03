"""Read/write the settings document and the roles table."""

from __future__ import annotations

import copy

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from .models import Role, Setting
from .settings_schema import AppSettings

APP_KEY = "app"

# Each keyword is one search per city per source, so keep the list short:
# 6 keywords x 3 cities = 18 Adzuna calls a day (about 540 a month, cap 900).
DEFAULT_ROLES: list[tuple[str, list[str]]] = [
    ("Full Stack / Python Developer", ["python developer", "full stack developer"]),
    ("Data Analyst", ["data analyst"]),
    ("BI / Power BI Analyst", ["power bi"]),
    ("Junior AI/ML Engineer", ["machine learning", "ai engineer"]),
]


def _migrate(data: dict) -> dict:
    """Upgrade settings saved by older versions."""
    sources = data.get("sources") or {}
    adz = sources.get("adzuna") or {}
    if "monthly_cap" in adz:  # phase 1 name
        adz["call_cap"] = adz.pop("monthly_cap")
    joo = sources.get("jooble") or {}
    joo.pop("monthly_cap", None)  # was monthly; Jooble's limit is per day, so fall back to the daily default
    return data


class SettingsService:
    def __init__(self, session_factory: sessionmaker) -> None:
        self._sf = session_factory

    def get(self) -> AppSettings:
        with self._sf() as s:
            row = s.get(Setting, APP_KEY)
            return AppSettings.model_validate(_migrate(copy.deepcopy(row.value))) if row else AppSettings()

    def save(self, settings: AppSettings) -> AppSettings:
        data = settings.model_dump(mode="json")
        with self._sf.begin() as s:
            row = s.get(Setting, APP_KEY)
            if row:
                row.value = data
            else:
                s.add(Setting(key=APP_KEY, value=data))
        return settings

    # ---- roles -----------------------------------------------------------------

    def seed_roles(self) -> None:
        with self._sf.begin() as s:
            if s.scalar(select(Role.id).limit(1)) is not None:
                return
            for i, (name, kws) in enumerate(DEFAULT_ROLES):
                s.add(Role(name=name, keywords=kws, enabled=True, sort_order=i))
