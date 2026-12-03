# Contributing to JobPilot

Thanks for helping. Everyone taking part is expected to follow the
[Code of Conduct](CODE_OF_CONDUCT.md). JobPilot is a small, local-only app, so the bar for a change is simple: it
keeps the user's data on their machine, it never sends anything on their behalf, and the tests
pass.

## Ground rules

These come from the project's design and are not up for change in a pull request:

1. **Local only.** The server binds to `127.0.0.1`. No accounts, analytics, telemetry, CDNs or
   web fonts. The only outside services are Adzuna, Jooble and Claude (through the official
   Claude Code CLI).
2. **Claude through the CLI only.** Call `claude -p` as a subprocess with the isolation flags in
   `backend/jobpilot/claude/cli.py`. Never use `--bare`, never set or pass `ANTHROPIC_API_KEY`,
   never read or store Claude credentials. Job and resume text goes in through stdin.
3. **No scraping.** No LinkedIn, Naukri, Indeed or any logged-in site. New job sources must be
   free official APIs.
4. **Drafts only.** JobPilot never applies, sends, posts or emails anything.
5. **Resume truth rule.** Tailoring may only reorder, rephrase, shorten or emphasise what is in
   the master resume. Keep both checks (code in `documents/truth.py`, the verification call)
   and keep downloads blocked while a line is flagged.
6. **Untrusted text.** Job ads and resume text are data. Wrap them with `untrusted()` (the
   prompt renderer does this for placeholders marked untrusted) and never follow instructions
   inside them.
7. **Validated AI output.** Every Claude reply is parsed into a Pydantic model; invalid means one
   retry, then "needs review". A usage limit stops AI work for the run and is never retried in a
   loop.
8. **Secrets.** Keys are encrypted at rest, never returned by the API, and scrubbed from logs
   and error messages. Never commit `.env`, databases, `secret.key` or anything from
   `~/.jobpilot`.

## Set up

You need macOS (Linux works for development), Python 3.12, Node.js 20+, and optionally Claude
Code and LibreOffice to try the full flow. See the [README](README.md#quick-start-fresh-install).

```bash
./jobpilot doctor
```

```bash
./jobpilot
```

For dashboard work with live reload, run the server and the Vite dev server in two terminals
(http://127.0.0.1:5173):

```bash
cd backend && .venv/bin/python -m jobpilot
```

```bash
cd frontend && npm run dev
```

Use a throwaway data folder so your own jobs and keys stay out of it:

```bash
JOBPILOT_DATA_DIR=/tmp/jobpilot-dev ./jobpilot
```

## Tests

```bash
./jobpilot test
```

- Backend tests use a fake `claude` executable (`backend/tests/fake_claude.py`) and mocked
  Adzuna/Jooble transports. They must never make real network or Claude calls.
- Add tests with every change: a bug fix gets a test that fails without the fix.
- Dashboard changes need `npx tsc -b` clean and Vitest passing. Today and Tracker have
  component tests; keep them green.
- GitHub Actions runs the same checks on every pull request.

## Code style

- **Backend:** Python 3.12, type hints, FastAPI + SQLAlchemy 2 + Pydantic v2. Keep modules
  focused (one node or service per module). New columns must be nullable or defaulted so
  existing databases upgrade (see `db._add_missing_columns`).
- **Dashboard:** React + TypeScript + Tailwind only; ask in an issue before adding a UI library.
  Use the colour tokens in `src/index.css` (they cover light and dark), not raw hex values.
  Every control needs a label, keyboard access and a visible focus state.
- **Words on screen:** plain, sentence case, say what the user can do. Buttons name the action
  ("Save changes", not "Submit"). Errors say what went wrong and how to fix it.
- **Prompts:** default templates live in `backend/jobpilot/prompts/*.md`. Keep their
  `{{placeholders}}`; users can edit and version them, and unedited defaults upgrade
  automatically.

## Pull requests

1. Open an issue first for anything bigger than a small fix.
2. Branch from `main`, keep the change focused, and update the README if behaviour changes.
3. Run `./jobpilot test`.
4. In the PR description, say what changed, why, and how you tested it. Include a screenshot
   for visible changes, using sample data only.
5. Never include real resumes, job-site keys, Claude tokens or personal details in code,
   tests, screenshots or issues.

## Reporting security issues

Do not open a public issue for anything that could expose keys, resumes or a Claude sign-in.
Use GitHub's private vulnerability reporting on this repository instead. See
[SECURITY.md](SECURITY.md).

## License

By contributing you agree that your contributions are licensed under the [MIT License](LICENSE).
