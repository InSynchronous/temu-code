<p align="center">
  <img src="docs/images/banner.png" alt="TemuBot — free model, still finds the failing test at 2am" width="720">
</p>

# TemuBot

![License: MIT](https://img.shields.io/badge/license-MIT-FB7701?style=for-the-badge)
![Python 3](https://img.shields.io/badge/python-3.x-FB7701?style=for-the-badge)
![Platform: macOS](https://img.shields.io/badge/platform-macOS-FB7701?style=for-the-badge)
![Chat: Telegram](https://img.shields.io/badge/chat-Telegram-FB7701?style=for-the-badge)
![Storage: SQLite](https://img.shields.io/badge/storage-SQLite-FB7701?style=for-the-badge)

TemuBot is my personal agent. It lives on my Mac, talks over Telegram and a local web dashboard, and handles the middle of my projects: reading threads, running coding jobs, sending approved messages, keeping notes.

The name is a joke about the pricing tier. The default model is the free one, and the bot still finds the failing test at 2am.

## screenshots

Telegram is where I actually talk to it:

<img src="docs/images/telegram.png" alt="TemuBot answering a chat on Telegram" width="320">

The dashboard shows chat, approvals, jobs, memory, and routines in one window:

<img src="docs/images/dashboard.png" alt="TemuBot dashboard with chat, approvals, and jobs" width="720">

Coding jobs run in the background and report back when the branch is ready:

<img src="docs/images/coding-job.png" alt="A finished TemuBot coding job in the dashboard" width="720">

The Discord DM harness triages DMs into lanes, drafts replies, and holds sends for approval — names redacted:

<img src="docs/images/dm-harness.png" alt="TemuBot Discord DM harness inbox and threads, with names redacted" width="720">

## what it does

- chats on Telegram and in web chat at `http://127.0.0.1:8789`; the agent API listens on `127.0.0.1:8792`
- runs coding jobs in git worktrees through the OpenCode CLI, then waits for your approval before merge or push
- sends messages, writes memory, and changes state only after an approval bound to the exact payload
- stores memory, reminders, and routines in SQLite under `~/.dispatch/agent/`
- calls MCP servers from the dashboard, including Composio backed Gmail, Docs, and Sheets tools if you connect them
- runs a guest secretary on Telegram for other people, with rate limits and no access to owner tools
- keeps a Discord DM harness that can draft replies in my voice, with outbound sends held for approval

## setup

You need macOS, Python 3, the OpenCode CLI signed in, and a Telegram bot from @BotFather if you want the Telegram side.

```
python3 -m venv harness/.venv
harness/.venv/bin/pip install playwright "mcp>=2"
cp .env.example .env
```

Fill in `.env`: `OPENCODE_API_KEY`, `TELEGRAM_BOT_TOKEN`, and your numeric id in `TELEGRAM_ALLOWED_USER_IDS`. Everything agent related is prefixed `DISPATCH_` in that file, including `DISPATCH_MODEL`.

Default model is `muse-ember-1.1-free`. Set `DISPATCH_MODEL` and `DISPATCH_MODEL_KEY` if you would rather pay for a hosted model. Honestly that split matters: the free tier can refuse direct API calls that come from outside OpenCode, so chat can error while CLI coding jobs keep working.

Deploy:

```
./deploy/install.sh
```

That copies the app to `~/.dispatch/app` and runs the dashboard, harness, and agent as LaunchAgents (`ai.dispatch.*`). launchd on macOS cannot read `~/Documents` without Full Disk Access, which is why the copy lives in your home directory.

## approvals and pause

Pause is a hard stop: messages that arrive while paused get ignored instead of queued. Sends, merges, pushes, and memory writes stop for approval, and the approval names the exact text or patch. Interrupted outbound sends become `uncertain` rather than retrying blind.

From owner chat you can type `/yolo on` or `/yolo off` to switch auto-approval. Leave it off unless you enjoy finding out what the bot did by reading git log.

## tests

```
./scripts/test.sh
```

Runs recovery, rule, backend, and outbound tests, agent unit and end to end tests, a fake DM smoke test, and the Playwright UI smoke suite. Agent tests use fake services and temp homes, so they never touch live state.

## layout

- `agent/` the TemuBot runtime: coordinator, tools, coding jobs, memory, channels, secretary
- `dashboard/` web UI and server for chat, approvals, jobs, and settings
- `harness/` Discord DM harness, triage, reply drafting, profiles
- `mcp_server/` MCP server over the dashboard API
- `deploy/` LaunchAgent templates and install scripts
- `tests/` agent, harness, fake DM, and UI smoke suites

State, the database, logs, and tokens live outside the repo under `~/.dispatch/`. `.env` is gitignored and stays that way.
