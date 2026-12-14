# Dispatch agent

Dispatch is a local personal agent that runs alongside the DM harness. You text
it from the dashboard's Agent tab or from Telegram, and it can answer, remember
things, set reminders, run routines, call MCP tools, start background coding
jobs in isolated git worktrees, and queue approved Discord messages through the
DM harness.

It does not replace the DM harness or its guards. Friend messages go through the
same outbound queue, global pause, hard-deny lanes, and per-thread checks.

## pieces

- `agent/daemon.py` runs an HTTP API on `127.0.0.1:8792` and workers for the
  coordinator, jobs, scheduler, outbox, Telegram polling, and MCP refresh.
- `agent/orchestrator.py` builds the system prompt from `agent/identity/` and
  `agent/skills/`, calls the model with tool schemas, runs policy, suspends for
  approvals, and sends short text messages back to the owner's channel.
- `agent/policy.py` enforces risk tiers in code. Read tools run directly, local
  actions such as memory and reminders run directly, and external side effects
  need an exact-payload approval. Unknown MCP tools default to approval.
- `agent/approvals` records live in `agent.db`: tool, canonical JSON args, a
  SHA-256 payload hash, a short code, expiry (30 minutes by default), and
  status. Approving executes that exact payload once. Editing the args or
  replaying a decided approval fails. Anything that needs approval after a tool
  returned untrusted content is flagged.
- `agent/coding.py` creates a git worktree under `~/.dispatch/workspaces/`,
  runs OpenCode CLI there with a scrubbed environment, checks changed paths
  against allowed roots and `allowed_paths`, commits the branch, and wakes the
  parent conversation when the job finishes. Merging is a separate approval.
- `agent/mcp_registry.py` connects stdio and Streamable HTTP MCP servers, stores
  discovered tools with schema hashes, disables a tool if its schema changes,
  and calls tools through the same policy. Tools are named
  `mcp__<server>__<tool>`.
- `agent/channels.py` owns WebChat message delivery, Telegram polling/sending,
  and the agent outbox. Telegram accepts only allowlisted numeric user IDs.
- `agent/scheduler.py` fires reminders, runs routines (`every 10m`, `hourly`,
  `daily HH:MM`, `weekdays HH:MM`, `weekly mon HH:MM`, or five-field cron like
  `0 9 * * 1`), and expires approvals.

## runtime data

- `$DISPATCH_HOME/agent/agent.db` (default `~/.dispatch/agent/agent.db`): messages,
  runs, jobs, approvals, audit log, memory FTS, reminders, routines, MCP servers,
  and outbox.
- `$DISPATCH_HOME/agent/agent.token`: bearer token, mode 600. The agent API
  returns 401 without `Authorization: Bearer <token>`.
- `$DISPATCH_HOME/workspaces/`: coding worktrees.

## dashboard

The dashboard proxies `/api/agent/*` to `127.0.0.1:8792` and forwards your
`Authorization` header. Open **Agent**, paste the token once, and you get chat,
approval cards, runs, jobs, memory, reminders, routines, and MCP server
controls. There is no token in the static bundle. The proxy returns 502 if the
agent daemon is down.

## tools

Dispatch tools: status, threads, conversation, needs, lanes, goals, advice, log,
outbound list, send DM, set/complete goal, chat AI/pause, hyper, advice,
handle needs, clear pauses. Memory: remember, search, forget. Reminders: add,
list, cancel. Coding: list projects, start/status/diff/cancel/merge. MCP: every
enabled tool from configured servers. `tool_search` searches the catalog.

Approval cards show the exact action, for example:

```
send Roger: "yo can u call me?" (thread is paused; this overrides the pause for one message)
```

Reply `yes CODE` or `no CODE` in chat, or press Approve/Deny in the dashboard.
Multiple pending approvals require the 4-character code. `stop` cancels active
runs and coding jobs. The pause switch stops new runs, tools, reminders, and
outbox sends.

## approved outbound messages

`dispatch_send_dm` resolves the recipient to a Dispatch thread, checks hard-deny
lanes (`HARNESS_HARD_DENY_LANES`, default `imnotthatsmart,nimish,pivonka`),
creates an approval, and on approval posts to the dashboard's
`POST /api/outbound`. The harness consumes the queue when
`HARNESS_OUTBOUND_QUEUE=1`. It leaves rows queued while global pause is on,
refuses group threads, refuses paused threads unless the approval is present
and force is set, sends through the normal Discord source once per row, and
records the reply and event. Rows interrupted while `sending` become `error`
(`uncertain`) on restart instead of being resent.

## Telegram setup

1. Create a bot with `@BotFather` and copy the token.
2. Put `TELEGRAM_BOT_TOKEN=...` and `TELEGRAM_ALLOWED_USER_IDS=<your numeric id>` in `.env`.
3. Rerun `./deploy/install.sh` or restart `python -m agent`.
4. Text the bot. Replies go back to the same chat through the agent outbox.

No token means WebChat only. Unknown Telegram senders are ignored and logged as
`channel_blocked`.

## MCP setup

Add a server from the Agent tab or:

```
curl -X POST http://127.0.0.1:8792/api/agent/mcp \
  -H "Authorization: Bearer $(cat ~/.dispatch/agent/agent.token)" \
  -H 'Content-Type: application/json' \
  -d '{"name":"fetch","transport":"stdio","command":"uvx","args":["mcp-server-fetch"]}'
```

HTTP transport: `{"name":"remote","transport":"http","url":"https://..."}`.
Schema changes disable that tool until refreshed and reviewed. MCP server
processes get a scrubbed env plus the server's configured `env`.

## coding projects

Allowed roots come from `DISPATCH_ALLOWED_ROOTS` (default
`~/.dispatch/projects`). The deploy script clones this repo there once on first
install because macOS launchd jobs cannot read `~/Documents` without Full Disk
Access. Point `DISPATCH_ALLOWED_ROOTS` at other directories outside protected
folders for more projects. A job runs an instruction in a worktree and returns
branch, changed files, diff, and a commit; `coding_merge` is the only way the
repo's main checkout changes, and it requires approval.

## tests

```
harness/.venv/bin/python tests/agent/test_unit.py
harness/.venv/bin/python tests/agent/test_agent.py
```

The end-to-end suite starts the real daemon as a subprocess against fake model,
Dispatch, Telegram, MCP, and coding-worker services using temp homes and ports.
It never touches the live database, profiles, or processes.
