"""Reminders, routines, and approval expiry loops."""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from . import channels, db
from .util import iso, parse_iso, now

log = logging.getLogger("agent.scheduler")

WEEKDAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def parse_duration(text):
    match = re.search(r"(\d+(?:\.\d+)?)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days)\b", (text or "").lower())
    if not match:
        return None
    amount = float(match.group(1))
    unit = match.group(2)
    if unit.startswith("s"):
        return timedelta(seconds=amount)
    if unit.startswith("m"):
        return timedelta(minutes=amount)
    if unit.startswith("h"):
        return timedelta(hours=amount)
    return timedelta(days=amount)


def _next_time(day_offset, hour, minute, after):
    local = after.astimezone()
    target = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    target += timedelta(days=day_offset)
    return target.astimezone(timezone.utc)


def next_run(schedule, after=None):
    after = after or now()
    raw = " ".join((schedule or "").strip().lower().split())
    if not raw:
        raise ValueError("schedule is required")
    if raw.startswith("every "):
        delta = parse_duration(raw[6:])
        if not delta or delta.total_seconds() < 1:
            raise ValueError("invalid interval schedule")
        return after + delta
    if raw == "hourly":
        local = after.astimezone()
        nxt = local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        return nxt.astimezone(timezone.utc)
    match = re.fullmatch(r"(daily|weekdays)\s*[@:]?\s*(\d{1,2}):(\d{2})", raw)
    if match:
        kind, hour, minute = match.group(1), int(match.group(2)), int(match.group(3))
        if not (0 <= hour < 24 and 0 <= minute < 60):
            raise ValueError("invalid time in schedule")
        local = after.astimezone()
        nxt = _next_time(0, hour, minute, after)
        if nxt <= after:
            nxt = _next_time(1, hour, minute, after)
        if kind == "weekdays":
            check = nxt.astimezone()
            for _ in range(8):
                if check.weekday() < 5:
                    return check.astimezone(timezone.utc)
                check += timedelta(days=1)
            return check.astimezone(timezone.utc)
        return nxt
    match = re.fullmatch(r"weekly\s+([a-z]{3})\s*[@:]?\s*(\d{1,2}):(\d{2})", raw)
    if match:
        weekday = WEEKDAYS.get(match.group(1))
        if weekday is None:
            raise ValueError("invalid weekday")
        hour, minute = int(match.group(2)), int(match.group(3))
        local = after.astimezone()
        days = (weekday - local.weekday()) % 7
        target = local.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=days)
        if target <= local:
            target += timedelta(days=7)
        return target.astimezone(timezone.utc)
    raise ValueError("schedule must be 'every 10m', 'hourly', 'daily HH:MM', 'weekdays HH:MM', or 'weekly mon HH:MM'")


def scheduler_loop(stop_event):
    while not stop_event.is_set():
        try:
            db.expire_approvals()
            with db.conn() as conn:
                rows = conn.execute("select id, pending from runs where status = 'waiting_approval'").fetchall()
                for row in rows:
                    pending = json.loads(row["pending"] or "{}")
                    ident = pending.get("approval_id")
                    if not ident:
                        continue
                    approval = conn.execute("select status from approvals where id = ?", (ident,)).fetchone()
                    if not approval or approval["status"] != "pending":
                        conn.execute("update runs set status = 'queued' where id = ?", (row["id"],))
            if db.get_state("paused") == "1":
                stop_event.wait(1)
                continue
            stamp = iso()
            for reminder in db.due_reminders():
                db.mark_reminder_fired(reminder["id"])
                channels.send_to_owner(
                    f"reminder: {reminder['text']}",
                    idempotency_key=f"reminder:{reminder['id']}",
                )
                db.add_event(kind="reminder_fired", text=f"reminder fired: {reminder['text'][:120]}", data={"id": reminder["id"]})
            for routine in db.due_routines():
                try:
                    nxt = next_run(routine["schedule"], after=parse_iso(stamp) or now())
                except ValueError:
                    db.update_routine(routine["id"], enabled=False)
                    db.add_event(kind="routine_disabled", text=f"routine {routine['name']} has an invalid schedule")
                    continue
                db.update_routine(routine["id"], last_run_at=stamp, next_run_at=iso(nxt))
                channel, conv = channels.owner_target()
                run_id = db.create_run(
                    f"routine '{routine['name']}': {routine['prompt']}",
                    conversation_id=conv, channel=channel,
                )
                db.add_event(run_id, kind="routine_run", text=f"routine {routine['name']} queued run {run_id}",
                             data={"routine_id": routine["id"], "run_id": run_id})
        except Exception as exc:  # noqa: BLE001
            log.exception("scheduler error: %s", exc)
        stop_event.wait(0.5)
