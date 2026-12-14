# Dispatch dashboard

A local console for the DM harness. It reads `harness/harness.db` and the log
files. It can pause the harness, stop or hand over one conversation, manage
lanes and voices, set goals and advice, and queue proactive openers. It never
sends a message itself.

## Run

```
python3 dashboard/server.py
```

Open `http://localhost:8789`. On another device on the same network, use the
Mac's LAN address, for example `http://192.168.1.172:8789`.

The dashboard needs `harness/harness.db`. If the file is missing,
`python3 dashboard/server.py` prints `database not found: <path>` and the
harness start command, then exits. Start the harness (or run a dry pass) first.

## What it shows

- A top bar with live state, last poll, send mode, active voice, theme, and
  pause.
- A lane strip on the Inbox. The pills filter threads and the message log, and
  report which lanes are armed. Goals, needs, and voices stay global. The arm
  switches live in the Lanes view.
- Needs you: held messages, newest first, each with a person avatar. Clicking
  one opens the conversation episode that contains it.
- Goals: a global grid of compact lane slots. A lane with a goal becomes a card
  with the goal text and run state (`SET`, `IDLE`, `QUEUED`, `HELD`, `RUNNING`,
  `DONE`, `OFF`). Click a slot to open one full-width editor below the grid.
- Threads: one row per person or group, the current episode. Each row has an
  initials avatar, state dot, lane, state tags, last text, and age. Threads with
  no message in 72 hours collapse behind `show old threads`.
- Message log: the full log, collapsed until you open it or load a search or
  filter URL. It has outcome filters, search, and the reason behind every
  reply or skip. Rows open their conversation.
- A conversation view that fills the viewport: avatar header, bubbles, date
  dividers, image attachments, a goal button that opens the Goals editor, and
  thread AI/hyper/pause controls. Only the message pane scrolls.
- URL state: `?lane`, `?view`, `?persona`, `?thread`, `?at`, `?kind`, and `?q`
  survive reload and browser back/forward. `?view=agent` opens the Agent tab.
- Agent tab: Dispatch chat with owner and agent bubbles, composer, pending
  indicator, and 4-second incremental polling. Above the two-column body is the
  approval panel: exact tool action, risk chip, code, expiry, collapsible args,
  and Approve/Deny buttons. The right rail holds Work (runs, jobs, event
  timeline), Memory, Reminders, Routines, and MCP servers with a searchable
  tool catalog and add/refresh/delete controls. A header block shows identity,
  live/paused state, model, channels, and pause/resume plus Stop work. The tab
  is token gated: paste the value from `~/.dispatch/agent/agent.token` once;
  the browser stores it in localStorage under `dispatch-agent-token`, sends it
  as `Authorization: Bearer`, and clears it on 401 or forget-token.
- A dark/light toggle in the top bar. Dark is the default; the choice persists
  in localStorage.

## Pause

The pause button writes `control:paused` to the harness state. The daemon checks
it between polls and while it sleeps, so it stops within about five seconds. A
poll already in flight finishes. Resume works the same way.

Pausing never sends, reads, or marks anything in Discord. The per-chat button
pauses the whole DM channel, not one episode. A dashboard pause is soft: the
next message from that person reopens the thread automatically and clears the
pause, so a new conversation is not blocked by an old stop. A pause triggered
by Ahsan sending a manual message has source `human` and stays stopped until
you resume it from the conversation header. The global pause stops polling.

## Goal per lane

Open a person's conversation. The header shows a `set a goal` button, or
`goal: ... · edit` when a goal exists. Click it to open the Goals editor on the
Inbox; there is no goal input in the thread view. Example:
`convince him to come to my house today to hang out`. The goal is stored for
the whole lane, so it survives new episodes.

`start goal` saves the goal, writes a plan and opener, and queues the opener.
The harness sends it on the next loop when the thread has been quiet for 60
minutes. If the thread is already quiet, it sends right away. A queued card
shows `held: thread active` until then, with `send now` to override the quiet
window and `cancel` to stop it.

The opener is not the goal. It is a short ping; the goal steers the following
replies. A goal also steers replies before any opener is sent, so a friend who
messages first still moves the conversation toward the goal.

The server writes the plan and message from the lane card, the recipient
profile, persistent advice, `eval/style/proactive.md`, five hardcoded opener
examples, the last 20 messages, optional link text, and the goal. A direct goal
gets a direct message; it is not softened into a check-in. `new opener` makes
a draft for review instead of queueing one.

