# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Python stdlib HTTP server plus vanilla HTML, CSS, and JavaScript, reading the
harness SQLite database and log files. No build step. This follows the existing
`eval/practice_server.py` pattern.

## Users

Ahsan, running the DM harness on his Mac. He checks it from the same machine or
from a phone on the LAN. He wants to know what the harness saw, what it decided,
what it sent, and how to stop it quickly.

## Product Purpose

Make the DM harness legible and steerable: held messages, the current thread
per person, the lane goal, the reply or skip, and the notification trail.
Success means answering "what needs me, and is it still running?" in a few
seconds.

## Positioning

A local-first console where the model acts and the human audits. No cloud
dashboard. The UI queues DMs and goals; the harness sends them. Every skipped
reply carries a named reason.

## Operating Context

Discord DMs through a dedicated Playwright profile, macOS notifications, SQLite
at `harness/harness.db`, and JSONL events at `harness/logs/events.jsonl`.
Polling runs every 75 to 210 seconds with random skips and long breaks, every
3 to 6 seconds on a viewed or active thread, and every 2 to 4 seconds in hyper.
The harness writes `harness:heartbeat` on every loop, and the dashboard shows
recovery state when the browser relaunches. The dashboard is reachable from
other devices on the same network without a login.

## Capabilities and Constraints

Reads messages, decisions, replies, skips, notifications, and log events.
Writes: pause polling, turn auto-replies on or off per lane, add and edit lanes
and run lane analysis, pause or resume the AI in one chat, force one reply on
resume, mark a held message handled, start or stop hyper mode, set or clear a
lane goal, add or forget persistent goal advice, plan/queue/send/cancel/regenerate
an opener, and create/activate/edit/delete voices. It never sends directly; the
harness sends queued messages. There is no authentication; anyone on the LAN
can read message contents and write controls or queue a DM. That is the chosen
trade. All data stays on the machine.

## Evidence on Hand

`harness/harness.db` holds live messages, decisions, skips, notifications, sent
replies, standing goals, lanes, and voices. `harness/logs/` holds the readable
log and JSONL events. `harness/README.md` documents the harness. The dashboard
design language lives in `DESIGN.md` and `dashboard/static/ui.css`;
`eval/practice/` is the separate practice tool UI.

## Product Principles

- Needs you is the headline. Held messages are one tap from their conversation.
- One row per person, not one row per episode.
- Show the reason, not just the verdict.
- The console queues; the harness sends.
- Any agent can drive the same state through the MCP server.
- Lanes are a registry, not a hardcoded list. New people are onboarded from the
  Lanes view and start with auto-replies off. A scan of the conversation
  proposes traits, interests, keywords, tone, avoid notes, and questions.
- Sending a goal opener starts a hyper session automatically. The switch is
  still explicit for any other thread.
- Hyper mode is an explicit per-thread fast reply mode. It is capped by turns
  and minutes, answers one short message per turn, reads the last 20 messages,
  nudges up to six times with backoff after silence, and stops the moment Ahsan
  sends a message.
- Goals steer from the moment they are set, with or without a sent opener.
  Setting one queues its opener; the harness sends when the thread is quiet,
  and the card offers `send now` for an explicit override. A goal follows a
  three-step plan and clears on a refusal before the model runs.
- Goal advice persists. A note added with a goal, or with a draft rewrite, is
  stored and applied to later plans for that lane.
- Voices are switchable. Ahsan is the default; clones of other people are built
  from their own messages, measured, drafted, edited, and tested before they
  are saved. The active voice is visible in the header and applies to replies
  and proactive openers. Cloning never trains and never sends.
- State must be honest: live, recovering, paused, offline, stale.

## Accessibility & Inclusion

Keyboard reachable filters and pause control, visible focus, and AA contrast.
