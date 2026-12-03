from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from jobpilot.claude.cli import ClaudeClient
from jobpilot.main import create_app

FAKE_SRC = Path(__file__).with_name("fake_claude.py")


class FakeClaude:
    """Handle on a fake `claude` binary and its scripted config dir."""

    def __init__(self, bin_path: Path, config_dir: Path) -> None:
        self.bin = bin_path
        self.config_dir = config_dir

    def respond(self, *responses: dict) -> None:
        (self.config_dir / "fake_responses.json").write_text(json.dumps(list(responses)))
        (self.config_dir / "fake_counter").unlink(missing_ok=True)

    def set_auth(self, **auth) -> None:
        (self.config_dir / "fake_auth.json").write_text(json.dumps(auth))

    def calls(self) -> list[dict]:
        f = self.config_dir / "fake_calls.jsonl"
        return [json.loads(line) for line in f.read_text().splitlines()] if f.exists() else []

    def prompt_calls(self) -> list[dict]:
        return [c for c in self.calls() if "-p" in c["argv"]]


def _make_fake_bin(dir_: Path) -> Path:
    dir_.mkdir(parents=True, exist_ok=True)
    exe = dir_ / "claude"
    exe.write_text(f"#!{sys.executable}\n" + FAKE_SRC.read_text())
    exe.chmod(exe.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return exe


@pytest.fixture
def fake_claude(tmp_path: Path) -> FakeClaude:
    cfg = tmp_path / "claude-config"
    cfg.mkdir()
    return FakeClaude(_make_fake_bin(tmp_path / "bin"), cfg)


@pytest.fixture
def client_factory(fake_claude: FakeClaude, tmp_path: Path):
    records: list = []

    def make(**kw) -> ClaudeClient:
        c = ClaudeClient(
            config_dir=fake_claude.config_dir,
            workdir=tmp_path / "workdir",
            cli_path=str(fake_claude.bin),
            timeout_seconds=kw.pop("timeout_seconds", 20),
            record=records.append,
            **kw,
        )
        c.records = records  # type: ignore[attr-defined]
        return c

    return make


@pytest.fixture
def app_client(tmp_path: Path, fake_claude: FakeClaude, monkeypatch):
    """API client on a temp data dir, with the fake claude configured as CLI path."""
    data = tmp_path / "data"
    app = create_app(data, startup_check=False, log_to_file=False, scheduler=False)
    with TestClient(app, base_url="http://127.0.0.1") as tc:
        ctx = app.state.ctx
        s = ctx.settings.get()
        s.claude.cli_path = str(fake_claude.bin)
        ctx.settings.save(s)
        # Point the app's Claude profile at the fake's scripted config dir.
        monkeypatch.setattr(type(ctx.paths), "claude_config_dir", property(lambda _self: fake_claude.config_dir))
        tc.ctx = ctx  # type: ignore[attr-defined]
        yield tc


@pytest.fixture(autouse=True)
def _poison_env(monkeypatch):
    """Simulate a parent shell that has variables which must never reach `claude`."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-should-never-leak")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://example.invalid")
    monkeypatch.setenv("CLAUDE_CODE_SIMPLE", "1")
    monkeypatch.setenv("CLAUDECODE", "1")
