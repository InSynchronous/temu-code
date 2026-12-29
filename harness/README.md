# DM triage harness

Local DM poller. Reads Discord DMs through a dedicated Playwright profile, classifies new
messages, and sends a macOS notification for important ones. It can also reply
to casual messages when started with `--send`. The Instagram source is present
but disabled for now. It never marks threads read or opens threads in the UI. It only
sends when `--send` is passed, and never to an important message.

No OpenCode browser. No OpenCode agent. The only OpenCode service used is the
model API at `https://opencode.ai/inference/go/openai/v1`.

## Design

- `sources/instagram.py` and `sources/discord.py` keep a persistent Chromium
  profile each and poll the page's own read-only endpoints.
- Discord in this Chromium build does not expose `window.localStorage` on
  discord.com, so the token cannot be read from storage. `sources/discord.py`
  captures the Authorization header from Discord's own API traffic through CDP
  and keeps it in memory. It is never logged or written to the database.
- `triage.py` calls the model API directly with a JSON-only rubric.
- `reply.py` generates casual replies from the same lane cards and examples,
  using the direct model API. No OpenCode agent.
- `store.py` is SQLite: messages, decisions, notifications, replies, skips,
  lane and voice registries, and per-thread state.
- `notify.py` sends a macOS notification through `osascript`.
- `run.py` is the daemon and the jittered scheduler. It publishes
  `state["harness:heartbeat"]` with pid, state, source, last poll, error streak,
  browser restart count, and retry time, and relaunches a closed Playwright
  browser with `browser_restart` events and backoff.
- The dashboard lives in `../dashboard/`; see `dashboard/README.md`.

## Pacing

The scheduler is deliberately not rhythmic:

- One source at a time, 75-210 seconds between polls.
- 20% chance to add a 30-90 second skip.
- A 6-18 minute break every 50-100 minutes.
- No polling from 1:00 to 7:30 local time by default.
- At most 10 Discord channels and 6 Instagram threads per poll, with
  0.9-2.3 second randomized gaps between requests.
- Backoff of 30-75 minutes on 403/429.
- No concurrent requests, no thread opening, no read receipts. Sending happens
  only through the auto-reply and queued-opener paths when started with `--send`.

## Setup

Playwright is installed in `harness/.venv`. If rebuilding:

```
python3 -m venv harness/.venv
harness/.venv/bin/pip install playwright
harness/.venv/bin/playwright install chromium
```

Log in once:

```
harness/.venv/bin/python harness/run.py --login --platforms discord
```

One Chromium window opens. Log into Discord. The command waits up to 10
minutes. The profile persists in `harness/profiles/discord/`.

Instagram is disabled by default. To enable both later, set
`HARNESS_PLATFORMS=discord,instagram` in `.env` and run
`--login --platforms discord,instagram`.

Run:

```
harness/.venv/bin/python harness/run.py
```

The default is Discord only. `--platforms discord,instagram` enables both.

Dry test one pass:

```
harness/.venv/bin/python harness/run.py --once --no-notify
```

## Policy

Important: a direct request, plan, time/place question, money, deadline, safety,
family, or someone waiting. The harness sends a macOS notification and leaves
the message untouched.

Casual: reactions, links, reels, banter, closed threads. Logged. No
notification. With `--send`, `reply.py` can answer in the friend's lane.

Ignore: bots, spam, system messages.

A message that arrives while Ahsan himself sent a human message in that same
thread within the last 10 minutes (`HARNESS_REPLY_HANDS_OFF`) is skipped in
preflight as `you're in the thread`: no triage, notification, held need, or
auto-reply. `GET /api/needs` also omits important items when Ahsan replied
after them or is active in the thread inside the same window.

The first poll looks back 30 minutes. After that, per-thread state means only
newer messages are considered. Messages are never marked read.

While a conversation is active (an AI reply in the last 30 minutes, a viewed
thread, or a hyper session), polling switches from 75-210 seconds to 3-6
seconds for normal active threads and 2-4 seconds in hyper. Long breaks are
skipped while the conversation is active.

Explicit message checks always request a fresh poll through `POST /api/poll`.
The request wakes any sleep, bypasses quiet hours and backoff for one immediate
poll, and the endpoint can wait until `harness:heartbeat.last_poll_ok_at`
advances past the request. `dispatch_threads`, `dispatch_conversation`,
`dispatch_needs`, and the MCP `poll_now`/message-read tools use this path.

## Auto-reply

Auto-reply is off unless you start the daemon with `--send`. Without it, every
casual reply is printed as a draft and nothing is sent.

Which friends can get a reply is controlled by the lane switches in the
dashboard, which write `state["reply:lanes"]`. `HARNESS_REPLY_LANES` only
seeds the first run (default `imnotthatsmart`). Messages from other lanes are
still logged and triaged, but never answered.

