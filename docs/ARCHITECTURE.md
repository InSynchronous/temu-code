# Dispatch system architecture

Read this before drawing. It describes the live DM harness, the dashboard, and
the offline clone evaluation as three connected systems that share one corpus
and one set of lane definitions. Do not merge them into a single pipeline. The
live path must stay visibly separate from the offline path, and the two model
access paths must stay separate too.

Snapshot date: 2026-12-14, local time. Updated for browser recovery work
(`harness:heartbeat`, `browser_restart`, and `/api/needs`).

## 1. What the product is

Ahsan has a prompt-only clone of his texting voice. It is not trained. It is
built from a Discord corpus, a blog corpus, and five per-friend lane cards.
The same lane cards drive:

- a live Discord harness that reads DMs, classifies them, notifies for
  important ones, and (when `--send` is on) replies to casual ones;
- a local dashboard that shows every conversation, the AI's messages, and
  per-conversation controls;
- an offline grading baseline and a practice chat used to judge how well the
  clone sounds.

Nothing is marked read. The harness never opens a thread in the Discord UI.
Sending exists only for the reply path, and only when the daemon was started
with `--send`.

## 2. The three systems

### A. Live harness

Runs on the Mac as `harness/run.py --send`, one process, one Discord source.
It owns a persistent Playwright Chromium profile at
`harness/profiles/discord/`. It polls Discord's own read-only REST endpoints
from inside that logged-in page, stores messages in SQLite, runs the
deterministic preflight for messages that should not be triaged, calls the
triage model for every other message, generates a reply only for casual
messages that pass the reply guards, and sends that reply through Discord's
message endpoint.

It writes a macOS notification for important messages. A preflight skip is only
for duplicates, superseded messages, closers, group threads, and unsupported
platforms; a question, a direct reply, a paused thread, or a lane that is off
can still be triaged and notified.

### B. Dashboard

A stdlib Python HTTP server at `dashboard/server.py`, bound to
`0.0.0.0:8789` with no authentication. It reads the same SQLite database and
the harness log files. It serves a static page from `dashboard/static/`.

The dashboard is read/write. Its POST routes cover:

- global pause/resume (`POST /api/pause`);
- per-thread pause, resume, AI takeover, forced reply, and thread resume (`POST /api/thread`, `POST /api/threads/resume`);
- marking a held message handled (`POST /api/needs/handled`);
- lane auto-reply switches, lane registry, profiles, and analysis (`POST /api/lane`, `/api/lane/new`, `/api/lane/update`, `/api/lane/analyze`);
- voice clone scan, draft, preview, save, activate, and delete (`POST /api/personas/scan`, `/draft`, `/preview`, `/save`, `/activate`, `/delete`);
- goals and openers (`POST /api/standing`, `/api/proactive/plan`, `/send`, `/cancel`, `/regenerate`);
- persistent goal advice (`POST /api/advice`, `/api/advice/delete`);
- hyper mode (`POST /api/hyper`).

It never sends a message itself and never edits a decision. The harness sends
queued messages.

### C. Offline clone evaluation and practice

These are separate local tools, not part of the live daemon:

- `eval/` holds the prompt-only baseline, the blind grading site on port 8787,
  the five lane analysis, and held-out rows.
- `eval/practice_server.py` on port 8788 drives the practice chat with six
  friends, link reading, and the Tamim reel mode.
- `eval/reel_reader.py` is the reel engine. It downloads a reel, extracts five
  frames, builds a contact sheet, and asks the local OpenCode vision path for a
  two-sentence description.

The offline tools use the local OpenCode service or CLI. The live harness uses
the OpenCode Go HTTP API directly and never starts an agent.

## 3. Actors and trust boundaries

- **Discord cloud**: DMs, group DMs, REST API, the logged-in web app.
- **Dedicated Chromium**: a persistent Playwright profile. It is not the
  OpenCode browser.
- **Discord source adapter**: `harness/sources/discord.py`. Captures the user
  Authorization header through CDP because this Chromium build hides
  `window.localStorage` on discord.com. The token lives in process memory only.
- **SQLite store**: `harness/harness.db`.
- **Harness daemon**: `harness/run.py`.
- **Model API**: `https://opencode.ai/inference/go/openai/v1/chat/completions`,
  model `deepseek-v4.1-flash`, direct HTTPS. Key comes from
  `OPENCODE_API_KEY` or the local OpenCode credential store.
