# TemuBot agent contracts

This file freezes the interfaces between the agent runtime (`agent/`), the
dashboard proxy/agent harness (`/` and `/harness.html`), and the DM harness
outbound queue. It is for the
expansion work in progress. Do not rename these endpoints or tables without
updating every consumer and test.

## Runtime locations

- Runtime home: `DISPATCH_HOME` (default `~/.dispatch`), runtime state under
  `$DISPATCH_HOME/agent/agent.db`, token at `$DISPATCH_HOME/agent/agent.token`
  (mode 600), workspaces under `$DISPATCH_HOME/workspaces`.
- Agent daemon binds `127.0.0.1:8792` (`AGENT_PORT` overrides).
- Every `/api/*` request to the daemon needs
  `Authorization: Bearer <token>`. `GET /health` is unauthenticated.
- Model endpoint: `DISPATCH_MODEL_URL` / `HARNESS_MODEL_URL` else the existing
  OpenCode Go URL from `harness/triage.py`; key
  `DISPATCH_MODEL_KEY` / `HARNESS_MODEL_KEY` else `triage.api_key()`; model
  `DISPATCH_MODEL` default `muse-ember-1.1`; an owner override (`state["model:override"]`, set by `/model <name>` or the `set_model` tool, cleared by `/model reset`) takes precedence for main-turn calls. The pre-turn progress draft
  uses `DISPATCH_PROGRESS_MODEL` (default `muse-ember-1.1`, single
  attempt, `max_tokens=512` so its reasoning tokens do not starve the visible
  line, timeout `DISPATCH_PROGRESS_TIMEOUT_SECONDS` default 6.0, clamped
  0.2-15). Main model calls use `DISPATCH_MODEL_ATTEMPTS` (default 4) and
  `DISPATCH_MODEL_RETRY_BASE_SECONDS` / `DISPATCH_MODEL_RETRY_MAX_SECONDS`
  (defaults 1 and 30) for HTTP 429/5xx and transient transport errors including
  `ConnectionResetError`, `RemoteDisconnected`, TLS/SSL and timeout errors
  (default timeout 60s per attempt). HTTP 429 honors a `Retry-After` header or
  body `retry_after` and otherwise backs off exponentially with jitter;
  free-usage/quota 429 bodies fail immediately with `LLMError.quota=true` and
  a clean `user_message()`. If a main turn is still transiently rate limited
  after HTTP retries, the orchestrator requeues it with `lease_until` up to
  `DISPATCH_MODEL_RUN_RETRIES` (default 2) times using
  `DISPATCH_MODEL_RUN_RETRY_SECONDS` (default 15, or server retry-after),
  emits `rate limited, trying again in Ns`, and logs `run_rate_limited`.
  `claim_run` skips queued runs until `lease_until` is due. Quota errors and
  exhausted retries fail the run with a short clean owner message instead of
  raw provider JSON.
- TemuBot dashboard API base: `DISPATCH_URL` default `http://127.0.0.1:8789`.

## Agent daemon HTTP API

All JSON. Errors are `{"error": "..."}` with 400/401/404/405/409/502.
Unsupported methods return JSON 405 instead of the stdlib HTML 501.

- `GET /health` -> `{"ok": true, "name": "TemuBot"}`
- `GET /api/agent/status` ->
  `{"ok": true, "name": "TemuBot", "version": "1", "paused": bool,
    "yolo": bool, "pid": int, "started_at": iso, "model": str, "session": "main",
    "channels": {"webchat": {"enabled": true},
                 "telegram": {"enabled": bool}},
    "secretary": {"enabled": bool, "model": str,
                  "new_peers_per_day": int, "context_limit": int},
    "proactive": {"enabled": bool, "last_sent_at": str,
                  "max_per_day": int, "hours": [int, int]},
    "watches": {"email": {"enabled": bool, "last_poll_at": str,
                          "last_alert_at": str, "last_error": str},
                "needs": {"enabled": bool, "last_poll_at": str,
                          "last_alert_at": str, "last_error": str},
                "news": {"enabled": bool, "last_poll_at": str,
                         "last_alert_at": str, "last_error": str}},
    "counts": {"runs_active": int, "runs_waiting_approval": int,
               "approvals_pending": int, "jobs_active": int,
               "memories": int, "reminders": int, "routines": int,
               "mcp_servers": int},
    "identity": {"name": "TemuBot"}, "last_message_at": iso|null}`