Even with `--send`, the harness only replies when all of these hold:

- The message was triaged as casual, not important.
- It is a 1:1 Discord DM, not a group.
- The thread maps to a lane enabled in the dashboard (seeded once by
  `HARNESS_REPLY_LANES`).
- The message is not a closer ("ok", "cool", "night", "lol", an emoji-only
  message).
- The message is not a Discord reply to one of Ahsan's messages.
- Ahsan has not sent anything in the thread in the last 10 minutes
  (`HARNESS_REPLY_HANDS_OFF`).
- The message is not a question or an invitation ("how's it going?", "you
  coming tmr", "can you send that"). Set `HARNESS_REPLY_SKIP_QUESTIONS=0` to
  allow those.
- The thread has not been explicitly taken over. `take over thread`, `let AI
  take over`, `resume AI here`, or starting hyper bypasses the direct-reply,
  hands-off, and question guards. A new human message still pauses the thread.
- Ahsan has not already replied after it.
- The message is under 15 minutes old.
- The thread has not had a reply in the last 20 seconds
  (`HARNESS_REPLY_MIN_GAP`; 2 seconds in hyper).
- Fewer than 12 replies have gone out in this thread in the last hour.
- Hyper mode is off for the thread.
- Links are read first. If the link cannot be read, no reply is sent.

The reply is 1-3 messages, generated from the lane card, six real examples, two
real bursts, the recent thread, and any link text. Sending waits 1-4 seconds
first, then 0.9-2.2 seconds between a burst. Important messages never get an
auto-reply. They are notified and left alone.

### Hyperconvo mode

Explicit takeover is per thread and survives across messages. It is a stronger
statement than a lane switch: the AI may answer a direct reply to Ahsan, answer
a question, and answer inside the 10-minute hands-off window. The clear stop is
`pause AI here`, which also ends hyper.

`resume & reply`, `take over thread`, `let AI take over`, and starting a chat
with AI set a one-shot forced reply for the newest incoming message. For that
one message the harness ignores the stale, superseded, minimum-gap, hourly-cap,
hands-off, direct-reply, and question gates. It still refuses to duplicate an
existing reply. The forced request is stored in `forced_replies` so a harness
restart does not lose it. Resume and takeover also clear the global harness
pause, because the explicit action is meant to produce a reply now.

A goal steers replies from the moment it is set, with or without a sent opener.
The proactive planner writes three concrete steps. Each reply gets the goal and
the current step; a refusal (`nah`, `no`, `can't`, `busy`, `finals`) clears the
goal before the model runs. After the last step the plan is marked exhausted
and the goal keeps steering instead of going silent.

The proactive queue checks a 60-minute quiet window (`HARNESS_PROACTIVE_MIN_QUIET_MIN`).
If the thread was active more recently, the row stays queued with
`error='thread active'` and the next loop sends it once the window clears. A
forced send is stored with `force_send=1` and skips the window. Before any reply
is sent, the harness re-checks global pause, thread pause, lane/AI state, and
whether a newer message arrived during generation. If any changed, the send is
cancelled and the newer message is handled instead.

Hyper mode is an explicit per-thread switch, off by default. It is for one
person and one conversation, not a lane.

Sending a goal opener starts hyper automatically (`HARNESS_GOAL_HYPER=1`), so a
queued goal does not need a second manual switch. The hyper bar shows the
session and `stop hyper` ends it.

- Fast poll: every 2-4 seconds while the session is active.
- Reply delay: 0.8-1.8 seconds, then 0.45-1.1 seconds between lines.
- One short message per turn, no line breaks.
- It reads the last 20 thread messages, including its own, and is told to answer
  the last message first, add a concrete thought or question, and never return
  empty. Empty replies retry once; if generation still fails, no filler fallback
  sends. Normal replies log `reply_error` and record a `model error` skip;
  follow-ups log a warning and stop.
- Turn limit: 24 default, configurable 2-200.
- Time limit: 30 minutes default, configurable 1-600.
- Per-thread reply gap: 2 seconds. Per-thread cap: 60 replies/hour.
- Questions and direct replies to the AI are allowed once the AI has spoken
  in the recent context. Direct replies to a human Ahsan message stay blocked
  unless they are part of the AI turn.
- A human message from Ahsan pauses the thread and ends hyper immediately.
- If the other person goes quiet, it sends up to 6 short follow-ups, with a
  60, 120, 180, 240, 300, 360 second backoff. A new reply from them resets the
  follow-up count. Follow-ups count as turns and advance the goal plan.
- A closer, the turn limit, the time limit, pausing the chat, turning the lane
  off, or pressing `stop hyper` ends the session.
- Only one hyper session runs at a time. Starting a new one stops the old one.

Hyper mode answers each incoming message quickly. If the other person goes
quiet after the AI has spoken, it sends up to six short nudges over about 20
minutes, then sits idle until the time limit. It does not invent a monologue.

### Proactive opener

The dashboard can queue one opener for a dormant conversation. The daemon
sends it only when all of these hold:

- it was started with `--send`;
- the harness is not paused and it is not quiet hours;
- the episode is not stopped;
- the conversation has not received a new message since the plan was made;
- the plan is under 24 hours old.

The lane registry is the `lanes` table. `add lane` in the dashboard registers a
new person; new lanes start off. Lane auto-replies are controlled by the
switches in the dashboard Lanes view. The switch writes `state:reply:lanes`;
`HARNESS_REPLY_LANES` only seeds the first run. A lane can be turned on or off
while the harness is running.

The dashboard holds one standing goal per lane. `start goal` plans and queues
the opener in one request. The automatic pass drafts after six hours of quiet,
only between 9:00 and 23:00, and only when no other opener was made for that
person in the last week. That pass is the backup for a goal that was never
started.

A new Discord call message (type 3) clears the active goal with reason `call`
when the goal text asks for a call and the call is newer than both the poll
cursor and the goal. It posts a macOS notification. The dashboard can also clear a goal by
hand. The cleared row remains as a tombstone so the old proactive goal cannot
steer a later reply.

A paused thread is soft. When a new message arrives after the pause timestamp,
the harness clears the pause, logs `auto-reopened`, and handles the message
normally. An old stop does not silence the next conversation.

A pause with source `human` is different. When Ahsan sends a message himself,
the poll pauses the whole thread with source `human`. That pause is sticky: the
next incoming message does not reopen it. Resume it from the conversation
header. AI-sent messages are excluded, so the harness does not pause itself.

A message sent by the harness is written to `thread_messages` as soon as the
send succeeds, so the dashboard thread updates without waiting for a poll.

### Images and links

The poll stores Discord attachments and embeds with the message. Image
attachments are downloaded and sent to the model as image parts; link text is
fetched with `eval/link_reader.py` before the reply is generated. The same
image path is used by the goal planner when the last message is recent.

### Pace

While a thread is hot, the poll fetches only that channel every 3 to 6 seconds.
Other channels stay on the slower schedule. A typing indicator runs while the
model generates, and the send delay is 1 to 4 seconds. The minimum gap between
two AI replies in one thread is 20 seconds.

The opener is stored in `replies` like any other AI message, so it carries the
AI mark and the normal reply path takes over if the friend answers. Automatic
openers are capped at one per conversation every seven days; a goal you start
yourself bypasses that cooldown. With `HARNESS_GOAL_HYPER=1` (default), a sent
goal opener starts a hyper session, which sends up to six nudges if nobody
replies.

Confirm a sent reply exists in the channel:

```
harness/.venv/bin/python harness/verify_channel.py <channel_id> <message_id>
```

Start with a dry pass:

```
harness/.venv/bin/python harness/run.py --once
```

Then enable sending:

```
harness/.venv/bin/python harness/run.py --send
```

## Dashboard

A local console for this harness lives in `dashboard/`. Start it with:

```
python3 dashboard/server.py
```

It shows live state, held messages, threads, goals, lanes, voices, advice, the
message log, and the log tail. The dashboard can pause polling, control per-thread
AI/hyper state, edit lanes and voices, manage goals and advice, mark a held
message handled, and plan or queue openers. It never sends a message itself: the
harness sends queued openers and auto-replies. See `dashboard/README.md` for the
full route list and pause rules.

## Logs

The harness writes two local files:

- `harness/logs/harness.log` — readable startup, login, poll, decision, draft,
  send, skip, backoff, and error lines.
- `harness/logs/events.jsonl` — one JSON event per poll, decision, draft, send,
  skip, error, or browser_restart.

Tail them while it runs:

```
tail -f harness/logs/harness.log
tail -f harness/logs/events.jsonl
```

Set `HARNESS_LOG_LEVEL=DEBUG` or pass `--log-level DEBUG` for more detail.
Tokens and cookies are never logged. Message text is truncated in the event
stream.

## Model

`triage.py` uses `deepseek-v4.1-flash` with a JSON-only rubric. Set
`OPENCODE_API_KEY` in `.env` to use a key directly. If it is absent, the
harness reads the active OpenCode Go credential from the local database. No key
is written to the harness database or logs.

## Risks

Platform automation is against the terms of service for both Instagram and
Discord. The harness avoids the patterns most likely to look like a bot
(fixed cadence, concurrency, aggressive polling, sending), but it cannot make
automation acceptable to the platforms. Use it on your own account, at your own
risk. Discord's official bot API cannot read existing friend DMs; a bot token
would not solve that.

Message text goes to the model API for triage. If that is not acceptable, swap
`triage.py` for a local model.