- **macOS notifier**: `harness/notify.py`, `osascript`.
- **Dashboard server and browser client**.
- **Offline OpenCode CLI/service**: used by eval, practice, and the reel
  watcher. This is a different boundary from the live model API.

Trust notes that belong on the diagram:

- The dashboard has no login. Anyone on the LAN can read message text and press
  pause or episode controls.
- The Discord token never reaches the dashboard, logs, or database.
- The harness reads and sends as Ahsan's account; it does not use a bot token.

## 4. Storage model

One SQLite database: `harness/harness.db`.

- `messages`: every ingested incoming DM. Columns include platform, thread_id,
  thread_name, sender, text, timestamp, is_group, recent context JSON,
  reply_to_me, reply_to_author, reply_to_text.
- `decisions`: one row per analyzed or preflight-skipped message. priority,
  notify, leave_unread, reason, model, created_at.
- `notifications`: what macOS was told, one row per notified message.
- `replies`: generated reply text, status (`sent` or `error`), sent message IDs,
  incoming message ID, thread ID.
- `reply_skips`: one row per skipped reply with a reason. The dashboard renders
  these as "skipped · reason".
- `thread_messages`: the reconstructed conversation. Every live poll stores all
  fetched messages here, including Ahsan's, marked `is_me` and `is_ai`. The
  historical Discord export was imported here, about 6,300 messages across five
  lanes.
- `thread_controls`: per-thread controls, keyed by DM thread ID
  (`thread_controls.thread_id`). Older episode keys are still checked as legacy
  fallback in reply guards. Columns are
  paused, ai, source, and the hyper session fields (`hyper`, `hyper_turns`,
  `hyper_max_turns`, `hyper_max_minutes`, `hyper_followups`,
  `hyper_max_followups`, `hyper_followup_seconds`, `hyper_last_ai_at`,
  `hyper_started_at`).

The poll turns Discord call messages (type 3) into `[call]` rows. A call
completes the standing goal with reason `call` only when the goal text mentions
a call and the call is newer than both the poll cursor and the goal's
`created_at`. An old call row, or a goal about something else, leaves the goal
alone. Images are downloaded once into `harness/media` and served from
`/media/<id>.<ext>`, so the dashboard does not depend on the Discord CDN.

A pause compares the message timestamp with the pause `updated_at`. A newer
message clears a manual pause and continues; a `human` pause stays stopped.
`goal_context` returns the active standing goal even when no opener has been
sent. It looks for a sent opener whose goal text matches the standing goal and
whose `sent_at` is not older than the goal's `updated_at`, so editing a goal
does not inherit the previous plan. With no opener it returns the goal with an
empty plan and `proactive_id: null`; reply generation still gets the goal
block. A cleared or done row returns no goal and stops steering replies and
openers. `/api/standing` accepts `done: true` for a manual close.

Lane switches write `state:reply:lanes` through `POST /api/lane`. The harness
reads that state before every reply, so a switch takes effect on the next
message without a restart. `.env` only seeds the first set.

Hyper mode is stored on the DM thread, not the episode. `hot_thread` prioritizes
the hyper thread, so the Discord poll watches only that channel at 2-4 second
intervals. `maybe_reply` allows questions and direct replies to the AI once the
AI has spoken recently, uses a 2 second per-thread gap, and replaces the global
12/hour cap with a 60/hour per-thread cap.
Each sent turn increments `hyper_turns`; the session stops at the configured
turn or time limit, on a closer, or when a human message pauses the thread.
Hyper prompts use the last 20 `thread_messages`, including AI sends. The model
is told to answer the last message first and never return empty. Empty
responses retry once; if generation still fails, no filler fallback is sent.
Normal replies log `reply_error` and record a `model error` skip; follow-ups
log a warning and stop. When the last thread message is from the AI and no
reply has arrived, the loop sends a follow-up with a growing backoff, up to
`hyper_max_followups` (6 by default). A normal reply resets the count.

Before any send, the harness re-checks global pause, thread pause, lane/AI
state, and whether a newer message arrived during generation. A changed state
cancels the send. A queued goal opener checks a 60-minute quiet window before
sending unless `force_send` is set. When the thread is still active, the row
stays `queued` with `error='thread active'`; it does not fall back to draft, so
the next loop sends it once the window clears. `/api/proactive/send` accepts a
queued row and sets `force_send` for an immediate send.

The active voice is read from `personas` by `harness/reply.py` for every
generated reply. When the row is `ahsan` (kind `self`) the existing per-lane
prompt runs unchanged. When it is a clone, the prompt swaps the Ahsan style
card and lane examples for the persona card, measurements, tags, and verbatim
samples; the lane profile still supplies facts about the recipient. The
proactive planner makes the same swap. `harness/persona.py` owns extraction,
measurement, sampling, and model-assisted card drafting.

