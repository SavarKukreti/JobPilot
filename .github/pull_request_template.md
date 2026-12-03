## What changed

<!-- One or two sentences. Link the issue: Closes #123 -->

## Why

## How you tested it

- [ ] `./jobpilot test` passes (backend pytest, dashboard type check and Vitest)
- [ ] New or changed behaviour has a test (a bug fix has a test that fails without the fix)
- [ ] Tried it in the dashboard (for visible changes: screenshot below, sample data only)

## Ground rules ([CONTRIBUTING.md](../blob/main/CONTRIBUTING.md#ground-rules))

- [ ] Still local-only: binds to 127.0.0.1, no new outside services, no telemetry, CDNs or web fonts
- [ ] Claude only through `claude -p` with the existing isolation flags; no `--bare`, no `ANTHROPIC_API_KEY`, no credential access
- [ ] No scraping; nothing is sent, posted or applied for the user
- [ ] Resume truth check and blocked downloads unchanged (or strengthened)
- [ ] Job and resume text still treated as untrusted; Claude replies still validated
- [ ] No keys, tokens, resumes or personal details in code, tests, screenshots or this description
- [ ] README updated if behaviour or setup changed

## Screenshots
