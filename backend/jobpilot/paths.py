"""Filesystem locations owned by the app.

Everything lives under one data directory (default ``~/.jobpilot``; override with
``JOBPILOT_DATA_DIR``). Nothing is written anywhere else.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def default_data_dir() -> Path:
    env = os.environ.get("JOBPILOT_DATA_DIR")
    return Path(env).expanduser() if env else Path.home() / ".jobpilot"


@dataclass(frozen=True)
class AppPaths:
    root: Path

    @property
    def db(self) -> Path:
        return self.root / "jobpilot.db"

    @property
    def secret_key(self) -> Path:
        """Key that encrypts API keys stored in the database."""
        return self.root / "secret.key"

    @property
    def claude_config_dir(self) -> Path:
        """Dedicated Claude Code config dir (CLAUDE_CONFIG_DIR). You sign in to it once."""
        return self.root / "claude-config"

    @property
    def claude_workdir(self) -> Path:
        """App-owned empty folder that every `claude -p` call runs from."""
        return self.root / "claude-workdir"

    @property
    def resumes(self) -> Path:
        """Copies of the resume files you upload."""
        return self.root / "resumes"

    @property
    def documents(self) -> Path:
        return self.root / "documents"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    def ensure(self) -> "AppPaths":
        for d in (self.root, self.claude_config_dir, self.claude_workdir, self.resumes, self.documents, self.logs):
            d.mkdir(parents=True, exist_ok=True)
        os.chmod(self.root, 0o700)
        return self