`/api/threads` returns one row per lane, the current episode, sorted by last
message. `/api/thread/<id>?at=<ts>` returns the episode that contains that
timestamp, which is how held log rows open their context. Per-thread AI controls
are keyed by the DM thread, not the episode; resuming clears stale episode
controls. Pauses with `source='human'` stay stopped until resumed from the
conversation header; soft pauses auto-reopen on a newer message. Episodes older than 72 hours (`HARNESS_THREAD_STALE_HOURS`) carry
`stale: true` and the client hides them behind `show old threads`.
Sending writes the message into `thread_messages` immediately with `is_me` and
`is_ai`, so the dashboard shows it before the next poll. The poll fetches the
last 25 messages per channel and stores attachments and embeds.

A viewed thread becomes hot (`hot:thread`). The harness then polls only that
channel every 3-6 seconds and caches the DM list, so the hot poll is one HTTP
request instead of ten. A dashboard touch (`dashboard:thread`) also wakes the
sleep loop. Replies are sent 1-4 seconds after generation with a typing
indicator. Quoted replies are used for messages older than 90 seconds or with
an attachment.

Images are downloaded and passed to the model as `image_url` parts. Links are
read with `eval/link_reader.py` before the reply prompt. The goal planner uses
the same image path when the last message is under two hours old.

- `proactive`: one row per planned opener. episode_id, thread_id, goal, plan,
  message, status (`draft`, `queued`, `sent`, `cancelled`, `error`), timestamps,
  sent_id, error.
- `lanes`: the lane registry. key, name, aliases, card, traits, interests,
  keywords, tone, avoid, notes, onboarded, position. Seeded with the original
  five plus Kaida. `POST /api/lane/new` adds a lane; new lanes start with
  auto-replies off. `POST /api/lane/update` saves the profile.
  `POST /api/lane/analyze` reads up to 30 thread messages and returns tags,
  tone, avoid, and questions. The reply and proactive prompts include the
  saved profile block.
- `forced_replies`: one row per thread with a pending explicit resume. Holds the
  target message id. `process_forced_replies` answers it before normal pending
  processing, bypasses the stale, superseded, gap, cap, hands-off, direct-reply,
  and question gates, and clears the row. A harness restart keeps the row.
- `advice`: persistent notes for goal planning. lane, thread_id, text, source,
  active, created_at. The planner includes all matching notes in its prompt.
  A note added during goal creation or draft regeneration is saved here.
- `proactive` carries `revision`, `advice`, `steps`, `step`, and `force_send`.
  The planner returns three concrete steps. `goal_context` returns the goal
  with or without a sent opener. After the last step it clamps to the final
  step and sets `exhausted`, so the goal keeps steering instead of going
  silent. A refusal clears the goal before generation. Regenerating updates the
  same draft row and increments the revision. `force_send` records an explicit
  quiet-window override. Setting a goal queues its draft in the same request.
- `personas`: switchable voices. key, name, kind (`self` or `friend`), source
  (`export`, `thread`, `text`, `manual`), source_ref, card, traits, interests,
  keywords, tone, avoid, notes, stats JSON, samples JSON, active, onboarded.
  Exactly one row is active; a partial unique index enforces it. `ahsan` is
  seeded as the default. `POST /api/personas/save` creates or updates a clone,
  `POST /api/personas/activate` switches the voice, and
  `POST /api/personas/delete` removes one without touching the message history.
- `standing_goals`: one standing goal per lane, keyed by the lane's DM
  thread_id. goal, enabled, status (`active`, `done`, or `cleared`), done_at,
  done_reason, timestamps. Cleared rows are tombstones: the UI omits them and
  `active_goal` refuses to fall back to an old proactive goal.
- `state`: scheduler and per-channel cursors, `control:paused`, `reply:lanes`,
  `hot:thread`, `dashboard:thread`, and `harness:heartbeat`. The heartbeat is a
  JSON record written by `publish_heartbeat()` in `harness/run.py`: pid, at,
  state, source, last_poll_ok_at, last_error, last_error_at, error_streak,
  browser_restarts, and retry_at. The dashboard reads it for live health and
  recovery state.

Files:

- `harness/logs/harness.log`: readable log.
- `harness/logs/events.jsonl`: one event per poll, decision, preflight skip,
  draft, send, error, pause.
