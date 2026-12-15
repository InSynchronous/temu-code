# ahsan clone

A project to build an AI that writes and talks like Ahsan, split into two modes: short Discord chat and long-form blog prose. Nothing is trained. The repo holds the corpus, a prompt-only baseline and grading site, a live Discord DM harness, a local dashboard, and an MCP server for driving the dashboard.

## what's here

- **clone / eval (`eval/`, `data/`)**: per-friend lane cards, prompt baseline conditions, held-out split, blind grading site on port 8787, practice chat on 8788, and research notes. The baseline runs through the local OpenCode service and sends real chat text to hosted DeepSeek; read the privacy caveat in `eval/README.md`.
- **DM harness (`harness/`)**: Playwright polls Discord DMs through a persistent profile, stores messages in `harness/harness.db`, triages with a direct model API, sends macOS notifications for important messages, and drafts or sends casual replies through per-lane cards and examples. It publishes `state["harness:heartbeat"]`, collects read-only Discord friend presence from the page Gateway and stores it in `state["presence:snapshot"]`, and recovers from a closed browser with `browser_restart` events.
- **dashboard (`dashboard/`)**: local agent harness at `http://localhost:8789` plus the DM console at `/harness.html`. The harness has multi-session chat, inline approvals, run transcripts, audit logs, worktree diffs with merge/cancel, tools and MCP controls, memory, reminders, routines, a context inspector with a Discord presence card, and a command palette. The DM console holds the original inbox, threads with presence pills, goals, lanes, voices, advice, and logs. Neither UI sends Discord messages directly; they write controls and queued outbound rows into SQLite and the harness sends them.
- **personal agent (`agent/`)**: local daemon with its own identity. Text it from the agent harness or Telegram; it remembers facts, sets reminders and routines, searches the web, reads images attached to prompts (WebChat uploads and Telegram photos), uses MCP tools, starts background coding jobs in isolated git worktrees, and sends Discord messages through the same Dispatch approval and outbound path. See `docs/agent/README.md`.
- **MCP server (`mcp_server/`)**: stdio server that drives the same dashboard HTTP API, so an agent can read state, set goals, manage lanes and voices, and queue openers. It also exposes `dispatch_send_dm` over the outbound queue.

## setup

Prerequisites: Python 3, Discord login in Chromium through Playwright, and a local authenticated OpenCode desktop service for eval and practice.

```
python3 -m venv harness/.venv
harness/.venv/bin/pip install playwright 'mcp>=2'
harness/.venv/bin/playwright install chromium
cp .env.example .env
```

Edit `.env` as needed: `OPENCODE_API_KEY` (or let the harness read the local OpenCode credential), model, lane seeds, pacing, and proactive settings. `.env` is gitignored.

Log in to Discord once:

```
harness/.venv/bin/python harness/run.py --login --platforms discord
```

The profile persists in `harness/profiles/discord/` (gitignored). Instagram is disabled by default; `--platforms discord,instagram` or `HARNESS_PLATFORMS=discord,instagram` enables it.

## commands

Harness dry pass, no sending:

```
harness/.venv/bin/python harness/run.py --once --no-notify
harness/.venv/bin/python harness/run.py --once
```

Live harness (polling, notifications, drafts; still no sends without `--send`):

```
harness/.venv/bin/python harness/run.py
```

Live harness with casual replies and queued openers enabled:

```
harness/.venv/bin/python harness/run.py --send
```

Dashboard:

```
python3 dashboard/server.py
# http://localhost:8789 (agent harness) and /harness.html (DM console)
# launch with DASHBOARD_HOST=127.0.0.1 for local-only access
```

Online backup of both deployed SQLite databases:

```
./scripts/backup.sh
```

Agent daemon (dashboard should be running; token at `~/.dispatch/agent/agent.token`):

```
harness/.venv/bin/python -m agent
# http://127.0.0.1:8792/health
```

MCP server (dashboard must already be running):

```
harness/.venv/bin/python mcp_server/server.py
# or mcp_server/run.sh
```

Eval baseline and grading (uses local OpenCode service; `eval/runs/` is gitignored):

```
python3 eval/select_data.py
python3 eval/generate.py --workers 4
python3 eval/auto_report.py eval/runs/<run>
python3 eval/per_person_report.py eval/runs/<run>
python3 eval/build_items.py eval/runs/<run>
python3 eval/server.py --run eval/runs/<run>
# open http://127.0.0.1:8787, then after grading:
python3 eval/report.py eval/runs/<run>
```

Practice chat:

```
python3 eval/practice_server.py
# http://127.0.0.1:8788
```

Tests:

```
scripts/test.sh
```

`scripts/test.sh` runs the recovery, rule, backend, and outbound tests under `tests/harness/`, the agent unit and end-to-end tests under `tests/agent/`, the fake DM smoke test (`tests/fake_dm/smoke.py`), and the Playwright UI smoke suite (`tests/ui/smoke.py`: 60 DM console cases at `/harness.html` plus 14 agent harness cases at `/`). The UI suite mocks every `/api/*` response in the browser and loads the real static files from a dashboard at `http://127.0.0.1:8789`. If nothing is answering there, `scripts/test.sh` starts a temporary dashboard on `127.0.0.1:8789` with a temp database and logs, waits for `/api/status`, runs the suite, and stops it. If a dashboard already answers there, it reuses it and leaves it running.

Individual tests use `harness/.venv/bin/python`:

```
harness/.venv/bin/python tests/harness/test_recovery.py
harness/.venv/bin/python tests/harness/test_rules.py
harness/.venv/bin/python tests/harness/test_backend.py
harness/.venv/bin/python tests/harness/test_outbound.py
harness/.venv/bin/python tests/agent/test_unit.py
harness/.venv/bin/python tests/agent/test_agent.py
harness/.venv/bin/python tests/fake_dm/smoke.py
harness/.venv/bin/python tests/ui/smoke.py
```