- `POST /api/agent/message` body `{"text": str, "channel": "webchat"|"telegram" optional,
  "conversation_id": str optional, "images": [{"name": str optional,
  "data_url": "data:image/...;base64,..."} or "data:image/...;base64,..."] optional}` ->
  `{"ok": true, "message_id": int, "run_id": int|null,
  "approval_resolved": bool, "ignored": bool, "attachments": [image metadata]}`.
  WebChat defaults to channel `webchat`, conversation `webchat:main`.
  `images` also accepts `{"data": base64, "mime": str}` objects and max 4
  raster images (PNG, JPEG, GIF, WebP; max 10 MB each). SVG and other types are
  rejected with 400. A message with images and empty text stores
  `[image attached]`. Owner messages starting with `/clear`, `/context`,
  `/yolo`, or `/model` are handled synchronously as commands and do not create runs:
  `/clear` cancels queued/running/waiting runs for that conversation, denies
  their pending approvals, replies `context cleared.`, stores
  `state["context:clear:<conv>"]` as the latest message id, and stores the
  conversation's latest run id in `state["context:clear_runs:<conv>"]` so
  late messages from runs created before the clear cannot leak into the next
  context; `/context` replies with
  `context: N msgs, ~T / 100k tokens (P%)`; `/yolo` toggles YOLO mode
  (`state["yolo"]`), `/yolo on` / `/yolo off` set it, and `/yolo status`
  reports it. `/model` reports the effective main model;
  `/model <name>` (alias `deepseek` for `deepseek-v4.1-flash`, `muse` for
  `muse-ember-1.1`, or a bare slug) sets `state["model:override"]` for
  main-turn calls until `/model reset` clears it; the `set_model` tool does
  the same from plain-language requests. Command responses include
  `"command": "clear"|"context"|"yolo"|"model"` (and `yolo`, `changed`,
  `auto_approved` for `/yolo`; `model` and `changed` for `/model`).
  Commands and replies
  carry `meta.command` / `meta.kind="command_reply"` and are excluded from
  model context. Other owner messages enqueue a run asynchronously; the call
  returns immediately. Message `meta.attachments` stores safe metadata:
  `{"id": 24-hex, "kind": "image", "mime": str, "ext": str, "size": int,
  "name": str, "file": "<id>.<ext>"}`.
- `GET /api/agent/media/{id}` requires the bearer token and streams the stored
  image with its sniffed `image/*` content type and `nosniff`. Unknown ids 404.
- `GET /api/agent/messages?conversation_id=webchat:main&after=0&limit=100` ->
  `{"items": [{"id": int, "conversation_id": str, "role": "owner"|"agent",
    "text": str, "created_at": iso, "channel": str, "run_id": int|null,
    "meta": object}]}` ascending ids after `after`.
- `GET /api/agent/conversations?limit=100&include_archived=0` -> `{"items":
  [{"id": str, "title": str, "channel": str, "pinned": bool,
    "archived": bool, "created_at": iso, "updated_at": iso,
    "last_message": str, "last_message_at": iso|null, "last_role": str,
    "message_count": int, "pending_approvals": int,
    "active_run": {"id": int, "status": str, "prompt": str,
                   "created_at": iso}|null}]}` pinned first, then most
  recent activity. `webchat:main` always exists as `Main thread`.
- `POST /api/agent/conversations` body `{"title": str optional,
  "channel": str optional}` creates a conversation
  (`id` starts `webchat:`) and returns `{"item": object}`. With `{"id": str,
  "title": str optional, "pinned": bool optional, "archived": bool optional}`
  it updates that conversation and returns `{"item": object}`.
- `GET /api/agent/messages?conversation_id=...` works for any conversation id.
- `GET /api/agent/runs?limit=20` -> `{"items": [{"id": int, "status": str,
  "prompt": str, "created_at": iso, "started_at": iso|null,
  "finished_at": iso|null, "error": str, "source_channel": str,
  "source_conversation_id": str}]}`
- `GET /api/agent/runs/{id}` -> `{"item": {...run fields..., "transcript":
  [object], "pending": object, "attempts": int}}`.
- `GET /api/agent/audit?run_id=&limit=100` -> `{"items": [{"id": int,
  "run_id": int|null, "job_id": int|null, "tool": str, "args": object,
  "risk": str, "decision": str, "approval_id": str, "result": str,
  "error": str, "duration_ms": int, "created_at": iso}]}` newest first.
- `GET /api/agent/tools` -> `{"items": [{"name": str, "description": str,
  "parameters": object, "source": "builtin"|"mcp:<server>", "risk": str,
  "enabled": bool}]}` including built-ins and discovered MCP tools. Built-in
  read tools include `web_search` (`{"query": str, "limit": int optional}` ->
  titles, URLs, snippets; default Bing RSS via
  `DISPATCH_WEB_SEARCH_URL`, `{query}` substituted, overridable for tests) and
  `web_fetch` (`{"url": str}` -> title and readable text; only public
  http/https URLs, private/loopback/link-local hosts blocked unless
  `DISPATCH_WEB_ALLOW_PRIVATE=1`, max 600 KB read).
- `dispatch_conversation` returns message `media` metadata and automatically
  downloads up to the latest four cached image attachments into agent media;
  the orchestrator injects them as image content in the next model turn.
  `dispatch_media` (`{"url": "/media/..."}`) reads one cached dashboard
  attachment on demand and returns `{"attachments": [image metadata]}` (R0).
- `take_screenshot` (`{"url": str, "full_page": bool optional}`) opens a public
  `http`/`https` URL in headless Chrome (`DISPATCH_CHROME_BIN` or installed
  Google Chrome, Playwright Chromium fallback) at a 1440x900 viewport, captures
  a PNG (JPEG fallback if over 10 MB), stores it in agent media, and returns
  `{"ok": true, "media_id": "<24-hex>", "url": str, "title": str,
  "full_page": bool, "attachments": [image metadata]}`. `full_page=true` captures
  the whole page. The URL is checked with the same public-URL rule as
  `web_fetch` (private/local blocked unless `DISPATCH_WEB_ALLOW_PRIVATE=1`). It
  is an R1 safe local tool and always runs directly, including after untrusted
  tool output. No macOS Screen Recording permission is used.