- `harness/logs/harness.pid`: live daemon PID, removed on clean exit.
- `harness/profiles/discord/`: persistent Chromium session.
- `eval/.cache/reels/<shortcode>.json`: seven-day reel summary cache.

## 5. Conversation episodes

A Discord channel is not one thread on the dashboard. A channel is split into
conversation episodes by silence.

- Gap threshold: `HARNESS_THREAD_GAP=90` minutes.
- Episode ID: `<thread_id>@<start_timestamp>`.
- A channel's latest episode is `current`; older episodes are history.
- The dashboard lists the latest 30 episodes across all channels.
- The harness computes the same episode key for an incoming message by walking
  `thread_messages` backward until a gap larger than 90 minutes.

This is what stops pivonka from appearing as one 1,125-message thread. The
current pivonka conversation is around 69 messages. Older sessions are separate
rows.

Per-thread controls:

- `paused=1`: the AI will not reply in that thread or episode; incoming messages
  are skipped with "thread stopped". A dashboard pause is soft and auto-reopens
  on a newer message; a pause with source `human` stays stopped until resumed.
- `ai=1`: the AI may reply in that thread even if the lane is off.
- Both live in `thread_controls` under the DM thread ID; older episode IDs are
  still checked as fallback.
- Older episodes and group threads have no controls in the UI.

The lane policy is separate and keyed by lane name. The thread takeover is an
override, not a lane change.

## 6. Live poll flow

1. **Startup**: load `.env`, initialize SQLite, write the PID file, set
   `state["reply:lanes"]`, log startup.
2. **Launch**: open the persistent Chromium profile headed. Navigate to
   `https://discord.com/channels/@me` if needed.
3. **Auth**: try `localStorage.token`; it is undefined in this Chromium build.
   Attach a CDP session, enable Network, reload, capture the first
   `Authorization` header from `discord.com/api/v9`, cache it in memory. Retry
   twice if needed.
4. **Wait for login**: poll the auth check until it succeeds or the configured
   timeout expires.
5. **Poll**: `DiscordSource.poll()` calls the page's own API through
   `page.evaluate`:
   - `GET /api/v9/users/@me` to identify the viewer.
   - `GET /api/v9/users/@me/channels`, filter to DM and group DM, sort by last
     message, take at most 10.
   - For each channel, `GET /api/v9/channels/<id>/messages?limit=25` (40 for
     the hot channel), with a 0.9-2.3 second randomized delay between channels.
6. **Store thread context**: every fetched message goes into `thread_messages`,
   including Ahsan's own messages. Messages whose ID is in a sent reply are
   marked `is_ai`.
7. **Ingest incoming**: messages from other people that are newer than the
   channel cursor go into `messages`. The `recent` JSON stores the last eight
   messages with who/text/timestamp/ai flag. Discord reply metadata is stored as
   `reply_to_me` and `reply_to_text`.
8. **Advance cursor**: update `state["discord:<channel>"]` to the newest
   timestamp seen.
9. **Process pending**: `process_pending()` takes up to six undecided messages.

## 7. Preflight, triage, and reply guards

`preflight(row)` only short-circuits messages that should not be triaged at
all. A non-None reason records a `decisions` row with priority `casual`,
notify false, reason `not analyzed: <reason>`, and a `reply_skips` row. No model
call happens and no notification is sent.

Preflight reasons, in order:

- not a reply platform;
- group thread;
- already replied;
- Ahsan is the last human sender;
- a newer message superseded this one;
- a closer ("ok", "cool", "night", "lol", emoji only).

Every other message reaches the triage model, including questions, direct
replies, invitations, messages in a paused thread, and messages in a lane that
is off. An important decision writes a notification and does not call the reply
path. A casual decision calls `maybe_reply()`, which applies the reply-only
guards:

- lane off and no episode takeover;
- episode stopped;
- direct reply to Ahsan;
- Ahsan active in the thread within 10 minutes, unless the thread was explicitly taken over
  (`HARNESS_REPLY_HANDS_OFF`);
- a question or invitation, including "you coming tmr", "who do you think",
  "havent u", "can you";
- links disabled;
- older than 15 minutes;
- thread gap under 2 minutes;
- hourly reply cap reached.

A reply guard writes a `reply_skips` row and stops the reply. It does not undo
the triage or suppress an important notification. This matters because a
question such as "can you pick me up tonight?" used to be skipped before the
model ever saw it.


## 8. Triage

