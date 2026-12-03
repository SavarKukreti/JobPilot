"""'Check Claude': installed? signed in? does a tiny test call work for each configured model?"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

from .cli import ClaudeClient, extract_json

LOGIN_COMMAND = 'CLAUDE_CONFIG_DIR="{config_dir}" claude auth login --claudeai'
REPO_ROOT = Path(__file__).resolve().parents[3]


def login_command(config_dir: Path) -> str:
    """`./jobpilot sign-in` when JobPilot uses its default data folder, else the raw CLI command."""
    if Path(config_dir).resolve() == (Path.home() / ".jobpilot" / "claude-config").resolve() and (REPO_ROOT / "jobpilot").is_file():
        return f'cd "{REPO_ROOT}" && ./jobpilot sign-in'
    return LOGIN_COMMAND.format(config_dir=config_dir)


TEST_PROMPT = 'Health check. Reply with exactly this JSON and nothing else: {"ok": true}'


class _Pong(BaseModel):
    ok: bool


def check_claude(client: ClaudeClient, models: list[str]) -> dict:
    report: dict = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "installed": False,
        "version": None,
        "cli_path": None,
        "signed_in": False,
        "auth": {},
        "tests": [],
        "warnings": [],
        "ok": False,
        "login_command": login_command(client.config_dir),
        "config_dir": str(client.config_dir),
    }

    cli = client.resolve_cli()
    report["cli_path"] = cli
    if not cli:
        report["warnings"].append("Claude Code is not installed or not on PATH. Install it, or set its path in Settings.")
        return report
    report["version"] = client.version()
    report["installed"] = report["version"] is not None
    if not report["installed"]:
        report["warnings"].append(f"Found {cli} but `claude --version` failed.")
        return report

    auth = client.auth_status()
    report["auth"] = auth
    report["signed_in"] = bool(auth.get("loggedIn"))
    if not report["signed_in"]:
        report["warnings"].append("Not signed in to JobPilot's Claude profile. Run the sign-in command once.")
        return report

    method = str(auth.get("authMethod") or "").lower()
    if "api" in method or "console" in method or auth.get("apiProvider") not in (None, "firstParty"):
        report["warnings"].append(
            f"Signed in with '{auth.get('authMethod')}' via '{auth.get('apiProvider')}'. JobPilot is meant to use "
            "your Claude subscription. Sign in again with `--claudeai` to avoid API billing."
        )

    seen: list[str] = []
    for m in models:
        if m not in seen:
            seen.append(m)
    for model in seen:
        out = client.call(node="check_claude", model=model, prompt=TEST_PROMPT)
        test = {"model": model, "ok": False, "duration_ms": out.duration_ms,
                "error_kind": out.error_kind, "error": out.error_message,
                "resolved_models": (out.usage or {}).get("models")}
        if out.ok:
            try:
                test["ok"] = _Pong.model_validate(extract_json(out.text or "")).ok is True
                if not test["ok"]:
                    test["error"] = "Reply did not say ok"
            except Exception as exc:  # noqa: BLE001
                test["error_kind"], test["error"] = "invalid_json", str(exc)[:200]
        report["tests"].append(test)
        if out.error_kind == "usage_limit":
            report["warnings"].append("Claude usage limit reached. AI work pauses until the limit resets.")
            break

    report["ok"] = bool(report["tests"]) and all(t["ok"] for t in report["tests"]) and len(report["tests"]) == len(seen)
    return report
