from jobpilot.claude.check import check_claude


def test_check_ok_tests_each_distinct_model_once(client_factory, fake_claude):
    fake_claude.respond({"result": '{"ok": true}'})
    report = check_claude(client_factory(), ["haiku", "sonnet", "haiku", "sonnet"])
    assert report["installed"] and report["version"].startswith("2.1.326")
    assert report["signed_in"] and report["auth"]["subscriptionType"] == "pro"
    assert [t["model"] for t in report["tests"]] == ["haiku", "sonnet"]
    assert report["ok"] and not report["warnings"]
    assert all(c["argv"][c["argv"].index("--model") + 1] in ("haiku", "sonnet") for c in fake_claude.prompt_calls())


def test_check_not_signed_in_makes_no_model_call(client_factory, fake_claude):
    fake_claude.set_auth(loggedIn=False, authMethod="none")
    report = check_claude(client_factory(), ["haiku"])
    assert report["installed"] and not report["signed_in"] and not report["ok"]
    assert "auth login --claudeai" in report["login_command"]
    assert fake_claude.prompt_calls() == []


def test_check_warns_on_api_billing_login(client_factory, fake_claude):
    fake_claude.set_auth(loggedIn=True, authMethod="api_key", apiProvider="firstParty")
    fake_claude.respond({"result": '{"ok": true}'})
    report = check_claude(client_factory(), ["haiku"])
    assert any("subscription" in w for w in report["warnings"])


def test_check_reports_usage_limit_and_stops(client_factory, fake_claude):
    fake_claude.respond({"result": "You've hit your usage limit", "is_error": True})
    report = check_claude(client_factory(), ["haiku", "sonnet"])
    assert not report["ok"] and len(report["tests"]) == 1
    assert report["tests"][0]["error_kind"] == "usage_limit"
    assert any("usage limit" in w for w in report["warnings"])


def test_check_not_installed(tmp_path):
    from jobpilot.claude.cli import ClaudeClient

    c = ClaudeClient(config_dir=tmp_path / "c", workdir=tmp_path / "w", cli_path=str(tmp_path / "missing"))
    report = check_claude(c, ["haiku"])
    assert not report["installed"] and not report["ok"] and report["warnings"]
