"""Encrypted storage for the Adzuna and Jooble keys (hard rule 11).

Values are encrypted with Fernet (AES-128-CBC + HMAC-SHA256). The key lives in
``<data>/secret.key`` with 0600 permissions, separate from the database, so a copied
or backed-up ``jobpilot.db`` does not expose your keys. Anyone who can read files as
your macOS user can read both; that is the limit of this protection.

Plaintext values are never returned by the API and are scrubbed from all log output.
"""

from __future__ import annotations

import logging
import os
import threading
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import sessionmaker

from .models import Secret

ALLOWED_SECRETS: dict[str, str] = {
    "adzuna_app_id": "Adzuna app ID",
    "adzuna_app_key": "Adzuna app key",
    "jooble_api_key": "Jooble API key",
}


class SecretKeyError(RuntimeError):
    pass


def load_or_create_key(path: Path) -> bytes:
    if path.exists():
        mode = path.stat().st_mode & 0o777
        if mode & 0o077:
            os.chmod(path, 0o600)
        key = path.read_bytes().strip()
        try:
            Fernet(key)
        except ValueError as exc:
            raise SecretKeyError(f"{path} is not a valid key file") from exc
        return key
    key = Fernet.generate_key()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)
    return key


class _Redactor(logging.Filter):
    """Replaces any known secret value in log records with ***."""

    def __init__(self) -> None:
        super().__init__()
        self._values: set[str] = set()
        self._lock = threading.Lock()

    def add(self, value: str) -> None:
        if value and len(value) >= 4:
            with self._lock:
                self._values.add(value)

    def scrub(self, text: str) -> str:
        with self._lock:
            values = list(self._values)
        for v in values:
            if v in text:
                text = text.replace(v, "***")
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:  # pragma: no cover - malformed record
            return True
        clean = self.scrub(msg)
        if clean != msg:
            record.msg, record.args = clean, None
        return True


redactor = _Redactor()


class SecretStore:
    def __init__(self, session_factory: sessionmaker, key: bytes) -> None:
        self._sf = session_factory
        self._fernet = Fernet(key)

    @staticmethod
    def _check_name(name: str) -> None:
        if name not in ALLOWED_SECRETS:
            raise KeyError(name)

    def set(self, name: str, value: str) -> None:
        self._check_name(name)
        value = value.strip()
        if not value:
            raise ValueError("Value is empty")
        redactor.add(value)
        token = self._fernet.encrypt(value.encode())
        with self._sf.begin() as s:
            row = s.get(Secret, name)
            if row:
                row.ciphertext = token
            else:
                s.add(Secret(name=name, ciphertext=token))

    def get(self, name: str) -> str | None:
        self._check_name(name)
        with self._sf() as s:
            row = s.get(Secret, name)
            if not row:
                return None
            try:
                value = self._fernet.decrypt(row.ciphertext).decode()
            except InvalidToken as exc:
                raise SecretKeyError(
                    f"Stored {name} cannot be decrypted (secret.key changed?). Re-enter it in Settings."
                ) from exc
        redactor.add(value)
        return value

    def delete(self, name: str) -> None:
        self._check_name(name)
        with self._sf.begin() as s:
            row = s.get(Secret, name)
            if row:
                s.delete(row)

    def status(self) -> list[dict]:
        with self._sf() as s:
            rows: dict[str, datetime] = {r.name: r.updated_at for r in s.query(Secret).all()}
        return [
            {"name": n, "label": label, "is_set": n in rows, "updated_at": rows.get(n)}
            for n, label in ALLOWED_SECRETS.items()
        ]

    def prime_redactor(self) -> None:
        """Load every stored value into the log redactor (called at startup)."""
        for name in ALLOWED_SECRETS:
            try:
                self.get(name)
            except SecretKeyError:
                pass