`harness/triage.py` sends a JSON-only rubric to the OpenCode Go API. System
prompt: decide important, casual, or ignore, with context rules. It returns
priority, notify, leave_unread, reason, confidence.

- **Important**: sends a macOS notification, leaves the DM unread. Never
  replies.
- **Casual**: proceeds to reply generation.
- **Ignore**: bots, spam, duplicates. No action.

Fallback keyword rules run if the API fails. Model calls are direct HTTPS; no
agent, no tools, no browser.

## 9. Reply generation and send

`harness/reply.py` loads:

- the active persona from `personas`;
- the global chat style card `eval/style/chat.md` when the persona is `ahsan`;
- the friend lane card `eval/style/people/<friend>.md` when the persona is
  `ahsan`;
- six real examples and two bursts when the persona is `ahsan`;
- the persona card, measurements, tags, and samples when it is a clone;
- the recent thread from the message's `recent` JSON;
- link text, if the message contains a URL and links are on.

For a thread with no lane card and an episode takeover, it uses the generic
lane card.

It asks for Ahsan's next message, one message usually, up to three, no labels.
The direct model API is used again. Then `maybe_reply` re-checks the reply
guards, waits 1-4 seconds normally (0.8-1.8 in hyper), sends 1-3 messages with
0.9-2.2 seconds between them (0.45-1.1 in hyper), and stores the sent IDs.

Send path: `POST /api/v9/channels/<id>/messages` from the page, with the cached
Authorization header and a nonce. On 401, clear the cached token, recapture, and
retry once. On failure, the reply row is status `error`; a future attempt is
allowed because only `status='sent'` counts as already replied.

## 10. Scheduling

`run.py` is a jittered loop, not a fixed timer.

- Normal delay after a poll: 75-210 seconds.
- 20% chance to add 30-90 seconds.
- Long break: 6-18 minutes, checked every 50-100 minutes, skipped while an
  active conversation is fast-polling.
- Quiet hours: 1:00-7:30 local, check the clock every 4 minutes.
- Explicit poll requests (`POST /api/poll`): always wake sleeps, bypass quiet
  hours and backoff for one immediate poll, and can wait for the next heartbeat
  `last_poll_ok_at`; agent/MCP message checks use this before reading.
- Fast mode: if any AI reply was sent in the last 30 minutes
  (`HARNESS_ACTIVE_WINDOW=1800`), a viewed thread is hot, or hyper is active,
  delay drops to 3-6 seconds; hyper polls every 2-4 seconds.
- Global pause: check `state["control:paused"]` every 5 seconds. Sleeps are
  broken into 5-second steps so pause takes effect quickly.
- Backoff: 30-75 minutes on 403 or 429.
- Browser recovery: when the Playwright page or browser closes, sources raise
  `BrowserSessionLost`; `run_browser_loop` logs a `browser_restart` event,
  writes the recovery heartbeat, and relaunches with 2-60 second backoff.
  `tests/harness/test_recovery.py` covers the relaunch path.
- Heartbeat: `publish_heartbeat()` writes `state["harness:heartbeat"]` on
  startup, after polls, while sleeping, and during recovery. The dashboard reads
  it for health instead of relying only on the pid file.
- One source at a time. Discord only at the moment; Instagram is present in
  code but disabled.

Replies happen only inside the live loop. The dashboard also posts macOS
notifications for standing drafts and completed goals.

## 11. Dashboard flow

Browser loads `dashboard/static/index.html`, `style.css`, `app.js`.

Every five seconds it fetches:

- `/api/status`: running, pid, paused, send mode, reply lanes, active persona,
  counts, last poll.
- `/api/lanes`: per-lane message counts and whether replies are enabled.
- `/api/personas`: persona cards, measurements, samples, active voice, and the
  export catalog. The Voices tab fetches it on open, not on the five-second
  poll.
- `POST /api/personas/scan` reads a source and returns stats and samples.
  `POST /api/personas/draft` asks the model for a voice card and tags.
  `POST /api/personas/preview` writes one sample reply without saving.
- `/api/activity`: the log, joined with decision, reply, skip, notification.
- `/api/threads`: latest 30 conversation episodes with start/end, count, AI
  count, active, paused, ai takeover, current flag.
- `/api/needs`: held messages that need a human (added with the recovery work;
  `/api/exceptions` remains the older held/failed/skipped route).

When a thread row is clicked, it fetches
`/api/thread/<channel_id>?start=<episode_start>` and renders the episode's
messages. The conversation header shows a `#conv-goal` button (`set a goal` or
`goal: ... · edit`) whenever the episode is current, not paused, not a group,
and AI or the lane is on. Clicking it opens the Goals editor on the Inbox; there
is no goal input in the thread view.

