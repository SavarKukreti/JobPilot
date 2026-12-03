"""A fake `claude` executable for tests. No network, no real Claude.

Behaviour is scripted through files inside $CLAUDE_CONFIG_DIR (the only app-specific
variable the real wrapper passes), so tests exercise the real env allowlist:

* fake_auth.json       -> printed by `claude auth status --json` (default: logged in)
* fake_responses.json  -> list of responses for successive `-p` calls; each item is
      {"result": "...", "is_error": false, "api_error_status": null, "sleep": 0,
       "exit": 0, "raw_stdout": null}
  The last item repeats when the list runs out.
  {"auto_score": {"default": 60, "by_title": {"Python Developer": 91}}} answers a scoring
  prompt with one valid entry per job_id found in the prompt.
  {"route": {"score": ..., "tailor": ..., "verify": ..., "messages": ...}} picks a response
  by the kind of prompt; each value is a response or a list used in turn. A verify response
  {"auto_verify": {"unsupported": ["path", ...]}} answers every "Lines to check" row.
* fake_calls.jsonl     -> one line per invocation: argv, stdin, env, cwd (for assertions)
"""

import json
import os
import re
import sys
import time
from pathlib import Path


def main() -> int:
    cfg = Path(os.environ.get("CLAUDE_CONFIG_DIR", "."))
    argv = sys.argv[1:]
    stdin = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
    with open(cfg / "fake_calls.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"argv": argv, "stdin": stdin, "env": dict(os.environ), "cwd": os.getcwd()}) + "\n")

    if argv == ["--version"]:
        print("2.1.326 (Claude Code)")
        return 0
    if argv[:2] == ["auth", "status"]:
        auth_file = cfg / "fake_auth.json"
        auth = json.loads(auth_file.read_text()) if auth_file.exists() else {
            "loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "pro",
        }
        print(json.dumps(auth))
        return 0 if auth.get("loggedIn") else 1
    if "-p" not in argv:
        print("fake claude: unsupported invocation", file=sys.stderr)
        return 2
    if not stdin.strip():
        print("Error: Input must be provided either through stdin or as a prompt argument when using --print",
              file=sys.stderr)
        return 1

    resp_file = cfg / "fake_responses.json"
    responses = json.loads(resp_file.read_text()) if resp_file.exists() else [{"result": '{"ok": true}'}]
    counter_file = cfg / "fake_counter"
    n = int(counter_file.read_text()) if counter_file.exists() else 0
    counter_file.write_text(str(n + 1))
    r = responses[min(n, len(responses) - 1)]
    if "route" in r:
        node = ("tailor" if "Tailor the master resume" in stdin else
                "verify" if "Check a tailored resume" in stdin else
                "messages" if "outreach drafts" in stdin else
                "parse" if "Convert the resume text" in stdin else
                "followup" if "polite follow-up" in stdin else
                "weekly" if "job-search numbers" in stdin else
                "teach" if "improving the job-scoring prompt" in stdin else "score")
        choice = r["route"].get(node, {"result": "no route for " + node})
        if isinstance(choice, list):
            cf = cfg / f"fake_counter_{node}"
            k = int(cf.read_text()) if cf.exists() else 0
            cf.write_text(str(k + 1))
            choice = choice[min(k, len(choice) - 1)]
        r = choice
    if r.get("auto_verify") is not None:
        bad = set(r["auto_verify"].get("unsupported", []))
        block = stdin.split("Lines to check:", 1)[-1]
        items = []
        for line in block.splitlines():
            m = re.match(r"^([a-z_]+(?:\[\d+\])?(?:\.[a-z_]+(?:\[\d+\])?)*): (.*)$", line.strip())
            if m:
                items.append({"path": m.group(1), "text": m.group(2), "supported": m.group(1) not in bad,
                              "source": "master", "issue": None if m.group(1) not in bad else "Not in master"})
        r = {**r, "result": json.dumps({"items": items})}

    if r.get("sleep"):
        time.sleep(r["sleep"])
    if r.get("auto_score") is not None:
        cfg_ = r["auto_score"]
        scores = [{
            "job_id": jid, "score": cfg_.get("by_title", {}).get(title.strip(), cfg_.get("default", 60)),
            "matched_skills": ["Python"], "missing_skills": ["Docker"], "fresher_fit": "yes",
            "location_fit": "yes", "red_flags": [], "reason": "Python role open to freshers in Mumbai.",
        } for jid, title in re.findall(r"job_id: (J\d+)\ntitle: (.*)", stdin)]
        r = {**r, "result": json.dumps({"scores": scores})}
    if r.get("raw_stdout") is not None:
        sys.stdout.write(r["raw_stdout"])
        return r.get("exit", 0)
    model = argv[argv.index("--model") + 1] if "--model" in argv else "default"
    out = {
        "type": "result",
        "subtype": "success",
        "is_error": bool(r.get("is_error", False)),
        "api_error_status": r.get("api_error_status"),
        "result": r.get("result", ""),
        "duration_ms": 12,
        "duration_api_ms": 10,
        "total_cost_usd": 0.0012,
        "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 0,
                  "cache_creation_input_tokens": 0},
        "modelUsage": {f"claude-{model}-test": {}},
    }
    print(json.dumps(out))
    return r.get("exit", 1 if out["is_error"] else 0)


if __name__ == "__main__":
    sys.exit(main())