The dashboard checks saved goals every five minutes. When the thread has been
quiet for six hours and nothing was drafted or sent for that person in seven
days, it writes a new draft and posts a macOS notification. This is the backup
path for a goal that was never started, not the normal one.

A goal is cleared by `done` or `clear`, by a refusal in the thread, or by a
Discord call when the goal itself asks for a call and that call is new. An old
call row cannot kill a goal, and neither can a call in a thread whose goal is
about something else. Clearing removes the goal from the lane, stops steering
replies, and stops drafting. The record keeps `done_reason` for audit. Setting
a new goal reopens the lane. The dashboard process must stay running for this.

The harness sends one queued opener on its next loop when it is not paused,
not in quiet hours, and the conversation has not moved since the draft was
made. A held row stays queued instead of dropping back to draft, so it sends
as soon as the thread clears without another click. The opener is stored as an
AI message, and a hyper session starts so the fast back-and-forth begins
without a second switch. If the friend replies, the normal auto-reply path
takes over. If nobody replies, hyper sends the configured nudges and then
stops. The quiet watcher allows one automatic opener per person every seven
days; a goal you start yourself is not held to that cooldown.

The goal is per lane, so it survives new conversation episodes. Setting a new
goal replaces the old one.

## Writes

The dashboard never sends directly. Its POST routes write:

- `POST /api/pause`: global pause/resume (`state["control:paused"]`).
- `POST /api/thread`: pause/resume a DM thread or turn AI takeover on/off; resume queues one forced reply and clears global pause.
- `POST /api/threads/resume`: resume a thread from the conversation action.
- `POST /api/needs/handled`: mark a held message handled.
- `POST /api/lane`, `/api/lane/new`, `/api/lane/update`, `/api/lane/analyze`: toggle lane auto-replies and manage lane profiles.
- `POST /api/personas/scan`, `/api/personas/draft`, `/api/personas/preview`, `/api/personas/save`, `/api/personas/activate`, `/api/personas/delete`: clone, draft, preview, save, activate, or delete a voice.
- `POST /api/standing`: save, disable, or clear a lane goal.
- `POST /api/proactive/plan`, `/api/proactive/send`, `/api/proactive/cancel`, `/api/proactive/regenerate`: plan, queue or force-send, cancel, or rewrite an opener.
- `POST /api/advice`, `/api/advice/delete`: add or remove persistent goal advice.
- `POST /api/hyper`: start or stop hyper mode for a thread.

Read routes include `/api/status`, `/api/activity`, `/api/needs` (held list),
`/api/exceptions`, `/api/lanes`, `/api/advice`, `/api/personas`, `/api/threads`,
`/api/thread/<id>`, `/api/proactive`, `/api/standing`, and `/api/log`.

## Message freshness

A reply sent by the harness appears in the thread immediately; the dashboard
does not wait for the next poll. Messages you send from the Discord app appear
after the next poll. While a conversation is open, the harness polls only that
channel every 3 to 6 seconds instead of every 75 to 210. The reply itself is
sent 1 to 4 seconds after it is generated, with a typing indicator while the
model works.

Images and links in Discord are read. Attachments are passed to the model as
images; link text is fetched before the reply. A quoted reply is used when the
message is more than 90 seconds old or carries an attachment.

An open current episode follows new messages into a new episode. A historical
episode stays pinned.

## Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `DASHBOARD_HOST` | `0.0.0.0` | Bind address. Use `127.0.0.1` for local only. |
| `DASHBOARD_PORT` | `8789` | Port. |
| `DASHBOARD_ALLOWED_HOSTS` | empty | Extra comma-separated hostnames allowed in the Host header. IP literals and `localhost` are allowed already. |
| `AGENT_URL` | `http://127.0.0.1:8792` | Agent daemon base URL for the `/api/agent/*` proxy. |

## Security

There is no login. Anyone on the network can read message text and press pause.
That was the chosen trade for phone access. To close it, start with
`DASHBOARD_HOST=127.0.0.1 python3 dashboard/server.py`.

The server rejects unknown Host headers, requires `Content-Type: application/json`
on POST, and keeps the same-origin Origin check, which blocks DNS rebinding and
simple cross-site form posts. If you use a LAN hostname instead of an IP, add it
to `DASHBOARD_ALLOWED_HOSTS`. Cached media serves raster images only, with
`nosniff` and a sandbox CSP.

The Discord token is never exposed. It lives only in the harness process memory.

## Files

- `server.py`: stdlib HTTP server and JSON API.
- `static/`: the page, styles, and client script.
- `PLAN.md`: superseded original logbook plan, kept for history. Current design is in `../DESIGN.md` and this README.