`POST /api/standing` saves, disables, or deletes a standing goal. A daemon
thread in the dashboard checks enabled goals every five minutes. For each one
it requires: current DM, AI lane or takeover, not stopped, no pending draft
anywhere, no opener for that thread in seven days, six hours of quiet, and a
local hour between 9 and 23. It then drafts an opener and posts a notification.
That is the backup path; it does not queue the draft.

A user-set goal plans with `force`, which skips the quiet window and the
seven-day rule, and queues the draft in the same request. The harness sends it
when the 60-minute quiet window is clear, or immediately if `force_send` is
set from the card's `send now`. A queued row that is held for an active thread
stays queued and is rechecked on the next loop.
The goal form is a per-lane panel on the home screen. The conversation header
shows the goal button that opens that editor.

Planning calls `POST /api/proactive/plan`. The dashboard server builds the
prompt from the lane card, recipient profile, persistent advice,
`eval/style/proactive.md`, five hardcoded opener examples, the last 20
messages, optional link text, and the goal, then calls the same direct model
API once. The returned plan and
message are stored as a `draft`. `POST /api/proactive/send` changes it to
`queued`; `POST /api/proactive/cancel` discards it. The harness sends one
queued row when it is not paused, not quiet, the episode is not stopped, the
conversation has not moved, and the plan is under 24 hours old. Automatic
openers are capped at one per thread every seven days; a goal started from the
UI bypasses that cooldown. A sent opener starts hyper, which handles the short
follow-ups. Incoming messages show the decision and outcome. AI messages carry
an AI chip and an accent-tinted bubble.

Controls:

- Pause button: `POST /api/pause` with `{paused: true|false}` writes
  `state["control:paused"]`.
- Stop/resume: `POST /api/thread` with `{thread_id: thread_id, paused: ...}`
  writes `thread_controls`.
- Let AI take over: same endpoint with `{ai: true}`.
- Turn AI off: `{ai: false}`.

The controls appear only on current episodes, and only when the control is
meaningful:

- let AI take over on a current human-controlled episode;
- stop/resume on a current AI-controlled episode;
- nothing on history or group threads.

The page defaults to a dark charcoal theme with a cobalt accent, green for
live state, amber for held messages, and red for stopped threads. Light is a
second token set. The theme toggle is in the top bar and the choice is stored in
localStorage.

## 12. Offline corpus and baseline

Data:

- `data/discord/corpus/messages.jsonl`: 2,568 messages, 2,446 unique, five lanes.
- `data/discord/corpus/pairs.jsonl`: 2,832 reply pairs with context.
- `data/blog/blog-body.txt`: 5,219 body words across four posts, 159
  paragraphs.
- `data/instagram/tamim-reels.jsonl`: 27 reels with reply/ignore labels.

Five lanes and their subjects:

- Roger: competitive programming, school.
- MyNameIsEgg: ELA, personal.
- pivonka: lab hardware, pricing.
- Tomatofu: deep systems.
- imnotthatsmart (Nimish): FRC operations, funding.

Baseline conditions: raw, card, card_last, fewshot, retrieved for chat; raw,
card, fewshot for blog. The held-out split is 25 chat rows and 12 blog rows.
Every generated row is one sample. No best-of-N. The grading site on 8787
stores blind votes and exports results.

The baseline is a measurement tool, not the live harness. It never sends to
Discord.

## 13. Practice and the reel engine

Practice server `eval/practice_server.py` on 8788. Five Discord lanes plus the
Tamim reel mode. Each prompt gets the lane card, real examples, real bursts,
and optional link text. The Tamim reel mode always replies; the 63% ignore rate
from the Instagram analysis is not used as a gate.

Reel engine `eval/reel_reader.py`:

1. Parse the reel shortcode, check the seven-day cache.
2. Download with yt-dlp, 90-second limit.
3. Read duration with ffprobe.
4. Extract five frames at 8%, 28%, 50%, 72%, 92%.
5. Tile them into a 360x640 contact sheet, 3x2.
6. Send the image to the local OpenCode CLI:
   `opencode run --agent voice --model opencode-go/deepseek-v4.1-flash
   --format json --archived --file contact.jpg "<prompt>"`.
7. Parse the JSONL text parts, join, cap at two sentences.
8. Cache the summary for seven days.