- `telegram_send_photo` (`{"media_id": "<24-hex>", "caption": str optional,
  "chat_id": str optional}`) is R2 and requires exact owner approval. It accepts
  only stored PNG/JPEG images and known owner Telegram chats (configured allowed
  user IDs, saved owner Telegram chat, or an existing Telegram conversation).
  It normalizes to `{"media_id": str, "caption": str, "chat_id": "<digits>",
  "conversation_id": "telegram:<digits>"}` before approval; defaults to the
  current Telegram chat or the owner's Telegram chat from WebChat. On approval it
  queues a Telegram outbox row with `media` metadata and the outbox worker sends
  Telegram `sendPhoto` multipart (`chat_id`, optional `caption` max 1024, file
  field `photo`). The tool result is `{"ok": true, "queued": outbox item,
  "chat_id": str, "media_id": str}`.
- `chat_send_image` (`{"media_id": "<24-hex>", "caption": str optional}`) sends
  a stored PNG/JPEG/GIF/WebP image inline into the owner's WebChat chat. It
  normalizes to `{"media_id": str, "caption": str, "conversation_id": str}`,
  defaulting to the current WebChat conversation when the run came from
  WebChat, or the saved owner WebChat conversation / `webchat:main` otherwise.
  It is an R1 safe local tool and runs directly. It writes an agent message with
  `meta={"kind": "chat_image", "attachments": [image metadata plus
  "url": "/api/agent/media/<media_id>"]}` and text set to the caption or
  `[image attached]`; the dashboard chat renders the attachment inline from the
  authenticated media endpoint. The tool result is `{"ok": true, "sent": bool,
  "message_id": int|null, "media_id": str, "url": "/api/agent/media/<id>",
  "conversation_id": str}`.
- `coding_start` accepts `repo_path` for an existing repo under
  `DISPATCH_ALLOWED_ROOTS` or `repo_url` for a GitHub URL (https or SSH); a
  missing destination is cloned under the first allowed root before the job is
  queued. Optional `fresh_session: true` starts a new OpenCode session instead
  of continuing the repo's active one. `coding_start` and `coding_cancel` are
  R1 safe local tools and do not create approval cards. `list_projects` includes
  each repo's `remote` URL and `self: true` for `DISPATCH_SELF_REPO` (default
  `~/.dispatch/projects/ahsan-clone`). `coding_merge` accepts optional
  `push: true` to merge and push the repo's current branch to `origin`, and
  optional `deploy: true` (self repo only) to schedule `deploy/install.sh`
  after merge. `coding_push` (`repo_path`, optional `branch`) pushes a clean
  branch directly. `deploy_self` (`repo_path` optional, defaults to the self
  repo) validates a clean self repo and starts the clone's `deploy/install.sh`
  in a detached session with a 2 second delay (`DISPATCH_DEPLOY_DELAY`),
  logging to `$DISPATCH_HOME/agent/deploy.log`. `coding_merge` with `deploy`
  and `deploy_self` are R2 approval tools.
- Context management: `DISPATCH_CONTEXT_LIMIT_TOKENS` defaults to `100000`;
  the owner transcript includes up to 500 messages after
  `state["context:clear:<conversation>"]`, and messages/system prompt/tool
  schemas are trimmed from the oldest side to stay within the budget.
  `orchestrator.context_report()` returns `{"messages", "chars", "tokens",
  "limit", "percent", "trimmed_messages", "cleared_after_id"}`.
- `run_shell` (`command`, optional `cwd`, `timeout_seconds`, `background`) is
  R2 and requires exact owner approval. Foreground commands return
  `{"ok", "command", "cwd", "exit_code", "timed_out", "stdout", "stderr",
  "truncated", "duration_ms"}` and kill their process group on timeout.
  Background commands return `{"ok": true, "id", "pid", "status", "command",
  "cwd", "log_path", "created_at", ...}` from the `processes` table.
  `list_processes` and `process_output` (`process_id`, optional `wait_seconds`,
  `lines`) are R0 read-only; `stop_process` (`process_id`) is an R1 safe local
  control that kills the process group. Logs are capped tails.
- R1 safe local controls that always run directly (even after untrusted output):
  `coding_start`, `coding_cancel`, `stop_process`, `take_screenshot`, `chat_send_image`,
  `dispatch_set_chat_paused`, `dispatch_set_chat_ai`, `dispatch_set_hyper`,
  `dispatch_clear_pauses`, `dispatch_mark_handled`. R1 contextual local tools
  that require approval after untrusted output: `remember`, `forget_memory`,
  `add_reminder`, `cancel_reminder`. External sends (`dispatch_send_dm`,
  `telegram_send_photo`),
  goal/queue/advice/lane changes, `coding_merge`, `coding_push`, `deploy_self`,
  `run_shell`, and non-read MCP tools still require exact-payload approval. In YOLO mode,
  local approval-gated actions instead create the exact approval row,
  auto-approve it, execute immediately, log an `approval_auto_approved` event,
  and record `decision="yolo"` in the audit log. External sends
  (`dispatch_send_dm`, `telegram_send_photo`) stay gated under YOLO: they keep
  the pending approval row and wait for explicit `yea`/`nay`, and turning YOLO
  on skips pending external sends. `/yolo off` restores gating for everything.
