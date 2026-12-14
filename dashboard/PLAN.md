# Dashboard plan

> **Superseded.** This file records the original logbook plan and is kept for
> history. The shipped dashboard is the dark inbox described in `DESIGN.md` and
> `dashboard/README.md`. The scope, composition, lane rail, API surface, and
> "one control" notes below no longer match the build: the dashboard now writes
> lanes, voices, goals, advice, hyper, handled marks, and queued openers.

A local console for the DM harness. It answers three questions in order: what
needs me, what did the harness do, and is it still running.

## Scope

In:

- Live harness state: running, paused, offline, last poll, send mode.
- A list of open AI conversations at the top, then every recent conversation
  episode (90 minutes of silence starts a new one).
- A chronological logbook of every message with its decision and outcome.
- A lane rail with per-friend counts (Roger, MyNameIsEgg, pivonka, Tomatofu,
  Nimish, plus group and unknown threads).
- Filters, search, and the harness log tail.
- One control: pause and resume polling.

Out:

- Sending, editing, deleting, or re-triaging messages.
- Notifications from the dashboard.
- Accounts, auth, remote hosting.
- Instagram. The source still exists but stays disabled.

## Composition

Logbook timeline, locked from the surface round. Paper, ink, and rust from the
existing practice UI, used with more density and restraint.

First viewport: a 56px status bar, then a 200px lane rail beside the logbook.
The page opens with the open AI threads, then all threads, then the log under a
date rule. No metric strip, no card grid.

## Data

Source of truth is `harness/harness.db`.

- `messages`: every ingested DM.
- `decisions`: priority, reason, notify flag.
- `replies`: generated text, status (`sent`, `error`), sent message ID.
- `reply_skips`: new table, one row per skipped reply with a reason.
- `notifications`: what macOS was told.
- `state`: `control:paused` is the pause switch.

Logs: `harness/logs/harness.log` for the tail, `harness/logs/events.jsonl` for
last poll time and startup mode, `harness/logs/harness.pid` for liveness.

## Harness changes

1. Add `reply_skips` to `store.py` with `save_skip()`.
2. Record every reply skip in `run.py` in addition to the event stream.
3. Write `harness/logs/harness.pid` at startup and remove it on exit.
4. Check `control:paused` each loop; sleep 5 seconds while paused.
5. Restart the daemon so the changes take effect.

Skipped replies are recorded, never retried. Pausing does not send, read, or
mark anything; it only stops the poll loop.

## API

`GET /api/status`

```json
{
  "running": true, "pid": 16473, "started_at": "...", "paused": false,
  "send": true, "platforms": ["discord"], "last_poll": "...",
  "counts": {"messages": 12, "important": 0, "sent": 1, "errors": 0, "skipped": 5, "notified": 0}
}
```

`GET /api/activity?limit=&lane=&kind=&q=` returns message rows joined with
decision, reply, skip, and notification data.

`GET /api/exceptions?limit=` returns held, failed, and skipped rows, held and
failed first.

`GET /api/lanes` returns the five lanes plus group and unknown counts.

`GET /api/log?lines=120` returns the tail of `harness.log`.

`POST /api/pause` with `{"paused": true}` writes the state flag.

## States

- Live: green square, last poll under 4 minutes.
- Stale: amber square, last poll 4 to 10 minutes.
- Offline: hollow square, pid gone, pause disabled.
- Paused: rust square, "resume" in the status bar.
- Empty: "Nothing needs you" and "No messages yet", each with the likely cause.
- Missing database: the page names the path and the command to start the harness.

## Responsive

- 960px and up: lane rail fixed at 200px, logbook beside it.
- 640 to 960: rail becomes a horizontal strip above the logbook.
- Under 640: rows stack time above text, filters scroll horizontally.

## Security

The dashboard binds `0.0.0.0` because LAN access was chosen. There is no login,
so anyone on the network can read DM text. Set `DASHBOARD_HOST=127.0.0.1` to
make it local again. It never exposes the Discord token; the token lives only in
the harness process memory.

## Done criteria

- Real rows from the database, no placeholder content.
- Pause flips the flag and the daemon stops polling, then resumes.
- No control can send or alter a message.
- Keyboard reachable, visible focus, AA contrast.
- Detector run, screenshots at 1440 and 390, DESIGN.md written from the build.