It has no audio transcription and no real motion. The harness does not call the
reel engine; link replies use `link_reader.py`, which reads Instagram captions
via oEmbed, not the video.

## 14. Failure handling

- Discord login missing: wait, log the URL, retry.
- Browser or page closed during poll: sources raise `BrowserSessionLost`; the
  browser loop logs `browser_restart`, publishes a `recovering` heartbeat, and
  relaunches with backoff.
- Token capture fails: retry reloads; log only lengths, never the token.
- Fetch aborted during page boot: retry the page evaluate three times.
- 401 on send: recapture token, retry once.
- 403/429: backoff 30-75 minutes.
- Model API failure: triage falls back to keyword rules; reply generation
  raises, `maybe_reply` logs `reply_error` and records a `model error` skip
  with no send, and hyper follow-ups log a warning and stop.
- Send failure: status `error`, not counted as a reply, can retry later.
- Dashboard without `harness/harness.db`: the server prints the path and exits.
  Start the harness first. Existing databases get missing tables created at
  startup.
- Missing reel tools: clean error, no cache write.

## 15. Current configuration snapshot

- Reply lanes: Roger, MyNameIsEgg, Tomatofu, pivonka (from
  `state["reply:lanes"]`). Nimish/imnotthatsmart is off. `.env` seeds the first
  run only; the dashboard switches write state after that.
- Model: `deepseek-v4.1-flash`.
- Harness: Discord only, `--send`, fast poll when active.
- Dashboard: `0.0.0.0:8789`, no auth.
- Episode gap: 90 minutes.
- Reply age limit: 15 minutes.
- Handoff window: 10 minutes.
- Thread gap: 20 seconds (2 seconds in hyper).
- Hourly cap: 12 replies per thread, 60 in hyper.
- Quiet hours: 1:00-7:30.
- Proactive dormancy: 6 hours for an automatic standing-goal draft.
- Standing goal window: 9:00-23:00.
- One opener per person per 7 days.

## 16. Diagram brief

The diagram should answer one question: how does a Discord message become a
notification, a reply, or a logged skip, and how do the dashboard controls
change that path?

### Suggested layout

Three horizontal bands, top to bottom:

1. **External**: Discord cloud, OpenCode Go model API, macOS notification
   center, the dashboard browser. Put the dedicated Chromium between Discord
   and the harness.
2. **Live harness**: scheduler, Discord source, SQLite, preflight gate, triage,
   reply generator, notifier. Show the poll and reply loops.
3. **Offline**: corpus, baseline, grading site, practice server, link reader,
   reel engine, local OpenCode CLI. Keep this visually separate from the live
   band.

A second, smaller diagram can show the reply decision as a flowchart:

`incoming -> preflight (duplicates, groups, closers only) -> triage ->
important? notify : reply guards -> send -> Discord`.

### Nodes

- Discord cloud
- Playwright Chromium profile
- Discord source adapter (poll, send, token capture)
- SQLite store with named tables
- Scheduler
- Preflight gate
- Triage model call
- Reply generator
- macOS notifier
- Dashboard server and static client
- MCP server (`mcp_server/server.py`, HTTP over the dashboard API)
- Proactive planner and queue
- OpenCode Go API
- Corpus importer / export
- Baseline generator and grading site
- Practice server
- Link reader
- Reel engine
- Local OpenCode CLI / service

### Edges

Number the main arrows:

1. Discord web app -> Chromium -> source adapter: read channels and messages.
2. Source adapter -> SQLite: messages and thread_messages.
3. Scheduler -> source adapter: poll on jitter.
4. SQLite -> preflight: undecided messages.
5. Preflight -> SQLite: skip decision and skip reason (no model).
6. Preflight -> OpenCode Go: triage for every message that was not skipped.
7. Triage -> SQLite: decision.
8. Triage -> notifier: important only.
9. Triage -> reply generator: casual only.
10. Reply generator -> OpenCode Go: draft.
11. Reply generator -> source adapter: send.
12. Source adapter -> Discord: message POST.
13. Dashboard -> SQLite: reads.
14. Dashboard -> SQLite: pause, episode stop, episode AI takeover.
15. Dashboard -> scheduler: pause flag.
16. Dashboard -> preflight: episode controls and lane policy.
17. Dashboard goal -> proactive planner -> OpenCode Go: one plan and opener.
18. Proactive planner -> SQLite: draft row.
19. Dashboard send -> SQLite: queued row.
20. Harness -> SQLite: queued opener, then send through the Discord source.
21. Offline corpus -> baseline -> grading site.
22. Practice server -> local OpenCode service.
23. Reel URL -> reel engine -> yt-dlp/ffmpeg -> contact sheet -> CLI vision.