- `GET /api/agent/projects` -> `{"allowed_roots": [str], "projects":
  [{"name": str, "path": str}]}` from the coding workspace scanner.
- Message-read tools `dispatch_threads`, `dispatch_conversation`, and
  `dispatch_needs` first call the dashboard `POST /api/poll` with
  `{"wait": true, "timeout": 20}` and read after that poll completes (the
  conversation GET uses `?touch=0` so it does not queue a second poll). The
  dashboard endpoint sets `state["dashboard:poll"]`, returns quickly when the
  harness is stopped or paused, and otherwise waits until
  `harness:heartbeat.last_poll_ok_at` is newer than the request. The harness
  treats `dashboard:poll` as an immediate poll request: sleeps wake, and one
  poll bypasses quiet hours/backoff before the state is cleared.
- `GET /api/agent/events?after=0&limit=100&tail=0` -> `{"items": [{"id": int,
  "run_id": int|null, "job_id": int|null, "kind": str, "text": str,
  "data": object, "created_at": iso}]}` ascending ids after `after`. With
  `tail=1` and `after=0`, returns the newest `limit` events in ascending order.
- Run progress: for a fresh owner-message run (`trigger_message_id` set and no
  earlier agent message), the orchestrator first makes one cheap draft call to
  `DISPATCH_PROGRESS_MODEL` (default `muse-ember-1.1`) with no tools,
  one attempt, `max_tokens=512`, and the short
  `DISPATCH_PROGRESS_TIMEOUT_SECONDS` timeout. Any exception, rejected model,
  malformed response, empty/`none` content, or timeout is caught by the draft
  step and main run; the turn continues with no progress line.
  The draft model returns
  either one natural working-on-it line when tool work or checking is needed
  (lowercase, max 8 words, no punctuation, e.g. `on it`, `looking at that now`)
  or `none` for direct answers. Invalid, empty, `none`, failed, or timed-out
  drafts send no line and never block the main turn beyond the draft timeout.
  Valid lines are emitted immediately through `channels.send_to_owner` (WebChat
  and Telegram alike) before the tool-capable turn starts, stored as an agent
  message, logged as an `agent_message` event, and tagged
  `meta.kind="progress"`. There is no hardcoded fallback progress message and no
  timer fallback. Resumed runs, approval continuations, routines, and background
  job wake-up runs do not draft progress. Assistant `content` that accompanies
  tool calls stays in the transcript only and is not sent to the owner; owners
  see the draft line (when valid) and the final answer. Main-turn model calls
  use `max_tokens=4096`. An empty model reply, a filler-only reply after
  tools already ran, or raw tool-call markup is retried with a continuation
  nudge (max 2) after large tool results are compacted; after that the run
  fails visibly instead of completing silently. At most 20 tool calls run in
  one turn segment; once the budget is reached, the transcript gets a budget
  notice, tools are disabled, content-level tool-call fallback parsing is off,
  and the model must produce a plain-text final answer. Long runs with no
  owner-visible message emit a `still working on that` heartbeat every
  `DISPATCH_HEARTBEAT_SECONDS` (default 75). Em dashes are stripped from model
  text before it is stored or sent.
- `GET /api/agent/approvals?status=pending` -> `{"items": [{"id": str,
  "code": str, "status": "pending"|"approved"|"denied"|"expired",
  "tool": str, "summary": str, "args": object, "risk": str,
  "run_id": int|null, "job_id": int|null, "created_at": iso,
  "expires_at": iso, "resolved_at": iso|null}]}`
- `POST /api/agent/approvals/resolve` body `{"id": str optional, "code": str optional,
  "decision": "approve"|"deny"}`. `decision` is required (missing -> 400).
  Approving a pending approval that is already approved, denied, or expired
  returns 409 with `{"error": ..., "approval": object}`; tampering with stored
  args marks the approval denied (`decision="payload changed"`) and returns 409.
  Success returns `{"ok": true, "approval": object, "run_id": int|null}`.
- `POST /api/agent/stop` -> `{"ok": true, "cancelled_runs": int,
  "cancelled_jobs": int}`. Cancels all queued/running runs and jobs.
- `POST /api/agent/pause` body `{"paused": bool}` -> `{"ok": true, "paused": bool}`.
  Kill switch: when paused, no new runs start, no tools execute, no outbox sends
  and no reminders fire. Running coding jobs are requeued and their workers are
  terminated.
- `POST /api/agent/yolo` body `{"yolo": bool}` ->
  `{"ok": true, "yolo": bool, "changed": bool, "auto_approved": int}`. Sets
  `state["yolo"]` and logs `yolo_toggled`. Turning YOLO on resolves pending
  local approvals as approved so their runs resume; pending external sends
  stay pending.
