# Dispatch UI smoke suite

Playwright tests for `dashboard/static`. There are two suites that share one
runner and one mocked API layer: the 60 DM console cases load `/harness.html`,
and the 14 agent harness cases in `agent_tests.py` load `/` with a richer fixture.
Every `/api/*` response is mocked in the browser, so the suite can exercise
filters, views, threads, approvals, diffs, runs, tools, themes, shortcuts, and
empty/error states without reading or writing live data.

## Run

From the repository root:

```
harness/.venv/bin/python tests/ui/smoke.py
```

The dashboard server must already be running:

```
python3 dashboard/server.py
```

Then open `http://127.0.0.1:8789` once to confirm it answers. The suite checks
the origin before launching Chromium and prints the start command if it cannot
reach it.

If Chromium is missing:

```
harness/.venv/bin/playwright install chromium
```

## Options

```
--base-url URL     dashboard origin (default http://127.0.0.1:8789)
--grep TEXT        only run cases whose name contains TEXT
--headed           show the browser
--list             list case names, then exit
--viewport WxH     viewport for non-mobile cases (default 1280x900)
```

Examples:

```
harness/.venv/bin/python tests/ui/smoke.py --grep thread
harness/.venv/bin/python tests/ui/smoke.py --headed --grep theme
```

## Result codes and exit status

- `PASS` — the case passed and the page produced no page errors, console
  errors, failed requests, HTTP errors, or POST requests.
- `FAIL` — a real assertion failure, with expected/actual diff.
- `XFAIL` — a known UI bug recorded in `FINDINGS.md`. The case still runs.
- `XPASS` — a known bug no longer fails. That is treated as a suite failure so
  the `xfail` marker and `FINDINGS.md` entry get removed.

Exit status is 0 only when there are no `FAIL` or `XPASS` cases. Run results are
deterministic enough to use as a pre-merge check.

## What is mocked

`mock.py` intercepts `**/api/**` before any page script runs. It answers:

| Endpoint | Fixture |
| --- | --- |
| `/api/status` | live harness, send ready, Friend5 and Friend1 armed |
| `/api/lanes` | six lanes plus Group DMs and Other |
| `/api/threads` | nine threads: one paused, one AI, one group, two old |
| `/api/activity` | one held needs item and one replied message-log row |
| `/api/needs` | unfiltered important items with no reply and no skip |
| `/api/standing` | two goals (Friend5, friend2) |
| `/api/advice` | one Friend5 advice item |
| `/api/thread/*` | Friend5 has 41 messages; a target thread carries the fixed `at` deep link |
| `/api/proactive` | no active draft |
| `/api/personas` | Ahsan (self), Friend5, Kaida |
| `/api/log` | one fake run-log line |
| `/api/agent/*` | token-gated agent fixture: 2 messages, 1 pending approval, 1 running run + 1 done run, 1 queued job + 1 done job, 3 events, 2 memories, 2 reminders, 1 routine, 2 MCP servers with 3 tools; missing or wrong Bearer token returns 401 |

`index.html`, `ui.css`, `app.js`, `harness.html`, `harness.css`, and
`harness.js` are served by the real dashboard, not intercepted, so the suite
always tests the current UI files.

Reads are deterministic. Non-agent writes are refused: every non-GET
dashboard `/api/*` request gets a 500 and is recorded as a hard failure. Agent
writes to `/api/agent/*` require the fixture Bearer token, update the in-memory
fixture copy inside the browser context, and are recorded in `d.agent_writes`;
they never touch live state or files. The suite never clicks dashboard pause,
send, queue, clear, arm, scan, or save. Only two deliberate exceptions exist:

- `/favicon.ico` is intercepted with a 204 so Chromium does not log a 404.
- Error cases deliberately return a mocked 500 (status load and thread load) or
  a 404 (missing thread), and allow only those responses and their console
  messages.

A reload can cancel an in-flight `/api/` poll. Those `net::ERR_ABORTED`
requests are recorded but do not fail a case; any other failed request does.

## Cases

1. **Inbox** — goals, threads, needs, counts, visual order, Friend5 filter shows
   one thread while six goal slots stay global, All lanes restores, clear-pauses
   label is scoped to the filtered lane.