Use solid arrows for data, dashed for control writes, dotted for model calls.
Mark the token as "memory only" near the source adapter. Mark the dashboard as
"no auth, LAN".

### What not to draw

- No training loop. There is no fine-tuning.
- No Instagram live source. It exists in code, disabled.
- No dashboard sending. The dashboard queues the opener; the harness sends it.
- No read receipts, no thread opening.
- No single merged model box. The live API and the offline local service are
  different paths.
- No "preflight is the token gate". It only drops duplicates, groups, closers,
  and unsupported platforms. Pauses, lane switches, and question guards run
  after triage so an important message still notifies.

### One-sentence caption

A Playwright-driven Discord poller feeds SQLite; preflight drops duplicates,
groups, and closers; triage sends important messages to macOS and casual ones
to a lane-conditioned reply generator; the dashboard reads the same store and
can pause the harness or hand one conversation episode to the AI.

## 12. Agent expansion

The agent runtime lives under `agent/` and runs as `ai.dispatch.agent` on
`127.0.0.1:8792`. It keeps its own SQLite database at `~/.dispatch/agent/agent.db`
and never opens the DM harness database directly. The dashboard proxies
`/api/agent/*` to the daemon and forwards the browser's bearer token; the token
is also stored at `~/.dispatch/agent/agent.token` with mode 600.

Flow from an owner text:

1. Channel adapter stores an inbound message with a unique external ID, records
   the owner's channel/conversation, and queues a run unless it is an approval
   reply, `stop`, or the kill switch is on.
2. The coordinator builds the system prompt from `agent/identity/` files and
   local `agent/skills/*.md`, recent messages, and memory FTS results, then calls
   the OpenAI-compatible model with built-in and MCP tool schemas.
3. Tool calls pass policy in code. Read tools run directly; local actions run
   directly only before any tool result in that run. External sends, Dispatch
   mutations, merges, and any local side effect after tool output create an
   approval with canonical JSON, a SHA-256 payload hash, a 4-character code, and
   a 30-minute expiry. The run suspends with its transcript and pending call
   stored in SQLite. Transcript history is filtered to the run's conversation.
4. An owner approval resolves the exact payload once. Missing decisions are
   rejected; already resolved, expired, or tampered approvals return a conflict
   and never execute. The run resumes, rechecks policy and hash, executes the
   tool, appends the result, and continues the model loop. Denial or expiry skips
   the rest of that tool batch. The coordinator loop lets other runs proceed
   while one run waits for approval. Pause stops tool batches mid-run and
   requeues them.
5. Coding tools queue a job. The job worker creates a git worktree under
   `~/.dispatch/workspaces`, records the base commit, runs OpenCode CLI with a
   scrubbed environment, validates the full branch diff plus working-tree
   changes (including both sides of renames and worker self-commits) against
   allowed roots and `allowed_paths`, commits the branch, and queues a follow-up
   run in the parent conversation. Merge re-validates the diff and refuses if
   the branch tip moved; it is a separate approved tool. Pause prevents the job
   worker from claiming work and requeues/stops running workers.
6. `dispatch_send_dm` posts to the dashboard's `POST /api/outbound`. The
   dashboard resolves the canonical thread name from the store and, verifies the approved
   `dispatch_send_dm` payload (thread id and text) against the agent database
   (`DISPATCH_AGENT_DB`, default `~/.dispatch/agent/agent.db`). The
   harness re-resolves the canonical name and re-verifies the approval before
   consuming the queue when `HARNESS_OUTBOUND_QUEUE=1`: global pause leaves rows
   queued, unknown threads, group threads, and invalid approvals become
   errors, paused threads require `force` plus a verified
   approval, and `sending` rows interrupted by a crash become `error`
   (`uncertain`) instead of resending.
7. Agent messages go back to the owner's active channel: WebChat inserts into
   `messages`; Telegram goes through the agent outbox with allowlisted numeric
   user IDs, advances its poll offset only after durable ingest, chunks long
   replies without truncation, and marks ambiguous sends `uncertain`. Reminders,
   routines, MCP refresh, and approval expiry run in the scheduler thread;
   schema-changed MCP tools are disabled until re-enabled through the API/UI.

Testing uses fake model, Dispatch, Telegram, MCP, and coding-worker services in
`tests/agent/`; the harness outbound path is covered in
`tests/harness/test_outbound.py` and the fake DM smoke suite.
