<p align="center">
  <img src="docs/images/banner.png" alt="TemuBot: grokbot for the poors" width="720">
</p>

# TemuBot

![License: MIT](https://img.shields.io/badge/license-MIT-2ea44f?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.x-3776AB?style=flat-square&logo=python&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-bot-229ED9?style=flat-square&logo=telegram&logoColor=white)
![Discord](https://img.shields.io/badge/Discord-DM_harness-5865F2?style=flat-square&logo=discord&logoColor=white)
![OpenCode](https://img.shields.io/badge/coding_jobs-OpenCode_CLI-000000?style=flat-square&logo=opencode&logoColor=white)

TemuBot is my personal agent. It currently lives on my Mac (can run on anything), running a web dashboard and a telegram bot which I can use to prompt it from anywhere in the world. I can task it with fixing bugs, making new websites, and doing research for me.


**TemuBot can also talk to your friends for you. It features a custom Discord selfbot harness that acts on your behalf and replies back to the useless reels your friends send you.**

## what it does

- chats on Telegram and in web chat at `http://127.0.0.1:8789`; the agent API listens on `127.0.0.1:8792`
- runs coding jobs in git worktrees through the OpenCode CLI, then waits for your approval before merge or push
- drives websites interactively in a persistent logged-in Chrome profile (open, click, fill, press, scroll) for sites with no API, returning page text and a screenshot receipt; actions stop for approval unless yolo mode is on
- sends messages, writes memory, and changes state only after an approval bound to the exact payload
- stores memory, reminders, and routines in SQLite under `~/.dispatch/agent/`
- calls MCP servers from the dashboard, including Composio backed Gmail, Docs, and Sheets tools if you connect them
- runs a guest secretary on Telegram for other people, with rate limits and no access to owner tools
- keeps a Discord DM harness that can draft replies in my voice, with outbound sends held for approval

## Screenshots

I DM it on Telegram to do my daily tasks:

<img src="docs/images/telegram.png" alt="TemuBot answering a chat on Telegram" width="720">

The dashboard shows chat, approvals, jobs, memory, and routines in one window:

<img src="docs/images/dashboard.png" alt="TemuBot dashboard with chat, approvals, and jobs" width="720">

Coding jobs run in the background and report back when the branch is ready:

<img src="docs/images/coding-job.png" alt="A finished TemuBot coding job in the dashboard" width="720">

The Discord DM harness triages DMs into lanes, drafts replies, and holds sends for approval (names redacted):

<img src="docs/images/dm-harness.png" alt="TemuBot Discord DM harness inbox and threads, with names redacted" width="720">

## setup

You need macOS, Python 3, the OpenCode CLI signed in, and a Telegram bot from @BotFather if you want the Telegram side.

```
python3 -m venv harness/.venv
harness/.venv/bin/pip install playwright "mcp>=2"
cp .env.example .env
```

Fill in `.env`: `OPENCODE_API_KEY`, `TELEGRAM_BOT_TOKEN`, and your numeric id in `TELEGRAM_ALLOWED_USER_IDS`. Everything agent related is prefixed `DISPATCH_` in that file, including `DISPATCH_MODEL`.

Default model is `muse-ember-1.1`. Set `DISPATCH_MODEL` and `DISPATCH_MODEL_KEY` if you would rather pay for a hosted model. `muse-ember-1.1` runs through the Go endpoint with your account key, so a Go subscription is what serves chat; other `-free` slugs use the public free endpoint instead.

Deploy:

```
./deploy/install.sh
```

That copies the app to `~/.dispatch/app` and runs the dashboard, harness, and agent as LaunchAgents (`ai.dispatch.*`). launchd on macOS cannot read `~/Documents` without Full Disk Access, which is why the copy lives in your home directory.

## approvals and pause

Pause is a hard stop: messages that arrive while paused get ignored instead of queued. Sends, merges, pushes, and memory writes stop for approval, and the approval names the exact text or patch. Interrupted outbound sends become `uncertain` rather than retrying blind.

From owner chat you can type `/yolo on` or `/yolo off` to switch auto-approval. Leave it off unless you enjoy finding out what the bot did by reading git log.

Type `/model deepseek` to run main chat replies on DeepSeek V4.1 Flash, `/model muse` to go back to the free Muse Ember default, `/model reset` to clear the override, and `/model` alone to see which model is active. Asking in plain language works too, since the bot has a `set_model` tool for it.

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