- `GET /api/agent/memory?q=&limit=50` -> `{"items": [{"id": int, "content": str,
  "scope": str, "source": str, "created_at": iso, "updated_at": iso}]}`
- `POST /api/agent/memory` body `{"content": str, "scope": str optional,
  "source": str optional}` -> `{"item": object}`
- `DELETE /api/agent/memory/{id}` -> `{"ok": true}`
- `GET /api/agent/reminders` -> `{"items": [{"id": int, "text": str,
  "due_at": iso, "status": "pending"|"done"|"cancelled", "created_at": iso,
  "fired_at": iso|null}]}`
- `POST /api/agent/reminders` body `{"text": str, "due_at": iso optional,
  "delay_seconds": number optional}` -> `{"item": object}` (one of due_at or
  delay_seconds required)
- `DELETE /api/agent/reminders/{id}` -> `{"ok": true}` (cancels pending)
- `GET /api/agent/jobs?limit=30` -> `{"items": [{"id": int, "kind": str,
  "status": "queued"|"running"|"done"|"failed"|"cancelled",
  "input": object, "result": object|null, "error": str, "run_id": int|null,
  "created_at": iso, "updated_at": iso}]}`
- `POST /api/agent/jobs/{id}/cancel` -> `{"ok": true, "job": object}`
- `POST /api/agent/jobs/{id}/merge` -> direct owner action for the Coding jobs
  Merge branch button. Re-validates the allowed-path diff and branch tip, then
  merges; returns `{"ok": true, "merged": bool, "already_merged": bool
  optional, "repo": str, "branch": str, "job": object}` or 400 on validation
  failure. Model-initiated merges still use the approval-gated `coding_merge`
  tool.
- `GET /api/agent/routines` -> `{"items": [{"id": int, "name": str,
  "prompt": str, "schedule": str, "enabled": bool, "last_run_at": iso|null,
  "next_run_at": iso|null, "created_at": iso}]}`
- `POST /api/agent/routines` body `{"name": str, "prompt": str, "schedule": str,
  "enabled": bool optional}` -> `{"item": object}`. A matching name updates the
  existing routine (prompt, schedule, enabled, next run) so the toggle path uses
  the same endpoint. Five-field cron and interval/daily/weekday schedules are
  accepted.
- `DELETE /api/agent/routines/{id}` -> `{"ok": true}`
- `POST /api/agent/routines/{id}/run` -> `{"ok": true, "run_id": int}`
- `GET /api/agent/mcp` -> `{"items": [{"name": str,
  "transport": "stdio"|"http", "enabled": bool, "status": str, "error": str,
  "tools": [{"name": str, "description": str, "risk": str,
  "enabled": bool}]}]}`
- `POST /api/agent/mcp` body `{"name": str, "transport": "stdio"|"http",
  "command": str optional, "args": [str] optional, "env": {str:str} optional,
  "url": str optional, "headers": {str:str} optional, "enabled": bool optional}`
  -> `{"item": object}`. Saves and refreshes the server. HTTP headers are sent
  on MCP requests and stored in `mcp_servers.headers`; they are omitted from
  `GET /api/agent/mcp` and other public server payloads.
- `DELETE /api/agent/mcp/{name}` -> `{"ok": true}`
- `POST /api/agent/mcp/{name}/refresh` -> `{"item": object}`
- `POST /api/agent/mcp/{name}/tools/{tool}` body `{"enabled": bool}` ->
  `{"item": object}`. Enables or disables one discovered tool; schema changes
  still disable the tool until an owner re-enables it.
- `GET /api/agent/skills` -> `{"items": [{"name": str, "description": str,
  "path": str}]}`

## Image prompts

Images are stored under `$DISPATCH_HOME/agent/uploads/` and validated by magic
bytes (PNG/JPEG/GIF/WebP only; max 4 per message; max 10 MB each). WebChat
uploads use `images` on `POST /api/agent/message`; the composer attach button,
file picker, and clipboard paste accept raster images and render previews.

Telegram polling accepts `photo` (largest size) and image `document`
attachments from allowlisted senders, downloads them with `getFile` plus
`/file/bot<token>/<file_path>`, validates them, and stores metadata on the
owner message. Captions become the message text; an image with no caption uses
`[image attached]`. Failed or rejected downloads log a `media_rejected` event
and append an `[image could not be read: ...]` note. Unknown senders are still
blocked before any download.

The orchestrator sends the trigger message's images to the vision-capable
model as `image_url` content parts with data URLs. Persisted run transcripts
store compact `dispatch-media:<id>` references instead of base64 bytes; they
are hydrated to data URLs only for the model request. Older messages with
images carry an `[image attached]` text note without resending the bytes.

## Telegram outbox media

`outbox` has a `media` text column (JSON object, default `{}`; `db.init()`
adds it to older databases). Non-empty metadata is `{"id": 24-hex,
"kind": "image", "mime": "image/png"|"image/jpeg", "ext": str, "size": int,
"name": str, "file": str}`. Rows with media are delivered with Telegram
`sendPhoto` multipart (fields `chat_id` and optional `caption` <= 1024 chars,
file field `photo`), while text-only rows keep using `sendMessage`. Success
marks the row `sent` and logs `outbox_sent` with `media_id`; failures use the
same retry/error and `DeliveryUncertain` rules as text sends. The global pause
switch stops photo sends too. `enqueue_outbox(channel, conversation_id, text,
idempotency_key, media_meta=None)` and `outbox_public()` include the media
object.

