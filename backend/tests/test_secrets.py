import logging
import sqlite3
import stat

import pytest

from jobpilot.db import init_db, make_engine, make_session_factory
from jobpilot.secret_store import SecretKeyError, SecretStore, load_or_create_key, redactor

PLAIN = "adzuna-key-1234567890abcdef"


@pytest.fixture
def store(tmp_path):
    engine = make_engine(tmp_path / "t.db")
    init_db(engine)
    return SecretStore(make_session_factory(engine), load_or_create_key(tmp_path / "secret.key")), tmp_path


def test_roundtrip_and_ciphertext_on_disk(store):
    s, tmp = store
    s.set("adzuna_app_key", PLAIN)
    assert s.get("adzuna_app_key") == PLAIN
    raw = sqlite3.connect(tmp / "t.db").execute("select ciphertext from secrets").fetchone()[0]
    assert PLAIN.encode() not in raw
    for f in tmp.iterdir():  # plaintext appears in no file (db, wal, key)
        if f.is_file():
            assert PLAIN.encode() not in f.read_bytes()


def test_key_file_permissions(store):
    _, tmp = store
    mode = stat.S_IMODE((tmp / "secret.key").stat().st_mode)
    assert mode == 0o600


def test_status_never_contains_value(store):
    s, _ = store
    s.set("jooble_api_key", PLAIN)
    status = s.status()
    assert {x["name"]: x["is_set"] for x in status} == {
        "adzuna_app_id": False, "adzuna_app_key": False, "jooble_api_key": True,
    }
    assert PLAIN not in repr(status)


def test_unknown_name_and_empty_value_rejected(store):
    s, _ = store
    with pytest.raises(KeyError):
        s.set("openai_key", "x")
    with pytest.raises(ValueError):
        s.set("jooble_api_key", "   ")


def test_wrong_key_reports_clearly(store, tmp_path):
    s, tmp = store
    s.set("jooble_api_key", PLAIN)
    other = SecretStore(s._sf, load_or_create_key(tmp / "other.key"))
    with pytest.raises(SecretKeyError):
        other.get("jooble_api_key")


def test_logs_are_redacted(store):
    s, _ = store
    s.set("adzuna_app_key", PLAIN)
    record = logging.LogRecord("httpx", logging.INFO, __file__, 1,
                               "GET https://api.adzuna.com/v1/api/jobs/in/search/1?app_key=%s", (PLAIN,), None)
    redactor.filter(record)
    assert PLAIN not in record.getMessage() and "app_key=***" in record.getMessage()
