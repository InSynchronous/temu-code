# fake DM smoke test

A local stand-in for Discord and the model API, plus a process-level test that
runs the real dashboard and the real harness loop against a temp database.

Nothing here talks to Discord, Playwright, or the live model endpoint. The
harness database, logs, media, and notification log under `harness/` are
untouched.

## run it

From the repo root:

```
harness/.venv/bin/python tests/fake_dm/smoke.py
```

Exit code 0 means all scenarios passed. On failure the script prints a report,
keeps the temp directory, and dumps the harness log, event stream, fake DM
state, notification log, and recent database rows.

Keep the temp directory on success too:

```
harness/.venv/bin/python tests/fake_dm/smoke.py --keep
```

The temp directory contains:

```
harness.db        temp SQLite database
logs/             harness.log, events.jsonl, harness.pid
notifications.log temp harness notification log
dm.log            fake DM service stdout
model.log         fake model stdout
dashboard.log     dashboard stdout
harness.log       harness stdout
dm.port           actual fake DM port
model.port        actual fake model port
```

## ports

The fake DM and fake model servers bind `127.0.0.1:0` and write the chosen port
to their `--port-file`. The dashboard gets a free port from the OS. Nothing uses
a fixed port, so two smoke runs can happen at the same time.

Each instance has its own `HARNESS_DB`, `HARNESS_LOG_DIR`, and `HARNESS_PID`, so
the second run does not touch the first one's database, logs, or pid file.

## env

The smoke script sets these for the dashboard and harness subprocesses.

| variable | purpose |
|---|---|
| `HARNESS_DB` | SQLite path. Default is `harness/harness.db`. |
| `HARNESS_LOG_DIR` | Directory for `harness.log`, `events.jsonl`, and the default pid file. Default is `harness/logs`. |
| `HARNESS_PID` | Explicit pid file path. Default is `$HARNESS_LOG_DIR/harness.pid`. |
| `HARNESS_MODEL_URL` | Model endpoint or base URL. Triage and reply both use it. Default is the live OpenCode Go endpoint. |
| `HARNESS_MODEL_KEY` | Key sent with the local model request. Default is `local` when `HARNESS_MODEL_URL` is set. |
| `HARNESS_FAKE_DM_URL` | Base URL for `FakeSource`. Default is `http://127.0.0.1:8790`. |
| `HARNESS_NOTIFY_DRY` | `1` skips `osascript` but still writes the notification log. Default is off. |
| `HARNESS_NOTIFY_LOG` | Notification JSONL path. Default is `harness/notifications.log`. |
| `HARNESS_PLATFORMS` | Source selection. The test passes `--platforms fake` as well. |
| `HARNESS_OUTBOUND_QUEUE` | Enables the approved outbound queue consumer for the outbound scenario. |
| `DASHBOARD_PORT` | Dashboard port. The script supplies a free one. |
| `DASHBOARD_HOST` | The script uses `127.0.0.1`. |

`HARNESS_MODEL_URL` accepts `http://host:port`, `http://host:port/v1`, or the full
`http://host:port/v1/chat/completions`. A local model does not need an API key.

## architecture

`dm_server.py` keeps threads, messages, and a sequence counter in memory. It
exposes:

- `POST /control/reset`
- `POST /control/thread`
- `POST /control/incoming`
- `POST /control/outgoing` (human messages, `ai: false`)
- `GET /control/outbox`
- `GET /control/state`
- `GET /poll?cursor=N`
- `GET /health`

Every message gets a stable `m<seq>` id and an ISO timestamp. The poll cursor is
a sequence number, so the fake source sees each new message once. The poll
response includes all rows per thread so `recent` looks like the Discord
source's recent context.

`harness/sources/fake.py` implements `name = "fake"`, `start()`, `logged_in()`,
`poll()`, `send()`, and a no-op `typing()`. It writes `thread_messages` with the
same shape as `DiscordSource`: `thread_id` is `fake:<id>`, plus thread name,
author, text, timestamp, `is_me`, `is_ai`, media, recent context, and reply
metadata. A new outgoing human message sets the thread to paused with source
`human`, which stops hyper, matching Discord.

`model_server.py` answers `POST /v1/chat/completions`. It picks a response from
the prompt shape:

- Triage prompts return JSON with `important`, `casual`, or `ignore`.
- Reply prompts return `lol yeah`, `yeah probably`, `hyper:ok`, `goalctx:<goal>`,
  or `voice:<persona>`. The question branch looks only at the newest `them:`
  line, so a question earlier in the thread does not change a later casual
  reply.
- Proactive prompts return a plan that names the goal and the opener `u around`.
- Persona drafts and lane analysis get small JSON objects.

The markers are what the smoke test asserts. The goal and voice markers prove
the relevant text reached the prompt, not just the database.

`smoke.py` creates the temp database, seeds four fixture threads with direct
`thread_messages` writes, starts the two fake servers, starts the dashboard, and
starts the real harness with:

```
--platforms fake --send --interval-min 0.4 --interval-max 0.8
```

The harness runs with `HARNESS_NOTIFY_DRY=1` and a temp `HARNESS_NOTIFY_LOG`,
so the real notification path runs without touching
`harness/notifications.log`. Important cases assert the notification row and the
temp log entry as well as `decision.notify`.

The rest of the control flow goes through the dashboard HTTP API: pause, lane
arm/disarm, thread AI, hyper, standing goals, proactive plan/send, and persona
activation. Direct database writes are only used to seed fixture threads.
Before starting the harness, the script opens `/api/thread/fake:roger`. That
marks the thread hot and keeps the loop on active-conversation pacing, so a
random 30-90 second human break cannot make a 25 second assertion flaky.

A shim `osascript` in the temp `bin` directory absorbs any macOS notification
the dashboard tries to send during the run.

## covered

1. A casual friend message gets a reply through the normal lane path.
2. A direct question gets a reply when AI is explicitly on for the thread.
3. An important question (`can you pick me up at 8? [important]`) reaches
   triage, gets `priority=important` and `notify=true`, writes a notification
   row and temp log entry, and gets no reply.
4. A friend reply to the user's message in a paused thread is triaged and
   notified, not auto-replied.
5. An important message in a lane-off thread is triaged and notified, not
   auto-replied.
6. A human outgoing message pauses AI and stops an active hyper session.
7. A goal set through `/api/proactive/plan` with `mode=watch` and `queue=true`
   plans, queues, sends the opener when the thread is quiet, carries the goal
   into the next reply, and completes through `/api/standing`.
8. A queued opener stays queued while the thread is active; `send now` sets
   `force_send` and the harness sends it.
9. Global pause stops sends; resume lets the pending message through.
10. Lane disarm blocks casual replies; arming the lane restores them.
11. Hyper starts, sends turns, and stops at the turn limit.
12. Activating a persona changes the reply prompt and a preview line works.
    Persona scan/draft and lane analysis also run against the fake model.
13. An approved outbound message queues through `/api/outbound`, is idempotent
    by key, sends once through the harness, records the reply and sent id;
    owner-approved sensitive-lane sends work, and paused guards mark errors
    without sending.

## deliberately not covered

- Playwright, Chromium profiles, Discord login, and Instagram.
- The dashboard's static UI. No browser automation.
- Media download and image caching under `harness/media`.
- The call-detection goal path in `DiscordSource.should_complete_on_call`.
- Real triage quality. The fake model is deterministic on purpose.
- Long-run pacing, random breaks, and backoff behavior.
- The live `.env`, `harness/harness.db`, `harness/logs/`, or any running harness.

## preflight contract

`run.py` used to run every reply gate before triage. A question-shaped important
request was saved as `not analyzed: question for you` and never notified.

The parent fix narrows `preflight()` to messages that should not be triaged at
all: wrong platform, group thread, already replied, user replied, superseded,
and closer. Reply-only gates for lane off, pause, questions, direct replies,
hands-off, stale, gap, and caps still run in `maybe_reply`.

The smoke test asserts the fixed behavior with three checks: an important
question, an important message in a lane-off thread, and an important message
while a human is inactive in the thread all produce a real triage decision and
a notification, and none produce an outgoing message. An important message
inside the hands-off window after Ahsan's own human message in that thread is
preflight-skipped (`you're in the thread`) with no notification, because he is
already in that conversation. If `preflight()` starts returning a reply-only
reason for the inactive-thread cases again, scenarios 3-5 fail.
