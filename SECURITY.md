# Security policy

JobPilot runs on your own Mac and handles sensitive things: your resumes, your Adzuna and
Jooble keys, and access to your Claude subscription through the Claude Code CLI. Security
reports are very welcome.

## Supported versions

Only the latest code on the `main` branch is supported. Please check that a problem still
happens on `main` before reporting it.

## Reporting a vulnerability

**Do not open a public issue, pull request or discussion for a security problem.**

Report it privately at
**https://github.com/SavarKukreti/JobPilot/security/advisories/new**
(on the repository: Security > Report a vulnerability). Only the maintainer can see it.

Please include:

- what an attacker could do, and what they need first (for example "any website open in the
  user's browser" or "write access to the user's files");
- steps to reproduce, using sample data only;
- the JobPilot commit, macOS version, browser, and the output of `./jobpilot doctor`.

Never include real keys, Claude tokens, resumes or personal details in a report. If you found
someone else's, tell us where without copying them.

This is a small project maintained in spare time. We aim to acknowledge reports within 7 days,
keep you updated while we work on a fix, and credit you in the advisory if you want. Please
give us a reasonable time to release a fix before you disclose publicly.

## What JobPilot is designed to protect

Reports that break any of these are in scope:

- **Local only.** The server binds to `127.0.0.1`, refuses requests whose `Host` is not
  `127.0.0.1`/`localhost` (DNS rebinding), and refuses state-changing requests from other
  websites (cross-origin `Origin` check).
- **Claude access.** Calls go only through the official `claude -p` with an allowlisted
  environment and isolation flags. JobPilot must never pass `--bare` or `ANTHROPIC_API_KEY`,
  never read or store Claude credentials, and never reach your personal Claude Code setup
  (CLAUDE.md, plugins, skills, hooks, MCP servers, tools).
- **Keys.** Adzuna and Jooble keys are encrypted at rest, never returned by the API, and
  scrubbed from logs, run records and error messages.
- **Untrusted text.** Text from job ads and uploaded resumes must not be able to steer Claude
  into ignoring the rules, bypassing the resume truth check, or unblocking flagged downloads.
- **Files.** Uploads are type-checked and size-limited; the dashboard and downloads must not
  serve files outside their folders; CSV exports neutralise spreadsheet formulas.
- **Nothing sent.** JobPilot must never apply, send, post or email anything for the user.

## Out of scope

- Attacks that need control of the user's macOS account or files. Anyone who can read
  `~/.jobpilot` as the user can read both the encrypted keys and the key that decrypts them;
  this limit is documented.
- Problems in Claude Code, Adzuna, Jooble, LibreOffice or other third-party software. Report
  those to their makers (for Claude Code: https://www.anthropic.com/responsible-disclosure-policy).
- Running JobPilot on a public network interface or behind a public proxy, which the design
  does not support.
- Denial of service against your own local instance.

## For contributors

The ground rules in [CONTRIBUTING.md](CONTRIBUTING.md#ground-rules) are security rules. Changes
that weaken any of them will not be accepted.
