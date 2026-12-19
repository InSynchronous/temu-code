# TemuBot agent

TemuBot is a local personal agent that runs alongside the DM harness. You text
it from the agent harness at `/` or from Telegram, and it can answer, remember
things, set reminders, run routines, call MCP tools, start background coding
jobs in isolated git worktrees, and queue approved Discord messages through the
DM harness.

It does not replace the DM harness or its guards. Friend messages go through the
same outbound queue, global pause, exact-payload approvals, and per-thread checks.

## pieces

- `agent/daemon.py` runs an HTTP API on `127.0.0.1:8792` and workers for the
  coordinator, jobs, scheduler, outbox, Telegram polling, and MCP refresh.
- `agent/orchestrator.py` builds the system prompt from `agent/identity/` and
  `agent/skills/`, calls the model with tool schemas, expands attached prompt
  images into vision content for the model, runs policy, suspends for
  approvals, and sends short text messages back to the owner's channel. For a
  fresh owner message, before the tool-capable turn starts, one cheap model call
  to `DISPATCH_PROGRESS_MODEL` (default `muse-ember-1.1`, the free
  flash slug exposed by `opencode models`, single attempt with a 6s timeout and
  `max_tokens=512` so reasoning tokens don't consume the whole budget) drafts a
  short natural working-on-it line such as "on it" or "looking at that now"
  when tool work is needed; direct answers get no line. The line is sent
  immediately on WebChat and Telegram, and a draft model error, malformed
  response, or timeout falls back to no line instead of failing or delaying the
  main turn. There is no hardcoded
  "checking <topic>" fallback and the system prompt no longer asks the main
  model to write progress lines. Direct commands execute without re-asking for
  confirmation already given. Main model HTTP calls retry transient transport
  resets, HTTPException/RemoteDisconnected, TLS/timeout and 5xx/429 errors once
  before surfacing an error.
- `agent/media.py` validates raster image attachments (PNG/JPEG/GIF/WebP by
  magic bytes, 10 MB max, 4 per message), stores them under
  `$DISPATCH_HOME/agent/uploads/`, and serves authenticated media.
- `agent/screenshots.py` opens a public web page in headless Chrome with
  Playwright and stores a viewport or full-page screenshot in agent media. It
  needs no macOS Screen Recording permission.
- `agent/web.py` implements read-only `web_search` and `web_fetch` tools
  (public http/https only, private networks blocked, 600 KB page cap).
- `agent/policy.py` enforces risk tiers in code. Read tools run directly.
  Persistent local actions such as memory and reminders run directly unless a
  tool has already returned untrusted content in that run (then they need
  approval too). Safe local controls run directly even after untrusted output:
  isolated `coding_start`/`coding_cancel` worktrees, Chrome `take_screenshot`,
  and reversible TemuBot chat switches (`dispatch_set_chat_paused`,
  `dispatch_set_chat_ai`, `dispatch_set_hyper`, `dispatch_clear_pauses`,
  `dispatch_mark_handled`). External sends, message-queueing changes, and
  `coding_merge`/`coding_push` still need an exact-payload approval. Unknown
  MCP tools default to approval.
- `agent/approvals` records live in `agent.db`: tool, canonical JSON args, a
  SHA-256 payload hash, a short code, expiry (30 minutes by default), and
  status. Approving executes that exact payload once. Editing the args or
  replaying a decided approval fails. Anything that needs approval after a tool
  returned untrusted content is flagged.
- `agent/coding.py` keeps one active worktree and OpenCode session per repo
  under `~/.dispatch/workspaces/` and continues the session on follow-up jobs
  by passing `--session <id>` (each job gets a fresh branch from the repo's
  current HEAD). `fresh_session=true` starts a new session and worktree. It runs
  OpenCode CLI with a scrubbed environment, checks the complete branch diff from
  the base commit against allowed roots and `allowed_paths` (including worker
  self-commits and both sides of renames), commits any remaining changes, and
  wakes the parent conversation when the job finishes. Merging re-validates the
  diff and branch tip and is a separate approval. Pausing requeues running jobs
  and stops their workers.
- `agent/mcp_registry.py` connects stdio and Streamable HTTP MCP servers, sends
  optional HTTP headers for remote servers, stores discovered tools with schema
  hashes, disables a tool if its schema changes, and calls tools through the
  same policy. Tools are named `mcp__<server>__<tool>`. Header values stay out
  of `GET /api/agent/mcp` responses.
- `agent/channels.py` owns WebChat message delivery, Telegram polling/sending,
  and the agent outbox. Telegram accepts only allowlisted numeric user IDs or
  usernames, downloads `photo` and image `document` attachments from allowlisted
  senders, sends text via `sendMessage` and approved images via multipart
  `sendPhoto`, advances its poll offset only after the update is stored,
  delivers long replies in full as multiple chunks, and marks ambiguous send
  failures `uncertain` instead of retrying and risking duplicates.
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
`Authorization` header. `/` is the agent harness: a three-pane workspace with a
session sidebar, a conversation timeline that mixes messages, tool activity,
inline approval cards, and job cards, and a context inspector. Views cover
approvals, run transcripts with tool audit rows, coding jobs with full diffs
and owner merge/cancel controls, tools and MCP servers, memory, and reminders
and routines. It also has session create/rename/pin/archive, per-session drafts,
safe markdown/code blocks, command palette (`Ctrl/Cmd+K`), shortcuts (`N`, `/`,
`?`), pause/stop, theme toggle, and responsive drawers down to 390px.

The original DM console remains at `/harness.html` with inbox, threads, goals,
lanes, voices, advice, and logs. The agent harness composer attach button (and
clipboard paste) sends up to four raster images with a message and renders
owner attachments in the timeline. DM thread rows show a Discord presence pill
(online, idle, dnd, offline) when the harness has collected presence, and the
agent harness inspector has a Discord presence card. Paste the token on the first harness load; it
stays in localStorage and goes only in the Authorization header. There is no
token in the static bundle. The proxy returns 502 if the agent daemon is down.

## voice

The agent's own chat voice follows Ahsan's texting style: short, lowercase-leaning,
dry, concrete, and allergic to assistant filler. It is a style, not an identity
swap. TemuBot still says it is TemuBot and never invents personal facts.
Messages to friends remain Ahsan's voice through the approval path. The style
rules live in `agent/identity/SOUL.md` and come from `eval/style/chat.md`.

## tools

TemuBot tools: status, threads, presence, conversation, needs, lanes, goals,
advice, log, outbound list, send DM, set/complete goal, chat AI/pause, hyper,
advice, handle needs, clear pauses. `dispatch_presence` reads Discord online,
idle, dnd, and offline status plus activities; pass an optional `recipient` to
filter by friend name, username, lane, or thread. Presence is read-only and
never changes Discord state. Web: `web_search` searches the live web (Bing RSS
by default; `DISPATCH_WEB_SEARCH_URL` overrides the template) and `web_fetch`
reads a public http/https page as text (private/local hosts blocked unless
`DISPATCH_WEB_ALLOW_PRIVATE=1`). Images: the agent sees attached images from
WebChat (`images` data URLs on `POST /api/agent/message` or the composer attach
button/paste) and Telegram photos/image documents from allowlisted senders.
`dispatch_conversation` includes attachment metadata and attaches recent
cached Discord images directly to the model turn; `dispatch_media` reads any
other cached attachment URL on demand. `chat_send_image` posts a stored image
inline into the owner's WebChat chat with an optional caption; it runs directly
and defaults to the current WebChat conversation. `take_screenshot` opens a
public URL in headless Chrome and stores a PNG (JPEG fallback if too large) in
the same media store. `telegram_send_photo` sends a stored PNG or JPEG image by
media_id with an optional caption to a known owner Telegram chat (defaults to
the current Telegram chat, or the owner's Telegram chat from WebChat); it
requires exact approval and delivers through the outbox. Memory:
remember, search, forget.
Reminders: add, list, cancel. Coding: list projects, start/status/diff/cancel/
merge/merge+push/push. `coding_start` accepts an existing `repo_path` or a
GitHub `repo_url` to clone into the allowed root first, and continues the repo's
active OpenCode session/worktree by default (`fresh_session=true` starts new).
Coding starts, screenshots, and reversible TemuBot chat controls skip approval
cards; sends, memory/reminder mutations after untrusted output, and
merge/push still need exact approval. MCP: every enabled tool from configured
servers. `tool_search` searches the catalog.

Approval cards show the exact action, for example:

```
send Friend5: "yo can u call me?" (thread is paused; this overrides the pause for one message)
```

`dispatch_threads`, `dispatch_conversation`, and `dispatch_needs` call
`POST /api/poll` with `wait: true` before reading, so message checks always ask
the DM harness for a fresh poll and wait for it to finish instead of relying on
the normal background cadence.

Approvals are batched into one owner message. On Telegram the message carries
inline Approve/Deny buttons for every pending approval, and the same message is
edited as approvals are added or resolved. The dashboard shows the same pending
payloads inline. WebChat still accepts `yes CODE` or `no CODE`, and multiple
pending approvals require the 4-character code there. `stop` cancels active runs
and coding jobs. The pause switch stops new runs, tools, reminders, and outbox
sends.

## screenshots and Telegram photos

`take_screenshot` opens a public `http`/`https` URL in headless Chrome (the
installed Google Chrome, or `DISPATCH_CHROME_BIN`, with Playwright's Chromium
as fallback) at a 1440x900 viewport and stores a PNG under
`$DISPATCH_HOME/agent/uploads/` (JPEG fallback if the PNG exceeds 10 MB).
Pass `full_page=true` for the whole page. Private/local URLs are blocked by the
same rule as `web_fetch` unless `DISPATCH_WEB_ALLOW_PRIVATE=1`. It is an R1
safe local action and runs directly, including after untrusted tool output. The
returned attachment is injected into the next model turn so TemuBot can
inspect it. No macOS Screen Recording permission is required because capture
happens inside Chrome.

`telegram_send_photo` takes `media_id` (from `take_screenshot`, `dispatch_media`,
or `dispatch_conversation`), an optional `caption` (1024 chars max), and an
optional `chat_id` for a known owner Telegram chat. It only accepts PNG/JPEG
images and known owner chats; it defaults to the current Telegram chat, or the
owner's Telegram chat when the run came from WebChat. It is an R2 approval tool:
the approval card shows the exact chat, media id, and caption. On approval it
queues an outbox row with attachment metadata and the outbox worker uploads the
image with Telegram `sendPhoto`; delivery failures follow the normal outbox
retry/uncertain handling. Secretary mode never exposes these tools.

`chat_send_image` takes the same `media_id` plus an optional `caption` (1024
chars max) and writes an agent message with attachment metadata into the current
WebChat conversation, or the saved owner WebChat conversation / `webchat:main`
when the run came from another channel. It accepts stored PNG/JPEG/GIF/WebP
images and is an R1 safe local action with no approval card. Both the primary
dashboard chat (`/`) and the legacy harness Agent view render the attachment
inline, fetching the image from the authenticated
`/api/agent/media/<media_id>` endpoint. The tool returns `ok`, `sent`,
`message_id`, `media_id`, `url`, and `conversation_id`.

## approved outbound messages

`dispatch_send_dm` resolves the recipient to a TemuBot thread, creates an
approval, and on approval posts to the dashboard's `POST /api/outbound`.
Any contact can be messaged when Ahsan asks and approves the exact recipient
and text, including friend2 and Friend4. The endpoint resolves `thread_name`
from the store and ignores caller-supplied names. The endpoint and the harness
both verify `approval_id` against the agent DB (`DISPATCH_AGENT_DB`, default
`~/.dispatch/agent/agent.db`; the deployed plists set it) as an approved
`dispatch_send_dm` approval whose exact thread and message match the request.
The harness consumes the queue when `HARNESS_OUTBOUND_QUEUE=1`. It leaves rows
queued while global pause is on, refuses unknown threads and group threads,
refuses paused threads unless the approval is verified and force is set, sends
through the normal Discord source once per row, and records the reply and
event. Rows interrupted while `sending` become `error` (`uncertain`) on restart
instead of being resent.

## Telegram setup

1. Create a bot with `@BotFather` and copy the token.
2. Put `TELEGRAM_BOT_TOKEN=...` in `.env`, plus either
   `TELEGRAM_ALLOWED_USER_IDS=<your numeric id>` or
   `TELEGRAM_ALLOWED_USERNAMES=joemamanonymous`. Usernames are compared
   case-insensitively and the leading `@` is optional.
3. Rerun `./deploy/install.sh` or restart `python -m agent`.
4. Text the bot from an allowed account. Replies go back to the same chat
   through the agent outbox. Owner commands `/clear` (reset the conversation
   context buffer), `/context` (show estimated context tokens vs the 100k
   limit, message count, and percent), and `/yolo` (toggle YOLO mode; also
   `/yolo on`, `/yolo off`, `/yolo status`), and `/model` (show, switch, or
   reset the main model; `deepseek` selects `deepseek-v4.1-flash`) reply
   without calling the model.

## YOLO mode

`/yolo` toggles auto-approval for the owner. It is off by default and persists
in `state["yolo"]` until toggled off with `/yolo` or `/yolo off` (or the
dashboard banner's Turn off button / `POST /api/agent/yolo`). While on, every
approval-gated tool still gets its exact approval row with payload hash, but
the row is resolved immediately and the tool runs; the audit log records
`decision="yolo"` and the timeline shows an `approval_auto_approved` event.
External sends still pass the approved `approval_id` to the harness outbox. Turning
YOLO on also resolves pending approvals so their runs resume. The pause kill
switch still stops all runs, tools, jobs, and outbox sends while on.

No token means WebChat only. Allowlisted owner senders get the full owner agent,
which keeps up to 500 recent non-command messages after the last `/clear` and
trims oldest context to the `DISPATCH_CONTEXT_LIMIT_TOKENS` cap (default
100000, including system prompt and tool schemas). Other people who DM the bot
privately get restricted secretary mode (`DISPATCH_SECRETARY_ENABLED=1` by
default): separate history and prompt, no owner memory/files/conversation
context, rate limits (5/min, 30/day, 1000 chars by default), at most 5 new
guest peers per local day (`DISPATCH_SECRETARY_NEW_PEERS_PER_DAY`), no
attachment downloads, a 100k-token context cap, and the free `muse-ember-1.1` model
(`DISPATCH_SECRETARY_MODEL`). Only one code-enforced tool is exposed,
`leave_message_for_ahsan`. New messages from that tool go to Ahsan's Telegram
as clearly labeled untrusted notes without entering the owner conversation.
Non-private chats, bots, and blocked paths are logged as `channel_blocked`;
approval buttons remain owner-only.

## MCP setup

Add a server from the Tools & MCP view or:

```
curl -X POST http://127.0.0.1:8792/api/agent/mcp \
  -H "Authorization: Bearer $(cat ~/.dispatch/agent/agent.token)" \
  -H 'Content-Type: application/json' \
  -d '{"name":"fetch","transport":"stdio","command":"uvx","args":["mcp-server-fetch"]}'
```

HTTP transport: `{"name":"remote","transport":"http","url":"https://...","headers":{"x-api-key":"..."}}`.
The Add MCP server form takes `KEY=value` headers one per line for HTTP
servers. Header values are stored in `agent.db` and never returned by
`GET /api/agent/mcp`. Schema changes disable that tool until refreshed and
reviewed; expand the server in the Agent tab or call
`POST /api/agent/mcp/<server>/tools/<tool>` with `{"enabled": true}` to re-enable
it (and to disable a tool manually). MCP server processes get a scrubbed env
plus the server's configured `env`.

For Composio, create a tool-router session MCP endpoint for the owner's
Composio user and pass its URL plus the session's auth headers (with a user API
key: `x-user-api-key`, `x-org-id`, `x-project-id`) as an HTTP MCP server.
`COMPOSIO_SEARCH_TOOLS` and `COMPOSIO_GET_TOOL_SCHEMAS` are read-only and run
directly; connection management and execution meta-tools stay approval-gated.

## coding engine

Coding jobs are OpenCode CLI runs. `agent/coding.py` keeps one active OpenCode
session and worktree per repo (stored in the agent `state` table under
`coding:session:<hash>`) so follow-up jobs continue the same conversation: the
first job runs `opencode-cli run --format json --auto --archived <instruction>`
in a worktree and captures its `sessionID`, and later jobs pass
`--session <sessionID>` in that same worktree directory after resetting it to a
fresh branch from the repo's current HEAD. This is required because OpenCode
pins a session to its creation directory; reusing the worktree directory keeps
the session valid while each job still gets its own isolated branch. A repo
with no saved state tries to inherit the session from its latest finished job's
worktree. `fresh_session=true` clears the saved session and starts a new
session/worktree. It validates the branch diff against `allowed_paths` (omitted
or normalized to whole repo when `.`/repo root; relative paths only), commits
the branch, and leaves the main checkout untouched until an owner merge. While
the OpenCode worker runs, the job row gets a heartbeat (`updated_at` every
`DISPATCH_JOB_HEARTBEAT_SECONDS`, default 5); daemon shutdown requeues and
terminates active workers instead of orphaning them.
Job results expose `engine: "opencode-cli"`, `session_id`, and
`session_reused`. The wrapper is not a second coding engine; it is the safe
harness around the CLI.

Allowed roots come from `DISPATCH_ALLOWED_ROOTS` (default
`~/.dispatch/projects`; the deployed plist sets
`~/.dispatch/projects,~/repos`). The deploy script clones this repo into
`~/.dispatch/projects` once on first install because macOS launchd jobs cannot
read `~/Documents` without Full Disk Access. Point `DISPATCH_ALLOWED_ROOTS` at
other directories outside protected folders for more projects. A job runs an
instruction in a worktree and returns branch, base commit, changed files, diff,
and a commit; `coding_start` can also clone a GitHub `repo_url` into the first
allowed root when the repo is missing. The repo's main checkout changes only
through a `coding_merge` approval or the authenticated owner Merge branch
button in Coding jobs. `coding_merge` with `push: true` or the separate
`coding_push` tool pushes a clean branch to `origin` after approval; both
re-validate the full diff and branch tip first. The project marked `self: true`
by `list_projects` is `DISPATCH_SELF_REPO` (default
`~/.dispatch/projects/ahsan-clone`); merging its jobs with `deploy: true`, or
calling `deploy_self` after merging, schedules the clone's `deploy/install.sh`
to sync the live app and restart the services, so Ayanokoji can update itself
when prompted from Telegram. `deploy_self` and `coding_merge(deploy=true)` still
use one R2 approval card. The worker still runs as your
user with a scrubbed environment, so `allowed_paths` is a guardrail, not an OS
sandbox; only point it at trusted repos and instructions.

## discord presence

The harness collects read-only friend presence from the logged-in Discord page
using a Gateway v10 WebSocket, refreshes it during polls and sleeps every
`HARNESS_PRESENCE_INTERVAL` seconds (default 20), and stores it in
`presence:snapshot` plus channel recipient mappings in `presence:channels`.
The dashboard exposes `GET /api/presence`, adds presence to `/api/status` and
`/api/threads`, and the agent calls the read-only `dispatch_presence` tool.
The fake DM service exposes `/control/presence` for tests. Presence never sends
Discord messages or changes read state.

## tests

```
harness/.venv/bin/python tests/agent/test_unit.py
harness/.venv/bin/python tests/agent/test_agent.py
harness/.venv/bin/python tests/ui/smoke.py --grep "agent harness"
```

The end-to-end suite starts the real daemon as a subprocess against fake model,
TemuBot, Telegram, MCP, and coding-worker services using temp homes and ports.
The UI smoke suite mocks every API call and covers the agent harness at `/` plus
the DM console at `/harness.html`. It never touches the live database, profiles,
processes, or Discord.