All tests use temporary databases and logs or mocked APIs; they don't touch the live harness database, logs, or processes.

## deploy

Deploy the dashboard and Discord harness as per-user macOS LaunchAgents:

```
./deploy/install.sh
```

The script syncs a self-contained copy to `~/.dispatch/app` (outside TCC-protected
`~/Documents`), copies the live database and state on the first run, clones this
repo to `~/.dispatch/projects/ahsan-clone` for coding jobs, and starts
`ai.dispatch.dashboard`, `ai.dispatch.harness`, and `ai.dispatch.agent`. They
start at login and restart after crashes. Open `http://172.17.56.161:8789` from
a phone on the same LAN, or `http://127.0.0.1:8789` on this Mac, then paste the
token from `~/.dispatch/agent/agent.token` in the agent harness at `/`. The original DM console stays at `/harness.html`. Logs live under
`~/.dispatch/app/harness/logs/`; `./deploy/uninstall.sh` stops and removes the
services without deleting deployed data. This is LAN-only: the dashboard has no
login and holds private DMs, so do not expose it to the public internet.

## safety notes

- No sending by default. The harness only sends when started with `--send`. Important messages only get a macOS notification and are never auto-replied. The dashboard never sends; it queues openers and the harness sends them.
- `--send` uses your real Discord account and sends as you. Platform automation is against Discord and Instagram terms of service; use your own account at your own risk. The token is captured in memory and never logged or written to the database.
- Do not commit `.env`, `harness/harness.db`, `harness/logs/`, `harness/profiles/`, `harness/media/`, or `eval/runs/`. They are gitignored.
- The dashboard binds `0.0.0.0:8789` with no authentication. Anyone on the LAN can read message text and write controls. Use `DASHBOARD_HOST=127.0.0.1` to keep it local. Host headers are allowlisted, POSTs require JSON and same-origin Origin, and cached media is raster-only; LAN hostnames beyond IP literals and `localhost` need `DASHBOARD_ALLOWED_HOSTS`.
- Agent APIs bind loopback and require the bearer token. Actions that send a Discord message, change Dispatch state, merge code, or write memory after tool output need an approval bound to the exact payload. Any contact, including Friend4 and friend2, can be messaged when the owner asks and approves the exact recipient and text; nothing sends automatically. Global pause stays a hard stop, and interrupted outbound rows become `uncertain` instead of resending. Coding jobs run in worktrees under allowed roots.
- Telegram is optional and requires `TELEGRAM_BOT_TOKEN` plus either a numeric ID in `TELEGRAM_ALLOWED_USER_IDS` or a username in `TELEGRAM_ALLOWED_USERNAMES`. Without them the agent is WebChat only. Telegram approval prompts use inline buttons for allowlisted admins. Coding workers run OpenCode CLI with a scrubbed environment.
- Harness triage and reply calls send message text to the direct OpenCode Go API. The eval baseline sends real chat contexts and blog paragraphs through the local OpenCode service to hosted DeepSeek, which breaks the project's local-first rule; see `eval/README.md`.
- The live harness database currently contains a couple of test rows (`discord:test-goal-send`, test goal records). Use temp databases for testing and don't treat the live DB as a clean baseline dataset.

## file map

- [PROMPT.md](PROMPT.md): the brief, data inventory, gaps, path, constraints.
- [PRODUCT.md](PRODUCT.md): product scope, capabilities, evidence, principles.
- [DESIGN.md](DESIGN.md): dashboard design tokens and layout rules.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): live harness, dashboard, eval, storage, flows, failure handling.
- [harness/README.md](harness/README.md): harness design, setup, policy, auto-reply, hyper, proactive openers, logs.
- [dashboard/README.md](dashboard/README.md): dashboard features, pause, goals, writes, configuration, security.
- [docs/agent/README.md](docs/agent/README.md) and [docs/agent/CONTRACTS.md](docs/agent/CONTRACTS.md): agent architecture, tools, approvals, MCP, Telegram, coding jobs, and API contracts.
- [mcp_server/README.md](mcp_server/README.md): MCP tools, resources, client config.
- [eval/README.md](eval/README.md): baseline conditions, split, links, current results, grading, practice, caveats.
- [tests/fake_dm/README.md](tests/fake_dm/README.md): fake Discord/model smoke test.
- [tests/ui/README.md](tests/ui/README.md): Dispatch UI smoke suite.
- [tests/harness/test_recovery.py](tests/harness/test_recovery.py): closed Playwright page/browser recovery tests.
- [tests/harness/test_rules.py](tests/harness/test_rules.py): refusal rules, media validation, cursor commit, model failure, and `harness:heartbeat` tests.
- [tests/harness/test_backend.py](tests/harness/test_backend.py): `/api/needs`, status, host/JSON/media hardening, WAL, and migration tests.
- [tests/harness/test_outbound.py](tests/harness/test_outbound.py): approved outbound queue store, API, proxy, and consumer guards.
- [tests/agent/README.md](tests/agent/README.md): agent test layout and fakes.
- [scripts/test.sh](scripts/test.sh): single test runner.
- [scripts/backup.sh](scripts/backup.sh): SQLite backup for deployed harness and agent databases.
- [deploy/README.md](deploy/README.md): LaunchAgents deployment, logs, and uninstall steps.
- [dashboard/PLAN.md](dashboard/PLAN.md): superseded original dashboard plan, kept for history.
- [eval/personality-analysis.md](eval/personality-analysis.md), [eval/research-similar-products.md](eval/research-similar-products.md), [eval/instagram-analysis.md](eval/instagram-analysis.md): lane, research, and reel analysis.
