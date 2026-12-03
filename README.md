# JobPilot

[![Tests](https://github.com/SavarKukreti/JobPilot/actions/workflows/tests.yml/badge.svg)](https://github.com/SavarKukreti/JobPilot/actions/workflows/tests.yml)

A local, single-user job-search assistant for a 2026 B.Tech Computer Engineering graduate in
Mumbai. Every morning it finds new fresher tech jobs in Mumbai, Navi Mumbai and Thane, scores
them against your resume with Claude, and prepares a tailored resume (DOCX + PDF) and recruiter
messages for the best ones. It runs only on your Mac: the server listens on `127.0.0.1`, data
is in SQLite, and the only outside services are Adzuna, Jooble and Claude (through the official
Claude Code CLI). It never applies or sends anything for you.

![Today: your top fresher jobs, scored, with tailored documents](docs/images/today.png)

> All screenshots use made-up sample data.

## Highlights

- **Finds** new fresher jobs from the last 24 hours (Adzuna and Jooble official APIs; no scraping).
- **Scores** each job 0-100 against the right resume with Claude, in batches of up to 10 per call.
- **Tailors** a resume (DOCX + PDF) for the top 7, with a truth check: anything not backed by
  your master resume is flagged and downloads stay blocked until you approve or edit it.
- **Drafts** a LinkedIn note, an email and follow-ups. Drafts only; nothing is ever sent.
- **Learns** weekly: reply rates by role, score, source and message type, and suggested
  scoring changes you accept or reject.
- **Private**: runs on 127.0.0.1, uses your own Claude subscription through the official Claude
  Code CLI (no API keys), and stores job-site keys encrypted.

## Screenshots

| Tracker | Runs & logs |
| --- | --- |
| ![Tracker](docs/images/tracker.png) | ![Runs and logs](docs/images/runs.png) |
| **Resumes** (review what Claude parsed) | **Insights** (weekly report, Teach node 2) |
| ![Resumes](docs/images/resumes.png) | ![Insights](docs/images/insights.png) |
| **Follow-ups** | **Tailored resume** (ATS-safe PDF) |
| ![Follow-ups](docs/images/followups.png) | ![Tailored resume](docs/images/tailored-resume.png) |

## Tech

Python 3.12, FastAPI, SQLAlchemy + SQLite, Pydantic v2, APScheduler, httpx, python-docx, pypdf,
LibreOffice (PDF); React, Vite, TypeScript, Tailwind CSS; pytest, Vitest.

## Quick start (fresh install)

### 1. Install what JobPilot needs (once)

| Tool | Version | Install |
| --- | --- | --- |
| Homebrew | any | https://brew.sh |
| Python | 3.12 | `brew install python@3.12` |
| Node.js | 20 or newer | `brew install node` |
| Claude Code | tested with 2.1.326 | https://docs.claude.com/en/docs/claude-code/setup |
| LibreOffice | tested with 26.8.3 (for PDFs) | `brew install --cask libreoffice`; if that fails with a checksum error, see [Troubleshooting](#troubleshooting) |

Check them any time with:

```bash
./jobpilot doctor
```

### 2. Start JobPilot

From the JobPilot folder:

```bash
./jobpilot
```

The first start sets everything up (Python environment, packages, dashboard build: a few
minutes). Later starts take seconds. It opens **http://127.0.0.1:8765** in your browser.
Keep the Terminal window open while you use JobPilot; press **Ctrl+C** there to stop it.

### 3. Sign in to Claude for JobPilot (once)

JobPilot uses its **own Claude Code profile**, separate from your personal Claude Code setup.
In a second Terminal window, from the JobPilot folder:

```bash
./jobpilot sign-in
```

This opens Anthropic's own sign-in page. Choose your **Claude subscription** (Pro). JobPilot
never sees or stores your login. Then in JobPilot open **Settings** and press **Check
Claude**: installed, signed in, and one tiny test call per model must all be green.

### 4. Add your job-source keys

**Settings, Job sources and keys** (details in [Job sources](#job-sources)):

- **Adzuna**: register at https://developer.adzuna.com/, create an app, paste the **app ID**
  and **app key**.
- **Jooble**: get an **India** key at https://in.jooble.org/api/about and paste it.

Press **Check locations** for each to test the key. Keys are encrypted on your Mac.

### 5. Upload your resumes

**Resumes**: upload each resume (PDF or Word). Claude turns it into structured data; check it
against your file (anything not found word-for-word is outlined), fix it, and press **Approve
for use**. Then in **Settings, Roles** pick the resume each role is scored against.

### 6. Run it

**Today, Run now.** In a few minutes you see today's new fresher jobs, scored. Your top 7 each
get a tailored resume and messages:

- If a tailored resume has lines that are not backed by your master resume, **Review resume**
  shows them; approve or edit each one.
- Then **Download DOCX**, **Download PDF**, **Copy LinkedIn note**, **Copy email**.
- **Mark applied** when you apply. Follow-ups appear 5 days later if you mark no reply.

## Daily use

- **Start it yourself** with `./jobpilot` (there is no auto-start). Stop with Ctrl+C.
- While it is running, the daily run starts at **08:00** (Settings, Daily run). If JobPilot is
  closed at 08:00, it runs a **catch-up** as soon as you start it. The weekly report (Sundays
  20:00) catches up the same way.
- Your browser can bookmark http://127.0.0.1:8765. It only works while JobPilot is running.
- If you hit your Claude usage limit, the rest waits: the next run, or **Retry** on Today,
  carries on.

| Command | What it does |
| --- | --- |
| `./jobpilot` | set up if needed, rebuild the dashboard if it changed, start, open the browser |
| `./jobpilot --no-open` | same, without opening the browser |
| `./jobpilot sign-in` | sign in to JobPilot's Claude profile |
| `./jobpilot doctor` | check Python, Node, Claude Code (and sign-in), LibreOffice |
| `./jobpilot test` | run all tests |

`JOBPILOT_PORT` (default 8765) and `JOBPILOT_DATA_DIR` (default `~/.jobpilot`) change the port
and the data folder.

## Your data

Everything is in `~/.jobpilot`:

| Path | What |
| --- | --- |
| `jobpilot.db` | settings, jobs, scores, applications, runs, logs of Claude calls (SQLite) |
| `secret.key` | the key that encrypts your Adzuna and Jooble keys |
| `resumes/` | copies of the resume files you uploaded |
| `documents/` | tailored DOCX and PDF files |
| `claude-config/` | JobPilot's own Claude Code profile (your sign-in is in the macOS Keychain) |
| `logs/` | server log (keys are scrubbed) |

- **Back up**: quit JobPilot and copy the whole folder. Keep `secret.key` with `jobpilot.db`,
  or re-enter your keys after restoring.
- **Start over**: quit JobPilot and delete `~/.jobpilot`.
- **Uninstall**: delete the JobPilot folder and `~/.jobpilot`.

## Troubleshooting

- **"Port 8765 is used by another program"**: close that program, or start with
  `JOBPILOT_PORT=8775 ./jobpilot`.
- **Check Claude says not signed in**: run `./jobpilot sign-in`, then press Check Claude.
- **"Claude usage limit reached"**: wait for your plan's limit to reset, then press Retry on
  Today (or let the next run continue). JobPilot never retries in a loop.
- **The browser shows "dashboard is not built"**: you started the server some other way. Stop
  it and use `./jobpilot`.
- **`brew install --cask libreoffice` fails with "reports different checksum"**: Homebrew's
  recipe can lag behind a re-published LibreOffice file (seen with 26.8.3 on 3 Dec 2026). Do
  not skip the check. Install from The Document Foundation and verify it:
  1. Download the macOS (Apple Silicon) DMG from https://www.libreoffice.org/download/.
  2. Compare `shasum -a 256 LibreOffice_*.dmg` with the checksum on the download page (or the
     `.sha256` file next to the download on download.documentfoundation.org).
  3. Open the DMG and drag LibreOffice to Applications. `spctl -a -vv
     /Applications/LibreOffice.app` should report "Notarized Developer ID" from The Document
     Foundation.
- Anything else: `./jobpilot doctor`, then the newest run in **Runs & logs**, then
  `~/.jobpilot/logs/jobpilot.log`.

## Claude

`./jobpilot sign-in` runs, with any API key removed from the environment:

```bash
CLAUDE_CONFIG_DIR="$HOME/.jobpilot/claude-config" claude auth login --claudeai
```

`--claudeai` means "use my Claude subscription". Never use `--console`, which bills the paid
API. **Check Claude** (Settings; also run at every start) checks:

1. Installed: `claude --version`
2. Signed in: `claude auth status --json` for JobPilot's profile, and that the login is a
   Claude subscription, not an API key
3. Test call: one tiny `claude -p` call per distinct model you configured

### How JobPilot calls Claude

Verified against `claude --help` and `claude auth --help` of Claude Code **2.1.326**.

Every call is:

```
claude -p --output-format json --tools "" --strict-mcp-config --setting-sources "" \
  --safe-mode --disable-slash-commands --no-session-persistence --permission-prompts none \
  --model <model> --system-prompt <fixed JSON-only instruction>
```

with the job/resume prompt sent on **stdin** (verified: `-p` reads stdin when no prompt argument
is given; with empty stdin it fails with "Input must be provided either through stdin or as a
prompt argument").

| Flag / variable | Why |
| --- | --- |
| `CLAUDE_CONFIG_DIR=~/.jobpilot/claude-config` | App-only config and sign-in. Verified: a fresh dir reports `loggedIn: false` even when your normal profile is signed in, so the two never mix. |
| working directory `~/.jobpilot/claude-workdir` | App-owned empty folder; no project files or CLAUDE.md nearby. |
| `--tools ""` | No built-in tools at all. |
| `--strict-mcp-config` (with no `--mcp-config`) | No MCP servers. |
| `--setting-sources ""` | No user, project or local settings files. |
| `--safe-mode` | CLAUDE.md, skills, plugins, hooks, custom agents off. Auth and models work normally. |
| `--disable-slash-commands` | No skills or commands. |
| `--no-session-persistence` | Nothing saved to disk. |
| `--permission-prompts none` | Anything that would ask permission is denied. |
| `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` | No telemetry, error reports or auto-updates from these calls. Verified: `claude auth status` then shows `analyticsDisabled: true`. |
| **never** `--bare` | `--bare` only accepts `ANTHROPIC_API_KEY`, which bills the API. |
| allowlisted environment | The child process gets only `HOME, USER, LOGNAME, SHELL, TMPDIR, LANG, LC_*, TZ, PATH` plus the two variables above. `ANTHROPIC_API_KEY`, every other `ANTHROPIC_*` and `CLAUDE_*` variable (including `CLAUDE_CODE_SIMPLE`, which `--bare` sets) can never reach the CLI. |

JobPilot never reads, copies, stores or forwards your Claude credentials; the CLI keeps them
(on macOS, in the Keychain).

Other behaviour:

- **Usage limit**: if Claude reports a usage limit (message such as "usage limit", "hit your
  limit", or HTTP 429), the call raises `ClaudeUsageLimit`, is never retried, and AI work for that
  run stops.
- **JSON**: every reply is validated with Pydantic. Invalid reply: retry once with the error
  appended; still invalid: "needs review".
- **Logging**: every call is stored in `ai_calls` (task, model, attempt, duration, success,
  error kind, token usage and the CLI's equivalent-cost figure). Prompt text is never logged.
- **Untrusted text**: job ads and resume text are wrapped in `<<<UNTRUSTED …` /
  `UNTRUSTED …>>>` blocks by code (templates cannot remove this) and the system prompt tells
  Claude to ignore instructions inside them.

## Job sources

Only free official APIs. **LinkedIn and Indeed are not included**: neither offers a public job
search API (both are partner-only), and scraping them is against their terms and this app's
rules.

### Adzuna (main source)

1. Register at https://developer.adzuna.com/ and create an app.
2. Paste the **app ID** and **app key** in Settings, Job sources and keys.
3. Press **Check locations** once. It searches each city (4 calls) and shows how Adzuna names
   Mumbai, Navi Mumbai and Thane, and how JobPilot reads those names.

Each search: `GET https://api.adzuna.com/v1/api/jobs/in/search/{page}` with `what=<keyword>`,
`where=<city>`, `max_days_old=1`, `sort_by=date`, `results_per_page=50` (up to 3 pages).
Adzuna shows your real limits in your account; JobPilot stops at its own cap (default **900 calls
per calendar month, UTC**, editable) before making the call.

Location modes (Settings):
- **One search per city** (default): roles x keywords x cities calls per run. The default roles
  have 6 keywords, so 18 calls a run, about 540 a month.
- **One Mumbai search with a radius**: one call per keyword, `where=Mumbai&distance=<km>`; jobs
  are sorted into cities by their location text.

### Jooble (second source)

1. Get a key for **India** at https://in.jooble.org/api/about (Jooble keys only work for the
   country site they came from).
2. Paste it in Settings. The Jooble site defaults to `https://in.jooble.org`.
3. Press **Check locations** (3 calls).

Each search: `POST {site}/api/{key}` with `{"keywords", "location", "page", "ResultOnPage": 50}`
(up to 2 pages). Jooble's free plan allows **100 requests a day per key, reset at 00:00 UTC
(05:30 IST)**. JobPilot counts calls per UTC day and warns at 80% of your cap (default 100); Jooble
itself refuses with HTTP 429 at its limit, which stops Jooble for that run.

Jooble has no date filter, and its `updated` time has no time zone; JobPilot reads it as UTC.

## What a run does (Node 1, no AI)

For each enabled source x role x keyword x city:

1. Fetch and normalise to one schema: source, source_id, title, company, location, salary
   min/max, posted_at, description (a snippet: sources do not return the full text), url.
2. **24-hour check in code**: drop jobs with no date, older than 24 hours, or dated more than 2
   hours in the future. The source's own date filter is not trusted.
3. Drop remote jobs and jobs outside your cities. City matching knows common localities
   (Vashi, Nerul, Airoli -> Navi Mumbai; Thane West, Ghodbunder -> Thane; Andheri, Powai ->
   Mumbai). The most specific name wins.
4. Dedupe by source ID, URL, and normalised title + company + city (catches the same ad on both
   sources). Skip jobs stored by an earlier run.
5. Drop excluded companies and keywords, and jobs whose stated maximum salary is below your
   minimum (Adzuna estimates are ignored for this).
6. Fresher filter, in this order:
   - title has a senior word (senior, lead, manager...) -> drop;
   - internship and internships are off -> drop;
   - says fresher / entry level / trainee / graduate / 0 years, or a range starting at 0
     (0-2 years) -> keep;
   - asks for 1 year or more -> drop;
   - experience not stated -> keep and let scoring judge (setting).

Runs & logs shows, per run: jobs found and kept, why each was left out, per-source calls,
errors and durations, the jobs kept, and Claude calls (none until phase 4). One run at a time;
a run cut off by quitting the app is marked "interrupted" at the next start.

## Resumes

1. Open **Resumes** and upload a PDF or Word (.docx) file, up to 5 MB. Old .doc files and
   scanned (image-only) PDFs are refused with a message; export a text PDF or .docx instead.
2. JobPilot extracts the text (pypdf / python-docx, no AI). Links hidden behind words such as
   "LinkedIn" are listed at the end of the text. A copy of the file is kept in
   `~/.jobpilot/resumes/` (permissions `600`).
3. Claude (the "Reading uploaded resumes" model) turns the text into structured JSON: name,
   contact, summary, skills, education, experience, projects, certifications, achievements and
   other sections. The text goes in through stdin inside an untrusted-data block; the reply is
   validated (retry once, then "Couldn't read"). A usage limit sets "Waiting for Claude" and is
   never retried by itself: press **Retry with Claude**.
4. **Check it**: the page shows the text from your file next to an editor. Every value that is
   not found word-for-word in the file text is outlined (a plain text check, no AI), so
   anything Claude misread or invented stands out. Fix or keep it, then **Approve for use**.
5. Each save is a new version (your edits count as reviewed). Older versions can be viewed and
   restored. **Read again with Claude** keeps the current version in the history.
6. In **Settings, Roles**, pick the resume each role is scored and tailored against. Several
   roles can share one. Only a resume marked **Ready** is used.

## Scoring (Node 2) and ranking

After fetching, every job not scored yet is scored by Claude (the "Scoring jobs" model):

- Jobs are grouped by role, because each prompt carries that role's approved resume. Up to
  10 jobs go in one call (Settings, Daily run, "Jobs scored per Claude call").
- Per job Claude returns a score 0-100 (skills 40, role fit 20, fresher fit 20, location 10,
  other 10), matched and missing skills, fresher and location fit, red flags and a reason of
  25 words or fewer. The reply must cover exactly the jobs sent; anything else is retried
  once, then those jobs are marked "needs review" and the other batches carry on.
- Scores are labelled **based on snippet**, because Adzuna and Jooble share only a snippet.
  Paste the full description on the job's panel and it is scored again on the full text.
- A plain text check also flags fees, deposits, "unpaid", bonds and penalties in the ad, in
  case the model missed them.
- A job whose role has no approved resume waits ("No approved resume for this role") and is
  scored at the next run after you link one. No Claude call is made for it.
- **Usage limit**: AI work stops for the run; unscored jobs are marked "Waiting for Claude
  limit". They are scored by the next run, or press **Retry** on Today (a run that only
  scores, shown in Runs & logs). Nothing retries by itself.

Ranking: the top N (default 7, Settings) jobs found today (your time zone) by score become
**Today**. Jobs you skipped and jobs you pasted are not ranked; pasted jobs appear under "You
added today".

## Today, Tracker and Paste a job

- **Today**: ranked cards with score, reason, skills, warnings, posted time and source; View
  job, Mark applied, Skip, Download DOCX, Download PDF, Copy LinkedIn note, Copy email.
- **Tracker**: every job, filter by status, role, city, source, score range, found date and
  text; sort by score, job, found date or status; change status inline; CSV export of the
  current filter (cells starting with `= + - @` are prefixed with `'` so spreadsheets do not
  run them as formulas).
- **Job panel**: score details and history, status (New, Applied, Followed up, Replied,
  Interview, Offer, Rejected, Ghosted, Skipped), Mark replied, notes, the source snippet, and
  a box to paste the full description and score again.
- **Paste a job**: for jobs you find yourself (LinkedIn, Indeed, a friend's referral). Paste
  the link, title, company, city, the role to score it as, and the full description.
  JobPilot never opens the link. Duplicates (same link, or same title + company + city) are
  refused with a link to the existing job.

## Tailored resume and messages (Nodes 3 and 4)

Each run prepares documents for today's top N jobs that have none yet (and for any job left
waiting by a Claude limit). Any other job, including one you pasted, gets a **Prepare resume
and messages** button. Per job, in this order:

1. **Tailor** ("Tailoring resumes" model): the master resume of the job's role plus the job
   text (inside an untrusted-data block) produce a tailored resume with the same JSON
   structure. Name and contact details are always copied from the master, never tailored.
2. **Truth check in code**: anything that looks added is flagged: a skill or tool not in the
   master, a title/employer pair, institution, project or certification that is not in the
   master, a changed date, or any number that is not in the master.
3. **Verification call** ("Checking tailored resumes" model): every summary line, bullet and
   skill is mapped back to the master. Unsupported lines are flagged. If this call fails
   twice, every line is flagged (fail closed).
4. **Downloads stay blocked** while any line is flagged. Open **Review resume**: see the
   master and tailored versions side by side with word-level changes, then approve a line as
   written or edit it (a flagged line you change or delete counts as checked).
5. **DOCX** from one ATS-safe template: A4, single column, standard headings, plain bullets; no
   tables, images, text boxes, columns, headers or footers. **PDF**: the same DOCX converted by
   LibreOffice in headless mode, with its own profile folder (`~/.jobpilot/libreoffice-profile`)
   so it never clashes with a LibreOffice window you have open. Files are in
   `~/.jobpilot/documents/<job>/<document>/`.
6. **Messages** ("Recruiter messages" model): a LinkedIn note (300 characters or fewer) and an
   email (subject + body of 120 words or fewer). Replies with clichés ("passionate", "team
   player", "great fit"...), placeholders such as [Name], or numbers that are in neither your
   resume nor the job ad are refused and retried once. Copy buttons record when you copied a
   draft (for the weekly report). Nothing is ever sent.

A usage limit at any step stops AI work for the run; the job is marked "waiting for Claude
limit" and is prepared by the next run or by Retry.

Settings, Documents shows whether LibreOffice is found; without it you still get the DOCX,
and a **Make PDF** button once it is installed.

If the Homebrew install fails, see [Troubleshooting](#troubleshooting).

## Follow-ups (Node 5)

A follow-up is due when a job is **Applied** (or **Followed up**), no reply is marked, fewer
follow-ups were sent than the maximum (Settings, default 1), and at least N days have passed
(default 5) since you applied or since your last follow-up.

- Every run drafts a follow-up for each due application that has none yet ("Follow-up drafts"
  model): subject plus a body of 80 words or fewer that names the role and the date you
  applied (checked in code; retried once otherwise). No clichés or placeholders.
- **Follow-ups** shows what is due and what is coming up. Copy the email, send it yourself,
  then press **Sent**: the follow-up is counted and the job becomes Followed up. **They
  replied** marks a reply instead. JobPilot never sends anything.

## Schedule, catch-up and the run lock

- The daily run starts at the time in Settings (default 08:00 Asia/Kolkata). Changing the
  time or time zone takes effect when you save.
- If the Mac was asleep at run time with JobPilot open, the run starts when it wakes (up to 12
  hours late).
- If JobPilot was not running, it checks on startup: when today's run time has passed and no
  run has completed or started since then, a **catch-up run** starts. Interrupted, failed and
  Retry runs do not count.
- Only one run at a time. Run now, Retry and the scheduled run share one lock; a scheduled run
  that finds another one running is skipped and logged.
- Each run: fetch (Node 1), score (Node 2), rank, documents and messages for the top N
  (Nodes 3-4), follow-up drafts (Node 5). After a Claude usage limit, later AI steps in that run
  are skipped and picked up by the next run or Retry.

## Insights: weekly report and Teach node 2 (Node 7)

**Replies come only from you**: Mark replied, or moving a job to Interview or Offer. JobPilot
never reads your email or any site.

**Weekly report**, every Sunday at 20:00 (your time zone) for Monday to Sunday, and on demand
(**Make report now**, this week so far). Missed while the app was closed: made at the next
start, if you have applied to anything.

- Numbers computed in code: applied, replied, reply rate, interviews, offers, average days to
  reply, for the week and all time, and the reply rate **by role, score band (80-100, 65-79,
  50-64, 0-49), source and message type** (which draft you copied: LinkedIn note, email, both,
  none). Counts are always shown next to rates because samples are small.
- A short Claude summary ("Weekly report and suggestions" model) of who replied and why, from
  those numbers only (sent as untrusted data, since job titles come from job sites). Skipped
  with fewer than 3 applications.

**Teach node 2** (with each report, or **Ask for suggestions**): Claude compares scores with
outcomes and proposes up to 5 exact edits to the scoring prompt, each with a reason. Each
edit's "find" text must exist in the current prompt and may not remove a placeholder (checked
in code; retried once otherwise). Needs at least 5 scored applications.

- Nothing changes until you press **Accept**. An accepted edit becomes a new version of the
  scoring prompt (source "teach"); later runs score with it.
- **Reject** keeps the prompt as is. A suggestion whose text no longer exists because the
  prompt changed meanwhile is marked out of date instead of being applied.
- **Scoring prompt versions** lists every version; **Use this version** rolls back (or
  forward) without deleting anything.

## Adzuna and Jooble keys

Paste them in **Settings, Job sources and keys**. They are:

- encrypted with Fernet (AES + HMAC) before they reach the database;
- encrypted with a key in `~/.jobpilot/secret.key` (permissions `600`), kept apart from the
  database, so a copied `jobpilot.db` does not expose them;
- never returned by the API (Settings only shows "Saved" or "Not set");
- scrubbed from all log output and from run errors (Adzuna puts keys in the query string and
  Jooble in the URL path, so error messages never include URLs).

Limit of this protection: anyone who can read files as your macOS user can read both the key
and the database.

## Roadmap

| Phase | Scope |
| --- | --- |
| 1 | Skeleton, Settings, encrypted keys, Claude CLI wrapper, Check Claude (done) |
| 2 | Node 1: Adzuna, Jooble, Run now, Runs & logs, call counters (done) |
| 3 | Resume upload, text extraction, Claude to JSON, review and edit, versions, roles linked to resumes (done) |
| 4 | Node 2 scoring, Today, Tracker, paste full JD and re-score, **plus "Paste a job"**: add a job you found yourself (for example on LinkedIn or Indeed) by pasting its link and description; it is scored, tailored and tracked like any other job. JobPilot never opens or reads those sites. (done) |
| 5 | Node 3 tailored resume (DOCX + PDF), Node 4 recruiter messages (done) |
| 6 | Node 5 follow-ups, daily scheduler, catch-up run (done) |
| 7 | Node 7 weekly report, Teach node 2 (done) |
| 8 | One-command start (`./jobpilot`), full setup guide. No auto-start at login, by your choice: start JobPilot yourself; missed runs catch up on start. (done) |

## Local-only safeguards

- Backend binds to `127.0.0.1` only.
- Requests whose `Host` is not `127.0.0.1` / `localhost` are refused (blocks DNS rebinding).
- Writes coming from another website open in your browser (`Origin` not local) are refused.
- No accounts, no analytics, no fonts or scripts from the internet.

## Tests

```bash
./jobpilot test
```

Or separately: `cd backend && .venv/bin/pytest`, and `cd frontend && npx tsc -b && npm test`.

Backend tests use a fake `claude` executable (`backend/tests/fake_claude.py`); no network and no
real Claude calls.

## Developing (optional)

`./jobpilot` serves the built dashboard. To change the dashboard with live reload, run the
server and the Vite dev server in two terminals and open http://127.0.0.1:5173:

```bash
cd backend && .venv/bin/python -m jobpilot
```

```bash
cd frontend && npm run dev
```

## Layout

```
jobpilot                 the one command: setup, build, start, sign-in, doctor, test
backend/jobpilot/
  main.py            app factory, 127.0.0.1 binding, host/origin checks
  api.py             HTTP API
  claude/cli.py      claude -p wrapper (flags, env allowlist, JSON validation, usage limit)
  claude/check.py    Check Claude
  prompts/           default prompt templates (*.md) + versioning
  secret_store.py    encrypted keys + log redaction
  settings_schema.py every setting, with defaults
frontend/src/
  pages/settings/    Settings page, Check Claude panel, keys, roles, templates
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT. See [LICENSE](LICENSE).