## Secretary mode

`DISPATCH_SECRETARY_ENABLED` defaults to `1`; set it to `0/false/no/off` to
disable. Non-owner private Telegram messages (private chat only, `chat_id ==
user_id`, sender not a bot) are routed to a separate restricted secretary
pipeline instead of the owner coordinator. Group chats, channels, and
allowlisted owner messages keep the existing paths; approval callbacks remain
owner-only.

- Tables: `secretary_inbox` (deduped by `telegram:<update_id>`, status
  `queued`/`running`/`done`/`error`), `secretary_messages` (per-chat history),
  `secretary_peers` (`user_id` primary key, `first_seen`, `last_seen`), and
  `secretary_notes` (guest messages left for the owner).
- Limits: `DISPATCH_SECRETARY_RATE_PER_MINUTE` (default 5),
  `DISPATCH_SECRETARY_RATE_PER_DAY` (default 30),
  `DISPATCH_SECRETARY_MAX_CHARS` (default 1000), and
  `DISPATCH_SECRETARY_NEW_PEERS_PER_DAY` (default 5; unique guest `user_id`s
  whose first message falls in the current local day; blocked new peers are
  dropped and logged as `secretary_peer_limit`, existing peers stay allowed).
  Guest attachments are not downloaded; text-with-media gets an
  attachment-omitted note. Secretary model calls use
  `DISPATCH_SECRETARY_MODEL` (default `muse-ember-1.1`) and trim history to the
  `DISPATCH_CONTEXT_LIMIT_TOKENS` (default 100000) token cap.
- The secretary worker uses a separate system prompt with no identity files,
  owner memory, or owner conversation history. Guest text is wrapped as
  untrusted data. Only one tool is exposed and enforced in code:
  `leave_message_for_ahsan({"message": str})`, max 500 chars. Any other model
  tool call is blocked and logged as `secretary_tool_blocked`.
- Leaving a note stores it in `secretary_notes`, logs `secretary_note`, and
  queues a clearly-labeled untrusted note to the owner's Telegram chat through
  the outbox without inserting it into owner messages. Guest replies are
  queued to `telegram:<chat_id>`; failures fall back to a short offline reply.
  The worker respects the global pause switch.

## Telegram approval buttons

- Pending approvals are sent as one batched owner message per owner channel.
- A lone pending `dispatch_send_dm` approval renders as a short preview with
  only the recipient and exact text, followed by
  `reply yea to send or nay to drop.` instead of the generic approval line.
- Telegram also sends `sendMessage` with `reply_markup.inline_keyboard`; each row has
  `Approve <code>` and `Deny <code>` buttons with callback data
  `a:<approval id>:1` / `a:<approval id>:0`. While a batch is open, the same
  Telegram message is edited as approvals arrive or resolve; resolved rows stay
  on the card with `✓ Approved` / `✕ Denied` / `⌛ Expired` and only pending
  rows keep buttons. When no approvals are pending the card remains in place
  with an empty inline keyboard, and the stored message binding is cleared so
  the next approval sends a fresh message (editing an old Telegram message does
  not notify or move it). Batch state includes a `message_at` timestamp; legacy
  bindings without it are replaced with a fresh message. The scheduler retries
  pending batch delivery every 5 seconds.
- Telegram `callback_query` updates are accepted only from the configured
  numeric IDs or usernames. The callback resolves the approval through the same
  daemon resolver as the HTTP API, answers the callback with the resulting
  status, and refreshes the batch message.
- Owner chat and WebChat keep the text fallback: `yea`, `nay`, or `yea CODE` /
  `nay CODE` (`yes`/`no` and similar aliases still work). Multiple pending
  approvals require the 4-character code.

## Dashboard proxy

- `/` serves the agent-focused harness (`index.html`, `ui.css`, `app.js`).
  `/harness.html` serves the DM console (`harness.html`, `harness.css`,
  `harness.js`). Both load through the same dashboard server.
- `dashboard/server.py` forwards `/api/agent/*` for GET/POST/PUT/DELETE/PATCH to
  `AGENT_URL` default `http://127.0.0.1:8792`, preserving query and
  `Authorization` header (and `Content-Type: application/json`). It must not
  inject a token; agentd returns 401 when the browser has none. Host allowlist,
  Origin check, and JSON-body rules still apply to the dashboard request.
- If agentd is unreachable return 502 `{"error": "agent daemon unreachable"}`.

## Discord presence

The harness publishes read-only friend/DM presence to `harness.db` state keys:

- `presence:snapshot`: JSON `{"ok": bool, "status": "ok"|"error",
  "source": "discord"|"fake", "error": str, "updated_at": iso,
  "collected_at": iso, "presences": [{"id": str, "username": str,
  "global_name": str, "name": str, "nickname": str,
  "status": "online"|"idle"|"dnd"|"offline", "activities": [str],
  "client_status": object, "updated_at": iso, "thread_id"?: str}]}`.
  `harness/run.py` refreshes it every `HARNESS_PRESENCE_INTERVAL` seconds
  (default 20) during polls, naps, quiet hours, and long breaks, and keeps the
  last presences while marking a refresh error.