2. **Goal editor** — one editor below the grid, grid still six slots, selected
   slot marked, close, moving between slots, full-width span, no empty columns,
   Escape closing immediately with focus kept on the slot across a poll.
3. **Views** — Inbox / Lanes / Voices round trip, lane strip visibility, picker
   updates profile and URL, inbox filter survives, All lanes still works,
   unsaved persona edits survive an external active-voice change.
4. **Add and clone** — both forms open, cancel, and send no request.
5. **Thread** — open from a filtered inbox, strip hidden, `?thread` URL, UI back
   returns to the filter and to the thread row's focus, message-log entry focus
   returns with the log still open, internal scroll, transcript tabindex plus
   PageDown/PageUp, goal-line states, `at` deep-link centering.
6. **Thread errors** — failed load shows a fixed error toast and a working
   retry, 404 thread state, retry clears the old toast, toast `pointer-events`
   do not block lane chips at 1280 or 390px.
7. **Deep links and history** — `?lane`, `?view=lanes&lane`,
   `?view=personas&persona`, `?thread`, `?kind`/`?q` reload round trip, `?q`
   opening the message log, browser back and forward.
8. **Mobile 390px** — inbox, thread, Lanes, Voices, goal editor, lane-strip
   horizontal scroll, header actions above the message pane.
9. **Themes** — meta `theme-color`, localStorage persistence, computed contrast
   in dark and light for inbox and conversation surfaces.
10. **Runtime** — no page errors, console errors, failed requests, HTTP errors,
    or mutation requests across the main routes.
11. **Keyboard** — Tab reaches lane chips, view tabs, thread rows, and header
    buttons; each shows a focus ring; focus reaches the footer and leaves the
    page instead of trapping.
12. **Empty states** — no goals, no threads, no needs, empty activity, and a
    visible error when the status API fails.
13. **Audit regressions** — Needs stays populated while the log is filtered or
    searched; Failed filter and status error count; failed polls turn the state
    pill red and recover; last poll visibility at 768/390; optional backend
    heartbeat fields in the status tooltip; cloned voice names in thread view;
    target heights; skip-reason toggles; focus restore and accessible labels,
    live status regions, reduced-motion scroll, clone step-1 Enter guard, and
    the `/` search shortcut.
14. **Agent view** — tab and `?view=agent` routing, token gate and 401 clearing,
    chat send/Enter/Shift+Enter, safe escaping, polling after last id, approval
    approve/deny and args, pause/resume/stop, memory/reminder/routine CRUD and
    run/toggle, MCP add/refresh/delete and tool search, job cancel and event
    timeline, empty states, inline panel errors with retry, responsive
    390/768/1024/1440 layout, target sizes, accessible labels, and dark/light
    contrast.
15. **Agent mocks** — all agent endpoints from `docs/agent/CONTRACTS.md`,
    including `/api/agent/skills`, are answered from the fixture; missing or
    wrong Authorization headers get 401.

## Layout

```
tests/ui/
  smoke.py     runner, CLI, pass/fail counts
  tests.py     the 59 cases
  mock.py      route interception and runtime-error collection
  fixture.py   deterministic API payloads
  checks.py    assertion helpers, overflow, focus, contrast sampling
  README.md    this file
  FINDINGS.md  real UI bugs the suite reports
```

## Adding a case

Add a `@ui_test("name")` function in `tests.py`. A case that takes `d` gets a
fresh mocked context. A case that takes `browser` creates its own viewport (the
mobile cases do this). Use `d.overrides` / `d.fixture` mutations before `d.goto`
for alternate data, and call `dashboard.finish()` only through the runner (the
browser-based cases call it themselves).

Keep assertions on visible state or computed geometry. Do not assert on the
clock beyond broad labels: fixture timestamps are relative to the run.

## Known failures

None. All 59 cases pass. The runner still supports `xfail` and `XPASS` for
future findings: mark a case `xfail=True`, and if it starts passing the run
reports `XPASS` and exits 1 so the marker is removed. See `FINDINGS.md` for the
bugs found and verified fixed during this work.

For local runs where the live dashboard serves a deployed copy of the static
files, set `DISPATCH_UI_BASE_URL` and pass `--base-url` to point browser cases
at a server rooted in the workspace `dashboard/static` directory.