- `presence:channels`: JSON `{thread_id: [user_id, ...]}` captured from
  Discord channel recipients so presence maps to `discord:<channel_id>` rows.

`DiscordSource.presence()` opens a read-only Gateway v10 WebSocket inside the
already logged-in Discord page using the captured user token. `READY`
supplies relationships and non-offline friend presences; `PRESENCE_UPDATE`
updates them. It never sends messages, edits read state, or changes presence.
`FakeSource.presence()` reads the fake server's `/control/presence`.

Dashboard read API:

- `GET /api/presence` -> `{"ok": bool, "status": "ok"|"error"|"unavailable",
  "source": str, "error": str, "updated_at": iso|null,
  "collected_at": iso|null, "stale": bool,
  "counts": {"online": int, "idle": int, "dnd": int, "offline": int},
  "items": [{"id": str, "name": str, "username": str, "global_name": str,
  "nickname": str, "status": str, "activities": [str],
  "client_status": object, "updated_at": iso|null, "thread_id": str,
  "stale": bool}]}`. `stale` is true when the snapshot is not ok or older than
  `HARNESS_PRESENCE_STALE_SECONDS` (default 120).
- `GET /api/status` carries the same summary (without `items`) under
  `presence`.
- `GET /api/threads` items carry `presence`: `{"status": str,
  "activities": [str], "updated_at": iso|null, "stale": bool}` or `null`,
  matched by channel recipients or thread name.
- `GET /api/agent/tools` exposes `dispatch_presence` as R0 read-only. Its
  arguments are optional `{"recipient": str}`; without a recipient it returns
  the presence snapshot (up to 100 items), with a recipient it filters by
  name/username/nickname/thread_id and falls back to lane matching via
  `/api/threads`. `dispatch_threads` includes each thread's `presence`.

The DM console shows a presence pill on DM thread rows and in conversation
meta. The agent harness inspector shows a Discord presence card.

## Harness outbound queue

Table in `harness/harness.db`:

```sql
create table if not exists outbound_messages (
  id integer primary key autoincrement,
  idempotency_key text not null unique,
  thread_id text not null,
  thread_name text not null default '',
  message text not null,
  approval_id text not null default '',
  force integer not null default 0,
  status text not null default 'queued',
  error text not null default '',
  external_id text not null default '',
  created_at text default current_timestamp,
  updated_at text default current_timestamp
);
```

Dashboard endpoints:

- `POST /api/outbound` body `{"thread_id": str, "message": str,
  "approval_id": str, "force": bool optional, "idempotency_key": str optional,
  "thread_name": str optional}`. Requires non-empty `thread_id`, `message`,
  `approval_id`; message <= 2000 chars. `thread_name` is resolved canonically
  from the store for `thread_id`; unknown threads are rejected 400 and caller
  names are ignored. `approval_id` is always verified against the agent DB
  (`DISPATCH_AGENT_DB`, default `~/.dispatch/agent/agent.db`; the deployed
  dashboard and harness plists set it explicitly) and must be an approved
  `dispatch_send_dm` approval in that agent DB whose stored `thread_id` and
  `text` match the request exactly (mismatch -> 403). Inserts queued row
  (idempotent by `idempotency_key`) and sets `dashboard:poll` so the harness
  wakes promptly. Returns `{"item": outbound item}`. A repeated idempotency key
  returns the existing item without duplicating.
- `GET /api/outbound?limit=20` -> `{"items": [outbound item]}` newest first.
- Outbound item shape: `{"id": int, "idempotency_key": str, "thread_id": str,
  "thread_name": str, "message": str, "approval_id": str, "force": bool,
  "status": "queued"|"sending"|"sent"|"error", "error": str,
  "external_id": str, "created_at": iso, "updated_at": iso}`.

Harness consumer in `harness/run.py`:

- Enabled only when `HARNESS_OUTBOUND_QUEUE` is not `0/false/no` (deployed
  LaunchAgent sets it to `1`; default off for bare repo runs).
- Called in the normal poll loop after `hyper_followup`, and in `--once` mode.
- On startup (`main`) mark any `sending` rows as `error` with
  `"uncertain: interrupted while sending"` so they are never auto-resent.
- Global pause (`control:paused=1`) leaves rows queued and returns without
  sending.
- Every outbound send, including messages to sensitive contacts such as
  pivonka or Nimish, requires a matching approved `dispatch_send_dm` payload;
  there is no separate lane blocklist. Requests still need the owner's exact
  recipient/text approval before this consumer calls `source.send`.
- Telegram HTTP 429 honors `retry_after` from `Retry-After` or the Telegram
  `parameters.retry_after` body. Polling waits the reported delay before the
  next `getUpdates`; outbox sends requeue the row up to 5 attempts and wait the
  reported delay before continuing.
- Group threads are marked `error` `"group thread"`.
- `thread_name` is always resolved from `store.thread_name_for(thread_id)`;
  unknown threads error `"unknown thread"` and caller-supplied row names cannot
  bypass canonical thread resolution or group checks.
- The consumer always re-verifies `approval_id` against the approved
  `dispatch_send_dm` payload (thread + text) in the agent DB (default
  `~/.dispatch/agent/agent.db`) and errors `"approval invalid: ..."` on
  mismatch or missing database.
- Paused threads: require `force=1` and non-empty `approval_id`; otherwise mark
  `error` `"thread paused"`.
- Mark `sending` before `source.send`; success marks `sent`, stores `external_id`,
  calls `add_sent_message`, `save_reply(f"outbound:{id}", thread_id, message,
  "sent", sent_id)`, and logs event `outbound_sent`; failure marks `error` and
  logs `outbound_failed`. Send at most one message per call.
- Never duplicate: idempotency unique key plus `sending` crash recovery.

## Coding jobs

- A job result stores `base_commit` (the branch base), `commit` (branch tip),
  `changed_files`, `diff_stat`, `diff`, `session_id`, `session_reused`, and
  when supervision is enabled `supervisor: {"enabled": true, "turns": int,
  "interrupts": int, "messages": [{"role", "kind", "text", "turn",
  "created_at"}]}`. Director/worker exchanges are also stored in the
  `coding_messages` table (`job_id`, `role`, `kind`, `text`, `turn`,
  `created_at`).
- `DISPATCH_SUPERVISOR` defaults to `1`. Supervised runs stream the worker's
  JSON stdout instead of waiting for exit: parse `sessionID`, text, and tool
  activity; persist director prompts, worker replies and corrections; and watch
  working-tree and committed paths for `allowed_paths` violations. A single
  working-tree scope violation is reverted and followed by a correction prompt
  in the same session; a repeated or committed violation fails with
  `changed path outside allowed paths`. When new activity is present after
  `DISPATCH_SUPERVISOR_CHECK_SECONDS` (default 20), the supervisor asks the
  configured agent model for strict JSON
  `{"action":"continue"|"interrupt"|"stop","message":str}` and can terminate
  the process group and resume the session with its correction. When a worker
  turn exits, it asks for `{"action":"done"|"continue"|"stop","message":str}`;
  continue instructions become the next prompt with `--session <session_id>`
  in the same worktree after checkpoint-committing clean in-scope working
  changes so a later correction rollback preserves earlier turns. A working
  tree rollback runs `git reset --hard HEAD` and `git clean -fd` and never
  follows symlinks outside the worktree. `DISPATCH_SUPERVISOR_MAX_TURNS` (default 6),
  `DISPATCH_SUPERVISOR_MAX_INTERRUPTS` (default 4), and
  `DISPATCH_JOB_TIMEOUT` (default 900) bound the loop; an unavailable or
  malformed decision falls back to accepting exit 0 or failing a non-zero exit.
  Active workers are registered in `ACTIVE`, so cancel, pause, and shutdown
  terminate them; cancelled or paused runs leave job status handling to the
  job worker loop as before.
- One active OpenCode session and worktree per repo is stored in the `state`
  table under `coding:session:<sha1(repo)[:16]>` as JSON
  `{"session_id": str, "worktree": str, "last_job_id": int, "updated_at": iso}`.
  The first job creates a worktree and parses `sessionID` from the CLI JSON
  event stream; later jobs reuse that same worktree directory (required because
  OpenCode binds a session to its directory) after resetting/cleaning it and
  checking out a fresh `dispatch/job-<job_id>-<repo>` branch from the repo's
  current HEAD. The CLI command is `opencode-cli run --format json --auto
  --archived --session <session_id> <instruction>` when reusing and omits
  `--session` for a fresh session. `fresh_session=true` clears saved state. If
  state is missing, the worker tries to match the latest finished coding job's
  worktree to an OpenCode session in `opencode-cli session list --format json`.
  Branches from previous jobs remain valid for `merge_job`.
- `allowed_paths` is optional. Entries are normalized to relative paths from
  the repo root; `.` or an absolute/repo-root path (even missing its leading
  slash) means whole repo, and outside/escaping entries are rejected before the
  job starts. It is enforced over the full branch diff from `base_commit` to the
  tip plus any uncommitted/untracked files. Both sides of renames count, and
  worker-created commits are validated the same way as working-tree edits.
- While a worker process runs, `jobs.updated_at` is touched every
  `DISPATCH_JOB_HEARTBEAT_SECONDS` (default 5) so status checks see a live
  heartbeat. On daemon SIGTERM/SIGINT shutdown, active coding workers are
  requeued and terminated cleanly instead of being orphaned; the next start
  claims the queued job.
- `merge_job` re-validates the branch diff against `allowed_paths` and refuses
  if the branch tip moved after the job finished.
- While paused, the job worker does not claim jobs, and pausing requeues and
  stops running coding workers.

## MCP tool naming

External MCP tools are exposed to the model as `mcp__<server>__<tool>`. Built-in
TemuBot tools use `dispatch_*`; coding tools `coding_*`; memory
`remember`/`search_memory`/`forget_memory`; reminders `add_reminder`/
`list_reminders`/`cancel_reminder`; shell `run_shell`/`list_processes`/
`process_output`/`stop_process`; news `news_search`; `tool_search`.
