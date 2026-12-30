#!/usr/bin/env python3
"""Local dashboard for the DM harness: read API, gated state writes, static UI."""

import ipaddress
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
def load_env():
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_env()

DB = Path(os.environ.get("HARNESS_DB") or (ROOT / "harness" / "harness.db"))
LOGS = Path(os.environ.get("HARNESS_LOG_DIR") or (ROOT / "harness" / "logs"))
STATIC = HERE / "static"
MEDIA = Path(os.environ.get("HARNESS_MEDIA_DIR") or (ROOT / "harness" / "media"))
PIDFILE = Path(os.environ.get("HARNESS_PID") or (LOGS / "harness.pid"))
EVENTS = LOGS / "events.jsonl"
HARNESS_LOG = LOGS / "harness.log"

sys.path.insert(0, str(ROOT / "harness"))

import persona as personas  # noqa: E402
import reply as replygen  # noqa: E402
import store  # noqa: E402
import triage  # noqa: E402

HOST = os.environ.get("DASHBOARD_HOST", "0.0.0.0")
PORT = int(os.environ.get("DASHBOARD_PORT", "8789"))
MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


ACTIVITY_SQL = """
select m.id, m.thread_id, m.thread_name, m.sender, m.text, m.ts, m.received_at, m.is_group,
       d.priority, d.reason, d.notify,
       r.text as reply_text, r.status as reply_status, r.sent_id,
       s.reason as skip_reason,
       n.sent_at as notified_at
from messages m
left join decisions d on d.message_id = m.id
left join replies r on r.incoming_id = m.id
left join reply_skips s on s.message_id = m.id
left join notifications n on n.message_id = m.id
order by m.ts desc, m.received_at desc
limit ?
"""


def iso(value):
    if not value:
        return None
    text = str(value).strip()
    if "T" not in text:
        text = text.replace(" ", "T", 1)
    if not re.search(r"(Z|[+-]\d\d:\d\d)$", text):
        text += "Z"
    return text


def friend_for(name):
    return store.lane_for_name(name)


PRESENCE_STATUSES = ("online", "idle", "dnd", "offline")
PRESENCE_ORDER = {status: index for index, status in enumerate(PRESENCE_STATUSES)}


def _presence_ts(value):
    if not value:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (TypeError, ValueError):
        return 0.0


def presence_stale_seconds():
    try:
        return max(10.0, float(os.environ.get("HARNESS_PRESENCE_STALE_SECONDS", "120")))
    except ValueError:
        return 120.0


def presence_data():
    try:
        snapshot = store.presence_snapshot()
    except sqlite3.Error:
        snapshot = {}
    if not isinstance(snapshot, dict):
        snapshot = {}
    try:
        channels = store.channel_recipients()
    except sqlite3.Error:
        channels = {}
    raw_items = snapshot.get("presences") if isinstance(snapshot.get("presences"), list) else []
    items = []
    by_id = {}
    for raw in raw_items:
        if not isinstance(raw, dict):
            continue
        pid = str(raw.get("id") or raw.get("user_id") or "").strip()
        status = str(raw.get("status") or "offline").strip().lower()
        if status not in PRESENCE_STATUSES:
            status = "offline"
        activities = raw.get("activities") if isinstance(raw.get("activities"), list) else []
        client_status = raw.get("client_status") if isinstance(raw.get("client_status"), dict) else {}
        name = str(
            raw.get("name") or raw.get("global_name") or raw.get("username") or pid or "unknown"
        ).strip()[:120]
        item = {
            "id": pid,
            "name": name,
            "username": str(raw.get("username") or "")[:80],
            "global_name": str(raw.get("global_name") or "")[:120],
            "nickname": str(raw.get("nickname") or "")[:120],
            "status": status,
            "activities": [str(activity)[:100] for activity in activities[:4] if activity],
            "client_status": {
                str(key)[:16]: str(value)[:16] for key, value in client_status.items()
            },
            "updated_at": iso(raw.get("updated_at")),
            "thread_id": str(raw.get("thread_id") or "").strip()[:120],
        }
        items.append(item)
        if pid and pid not in by_id:
            by_id[pid] = item
    for channel_key, ids in channels.items():
        if not isinstance(channel_key, str) or not isinstance(ids, list):
            continue
        for uid in ids:
            target = by_id.get(str(uid))
            if target:
                if not target.get("thread_id"):
                    target["thread_id"] = channel_key
                break
    collected_at = iso(snapshot.get("collected_at") or snapshot.get("updated_at"))
    age = None
    if collected_at:
        stamp = _presence_ts(collected_at)
        if stamp:
            age = max(0.0, time.time() - stamp)
    ok = bool(snapshot.get("ok"))
    status = "ok" if ok else ("error" if snapshot.get("error") else "unavailable")
    stale = (not ok) or age is None or age > presence_stale_seconds()
    counts = {status_key: 0 for status_key in PRESENCE_STATUSES}
    for item in items:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    for item in items:
        item["stale"] = bool(stale)
    items.sort(key=lambda item: (PRESENCE_ORDER.get(item["status"], 9), item["name"].lower()))
    return {
        "ok": ok,
        "status": status,
        "source": str(snapshot.get("source") or "")[:40],
        "error": str(snapshot.get("error") or "")[:200],
        "updated_at": iso(snapshot.get("updated_at") or snapshot.get("collected_at")),
        "collected_at": collected_at,
        "stale": bool(stale),
        "counts": counts,
        "items": items,
    }


def presence_summary(data=None):
    data = data if isinstance(data, dict) else presence_data()
    return {
        key: data.get(key)
        for key in ("ok", "status", "source", "error", "updated_at", "collected_at", "stale", "counts")
    }


def _presence_index(data):
    by_thread = {}
    by_name = {}
    for item in data.get("items") or []:
        thread_id = item.get("thread_id")
        if thread_id:
            by_thread[thread_id] = item
        for value in (
            item.get("name"),
            item.get("global_name"),
            item.get("username"),
            item.get("nickname"),
        ):
            key = str(value or "").strip().lower()
            if key and key not in by_name:
                by_name[key] = item
    return by_thread, by_name


def thread_presence(item):
    if not item:
        return None
    return {
        "status": item.get("status") or "offline",
        "activities": item.get("activities") or [],
        "updated_at": item.get("updated_at"),
        "stale": bool(item.get("stale")),
    }


def lane_public(row):
    if not row:
        return None
    return {
        "key": row["key"],
        "name": row["name"],
        "aliases": row.get("aliases") or "",
        "card": row.get("card") or "",
        "traits": row.get("traits") or "",
        "interests": row.get("interests") or "",
        "keywords": row.get("keywords") or "",
        "tone": row.get("tone") or "",
        "avoid": row.get("avoid") or "",
        "notes": row.get("notes") or "",
        "onboarded": bool(row.get("onboarded")),
    }


_TOUCH_AT = 0.0


def persona_public(row, include_samples=True):
    if not row:
        return None
    def load(value, fallback):
        try:
            return json.loads(value or "")
        except ValueError:
            return fallback
    item = {
        "key": row["key"],
        "name": row["name"],
        "kind": row.get("kind") or "friend",
        "source": row.get("source") or "manual",
        "source_ref": row.get("source_ref") or "",
        "card": row.get("card") or "",
        "traits": row.get("traits") or "",
        "interests": row.get("interests") or "",
        "keywords": row.get("keywords") or "",
        "tone": row.get("tone") or "",
        "avoid": row.get("avoid") or "",
        "notes": row.get("notes") or "",
        "stats": load(row.get("stats"), {}),
        "active": bool(row.get("active")),
        "onboarded": bool(row.get("onboarded")),
        "created_at": row.get("created_at"),
        "updated_at": row.get("updated_at"),
    }
    if include_samples:
        item["samples"] = load(row.get("samples"), [])
    return item


def advice_public(row):
    if not row:
        return None
    return {
        "id": row["id"],
        "lane": row.get("lane") or "",
        "thread_id": row.get("thread_id") or "",
        "text": row.get("text") or "",
        "source": row.get("source") or "manual",
        "created_at": iso(row.get("created_at")),
    }


def lane_for_thread(thread_id):
    with store.conn() as db:
        row = db.execute(
            "select max(thread_name) from thread_messages where thread_id = ?",
            (thread_id,),
        ).fetchone()
    return replygen.friend_for((row[0] if row else "") or "") or ""


def touch_dashboard(thread_id=None):
    global _TOUCH_AT
    if thread_id:
        store.set_hot(thread_id)
    now = time.time()
    if now - _TOUCH_AT < 30:
        return
    _TOUCH_AT = now
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        store.set_state("dashboard:thread", now_iso)
        store.set_state("dashboard:poll", now_iso)
    except sqlite3.Error:
        pass


def db():
    conn = sqlite3.connect(f"file:{quote(str(DB), safe='/')}?mode=ro", uri=True, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("pragma busy_timeout=5000")
    except sqlite3.Error:
        pass
    return conn


def _read_tail_lines(path, limit=4000, chunk_size=65536):
    lines = []
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        pos = handle.tell()
        buffer = b""
        while pos > 0 and len(lines) <= limit:
            step = min(chunk_size, pos)
            pos -= step
            handle.seek(pos)
            buffer = handle.read(step) + buffer
            split = buffer.split(b"\n")
            buffer = split[0]
            lines = split[1:] + lines
        if buffer:
            lines = [buffer] + lines
    decoded = [line.decode("utf-8", errors="replace") for line in lines if line]
    return decoded[-limit:]


def events(limit=4000):
    if not EVENTS.exists():
        return []
    rows = []
    for line in _read_tail_lines(EVENTS, limit=max(1, int(limit or 4000))):
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows[-limit:]


def backfill_skips():
    for event in events():
        if event.get("event") == "reply_skip" and event.get("message_id"):
            store.save_skip_if_missing(event["message_id"], "", event.get("reason", ""))


def reply_lanes():
    value = store.get_state("reply:lanes")
    if value is not None:
        return {part.strip() for part in value.split(",") if part.strip()}
    raw = os.environ.get("HARNESS_REPLY_LANES", "imnotthatsmart")
    return {part.strip() for part in raw.split(",") if part.strip()}


def is_harness_process(pid):
    try:
        result = subprocess.run(
            ["ps", "-p", str(pid), "-o", "command="],
            capture_output=True, text=True, timeout=2,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    if result.returncode != 0:
        return False
    command = (result.stdout or "").strip()
    return bool(re.search(r"(?:^|[\s/])harness/run\.py(?:\s|$)", command)
                or re.search(r"(?:^|[\s/])run\.py(?:\s|$)", command))


def pid_alive():
    try:
        pid = int(PIDFILE.read_text().strip())
    except (OSError, ValueError):
        return None, None
    try:
        os.kill(pid, 0)
    except OSError:
        return pid, False
    if not is_harness_process(pid):
        return pid, False
    try:
        started = datetime.fromtimestamp(PIDFILE.stat().st_mtime, tz=timezone.utc).isoformat()
    except OSError:
        started = None
    return pid, started


def count(conn, sql, args=()):
    return conn.execute(sql, args).fetchone()[0]


def status():
    if not DB.exists():
        return {
            "database": str(DB),
            "missing": True,
            "running": False,
            "paused": False,
            "presence": presence_summary(presence_data()),
            "counts": {},
        }
    conn = db()
    try:
        counts = {
            "messages": count(conn, "select count(*) from messages"),
            "important": count(conn, "select count(*) from decisions where priority = 'important'"),
            "casual": count(conn, "select count(*) from decisions where priority = 'casual'"),
            "sent": count(conn, "select count(*) from replies where status = 'sent'"),
            "errors": count(conn, "select count(*) from replies where status = 'error'"),
            "skipped": count(conn, "select count(*) from reply_skips"),
            "notified": count(conn, "select count(*) from notifications"),
        }
        last_message = conn.execute("select max(ts) from messages").fetchone()[0]
    finally:
        conn.close()

    pid, started_at = pid_alive()
    running = bool(pid and started_at)
    paused = store.get_state("control:paused") == "1"

    startup = None
    last_poll = None
    last_error_event = None
    for event in reversed(events()):
        if startup is None and event.get("event") == "startup":
            startup = event
        if last_poll is None and event.get("event") == "poll":
            if startup is None or not event.get("time") or event.get("time") >= startup.get("time", ""):
                last_poll = event
        if last_error_event is None and event.get("event") == "error":
            last_error_event = event
        if startup and last_poll and last_error_event:
            break

    heartbeat = None
    try:
        raw_heartbeat = store.get_state("harness:heartbeat")
    except sqlite3.Error:
        raw_heartbeat = None
    if raw_heartbeat:
        try:
            parsed = json.loads(raw_heartbeat)
            if isinstance(parsed, dict):
                heartbeat = parsed
        except (ValueError, TypeError):
            heartbeat = None

    if heartbeat is not None:
        last_error = heartbeat.get("last_error")
        last_error_at = heartbeat.get("last_error_at")
        error_streak = heartbeat.get("error_streak")
        browser_restarts = heartbeat.get("browser_restarts")
        source_state = heartbeat.get("source_state") or heartbeat.get("state")
        last_poll_ok_at = heartbeat.get("last_poll_ok_at")
    else:
        last_error = (last_error_event or {}).get("error")
        last_error_at = (last_error_event or {}).get("time")
        error_streak = None
        browser_restarts = None
        source_state = None
        last_poll_ok_at = (last_poll or {}).get("time")

    lanes_enabled = sorted(reply_lanes())
    presence = presence_data()
    return {
        "database": str(DB),
        "missing": False,
        "running": running,
        "pid": pid,
        "started_at": started_at,
        "paused": paused,
        "send": bool((startup or {}).get("send")),
        "reply_lanes": lanes_enabled,
        "proactive_dormant_hours": float(os.environ.get("HARNESS_PROACTIVE_DORMANT_HOURS", "6")),
        "proactive_standing_hours": float(os.environ.get("HARNESS_PROACTIVE_STANDING_HOURS", "6")),
        "platforms": (startup or {}).get("platforms") or [],
        "last_poll": (last_poll or {}).get("time"),
        "last_poll_ok_at": last_poll_ok_at,
        "heartbeat": heartbeat,
        "last_error": last_error,
        "last_error_at": last_error_at,
        "error_streak": error_streak,
        "browser_restarts": browser_restarts,
        "source_state": source_state,
        "last_message": iso(last_message),
        "persona": persona_public(store.active_persona(), include_samples=False),
        "presence": presence_summary(presence),
        "hyper": (
            store.thread_hyper(store.hyper_thread())
            if store.hyper_thread() else None
        ),
        "counts": counts,
    }


def activity(limit=4000):
    if not DB.exists():
        return []
    conn = db()
    try:
        rows = conn.execute(ACTIVITY_SQL, (limit,)).fetchall()
    finally:
        conn.close()
    items = []
    for row in rows:
        lane = friend_for(row["thread_name"])
        if row["is_group"]:
            bucket = "group"
        elif lane:
            bucket = lane
        else:
            bucket = "other"
        items.append({
            "id": row["id"],
            "thread_id": row["thread_id"],
            "thread": row["thread_name"] or "DM",
            "sender": row["sender"] or "",
            "text": row["text"] or "",
            "ts": iso(row["ts"]),
            "received_at": iso(row["received_at"]),
            "group": bool(row["is_group"]),
            "priority": row["priority"],
            "reason": row["reason"] or "",
            "notify": bool(row["notify"]),
            "reply": row["reply_text"],
            "reply_status": row["reply_status"],
            "sent_id": row["sent_id"],
            "skip": row["skip_reason"],
            "notified_at": iso(row["notified_at"]),
            "lane": lane,
            "bucket": bucket,
        })
    return items


def kind_of(item):
    if item["priority"] == "important":
        return "held"
    if item["reply_status"] == "error":
        return "error"
    if item["reply_status"] == "sent":
        return "replied"
    if item["skip"]:
        return "skipped"
    return "logged"


def filtered(items, query):
    lane = (query.get("lane") or [""])[0]
    kind = (query.get("kind") or [""])[0]
    text = (query.get("q") or [""])[0].strip().lower()
    out = []
    for item in items:
        if lane and item["bucket"] != lane:
            continue
        if kind and kind_of(item) != kind:
            continue
        if text:
            haystack = f"{item['thread']} {item['sender']} {item['text']} {item['reason']} {item['reply'] or ''}".lower()
            if text not in haystack:
                continue
        out.append(item)
    return out


def exceptions(items, limit=6):
    urgent = [item for item in items if kind_of(item) in ("held", "error")]
    urgent.sort(key=lambda item: item["ts"] or "", reverse=True)
    skipped = [item for item in items if kind_of(item) == "skipped"]
    skipped.sort(key=lambda item: item["ts"] or "", reverse=True)
    return urgent[:4] + skipped[:2]


def lanes(items):
    enabled = reply_lanes()
    out = []
    for item in store.lanes():
        key = item["key"]
        name = item["name"]
        rows = [row for row in items if row["bucket"] == key]
        out.append({
            "key": key,
            "name": name,
            "replies": key in enabled,
            "aliases": item.get("aliases") or "",
            "card": item.get("card") or "",
            "traits": item.get("traits") or "",
            "interests": item.get("interests") or "",
            "keywords": item.get("keywords") or "",
            "tone": item.get("tone") or "",
            "avoid": item.get("avoid") or "",
            "notes": item.get("notes") or "",
            "onboarded": bool(item.get("onboarded")),
            "count": len(rows),
            "sent": sum(1 for row in rows if row["reply_status"] == "sent"),
            "skipped": sum(1 for row in rows if row["skip"]),
            "held": sum(1 for row in rows if row["priority"] == "important"),
            "last": max((row["ts"] or "" for row in rows), default=None),
        })
    for key, name in (("group", "Group DMs"), ("other", "Other")):
        rows = [item for item in items if item["bucket"] == key]
        out.append({
            "key": key,
            "name": name,
            "replies": False,
            "count": len(rows),
            "sent": 0,
            "skipped": sum(1 for row in rows if row["skip"]),
            "held": sum(1 for row in rows if row["priority"] == "important"),
            "last": max((row["ts"] or "" for row in rows), default=None),
        })
    return out


def thread_name(thread_id, names):
    name = names.get(thread_id)
    if name:
        return name
    if thread_id.startswith("discord:export:"):
        return thread_id.rsplit(":", 1)[-1].replace("-", " ").title()
    return thread_id.split(":")[-1]


def episode_gap():
    return float(os.environ.get("HARNESS_THREAD_GAP", "90")) * 60


def epoch(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (ValueError, TypeError):
        return None


def build_episodes(conn, thread_id=None):
    query = "select * from thread_messages"
    args = []
    if thread_id:
        query += " where thread_id = ?"
        args.append(thread_id)
    query += " order by thread_id, ts asc"
    gap = episode_gap()
    episodes = []
    current = None
    last = None
    for row in conn.execute(query, args):
        ts = epoch(row["ts"])
        if ts is None:
            continue
        if current and row["thread_id"] == current["thread_id"] and last is not None and ts - last <= gap:
            current["rows"].append(row)
        else:
            if current:
                episodes.append(current)
            current = {"thread_id": row["thread_id"], "name": row["thread_name"] or "", "rows": [row]}
        last = ts
    if current:
        episodes.append(current)

    latest = {}
    for ep in episodes:
        rows = ep["rows"]
        ep["start"] = rows[0]["ts"]
        ep["end"] = rows[-1]["ts"]
        ep["episode_id"] = f"{ep['thread_id']}@{ep['start']}"
        ep["count"] = len(rows)
        ep["ai_count"] = sum(1 for row in rows if row["is_ai"])
        ai_ts = [row["ts"] for row in rows if row["is_ai"]]
        ep["last_ai_ts"] = ai_ts[-1] if ai_ts else None
        last_row = rows[-1]
        last_text = last_row["text"] or ""
        if not last_text.strip() and last_row["media"]:
            last_text = "[image]"
        ep["last_text"] = last_text
        ep["last_author"] = last_row["author"] or ""
        ep["last_ai"] = bool(last_row["is_ai"])
        latest[ep["thread_id"]] = ep["episode_id"]
    for ep in episodes:
        ep["current"] = latest[ep["thread_id"]] == ep["episode_id"]
    return episodes


def thread_summaries(limit=30):
    if not DB.exists():
        return []
    presence = presence_data()
    presence_by_thread, presence_by_name = _presence_index(presence)
    conn = db()
    try:
        episodes = build_episodes(conn)
        names = {
            row["thread_id"]: row["name"]
            for row in conn.execute(
                "select thread_id, max(thread_name) as name from messages group by thread_id"
            )
        }
        controls = {
            row["thread_id"]: {
                "paused": bool(row["paused"]),
                "ai": bool(row["ai"]),
                "hyper": bool(row["hyper"]),
                "hyper_turns": int(row["hyper_turns"] or 0),
                "hyper_max_turns": int(row["hyper_max_turns"] or 24),
                "hyper_max_minutes": int(row["hyper_max_minutes"] or 30),
            }
            for row in conn.execute(
                """select thread_id, paused, ai, hyper, hyper_turns,
                          hyper_max_turns, hyper_max_minutes
                   from thread_controls"""
            )
        }
        groups = {
            row["thread_id"]: bool(row["grp"])
            for row in conn.execute("select thread_id, max(is_group) as grp from messages group by thread_id")
        }
        totals = {
            row["thread_id"]: row["n"]
            for row in conn.execute("select thread_id, count(*) as n from thread_messages group by thread_id")
        }
    finally:
        conn.close()

    window = float(os.environ.get("HARNESS_THREAD_ACTIVE_MIN", "30")) * 60
    stale_hours = float(os.environ.get("HARNESS_THREAD_STALE_HOURS", "72"))
    now = datetime.now(timezone.utc).timestamp()
    episodes = [ep for ep in episodes if ep["current"]]
    items = []
    for ep in episodes:
        name = ep["name"] or names.get(ep["thread_id"]) or thread_name(ep["thread_id"], names)
        is_group = groups.get(ep["thread_id"], False) or "," in (name or "")
        lane = None if is_group else friend_for(name)
        bucket = "group" if is_group else (lane or "other")
        presence_item = presence_by_thread.get(ep["thread_id"])
        if not presence_item and not is_group and name:
            presence_item = presence_by_name.get(name.strip().lower())
        control = controls.get(ep["thread_id"]) or controls.get(ep["episode_id"], {})
        paused = control.get("paused", False)
        ai_on = control.get("ai", False)
        active = False
        if ep["last_ai_ts"] and not paused:
            ai_at = epoch(ep["last_ai_ts"])
            end_at = epoch(ep["end"])
            if ai_at and end_at:
                active = now - ai_at < window and now - end_at < window
        items.append({
            "thread_id": ep["thread_id"],
            "episode_id": ep["episode_id"],
            "start": iso(ep["start"]),
            "end": iso(ep["end"]),
            "name": name,
            "lane": lane,
            "bucket": bucket,
            "count": ep["count"],
            "total": totals.get(ep["thread_id"], ep["count"]),
            "ai_count": ep["ai_count"],
            "last_text": ep["last_text"][:140],
            "last_author": ep["last_author"],
            "last_ai": ep["last_ai"],
            "last_ts": iso(ep["end"]),
            "active": active,
            "paused": paused,
            "ai": ai_on,
            "hyper": bool(control.get("hyper", False)),
            "hyper_turns": control.get("hyper_turns", 0),
            "hyper_max_turns": control.get("hyper_max_turns", 24),
            "current": ep["current"],
            "stale": (now - (epoch(ep["end"]) or now)) > stale_hours * 3600,
            "presence": thread_presence(presence_item),
        })
    items.sort(key=lambda item: item["last_ts"] or "", reverse=True)
    if limit is None:
        return items
    return items[:limit]


def conversation(thread_id, start=None, at=None):
    if not DB.exists():
        return {"thread_id": thread_id, "messages": [], "paused": False, "ai": False}
    conn = db()
    try:
        episodes = build_episodes(conn, thread_id)
        if not episodes:
            return {"thread_id": thread_id, "messages": [], "paused": False, "ai": False}
        episode = episodes[-1]
        wanted = epoch(at) if at else (epoch(start) if start else None)
        if wanted:
            episode = next(
                (ep for ep in episodes if (epoch(ep["start"]) or 0) <= wanted <= (epoch(ep["end"]) or 0)),
                episodes[-1],
            )
        rows = episode["rows"]
        details = {}
        for row in conn.execute(
            """select m.id, d.priority, d.reason, r.text as reply, r.status as reply_status,
                      s.reason as skip
               from messages m
               left join decisions d on d.message_id = m.id
               left join replies r on r.incoming_id = m.id
               left join reply_skips s on s.message_id = m.id
               where m.thread_id = ?""",
            (thread_id,),
        ):
            details[row["id"].split(":", 1)[-1]] = row
        ai_seen = set()
        for row in conn.execute(
            "select sent_id from replies where thread_id = ? and status = 'sent'", (thread_id,)
        ):
            for part in (row[0] or "").split(","):
                part = part.strip()
                if part:
                    ai_seen.add(part)
        names = {
            row["thread_id"]: row["name"]
            for row in conn.execute(
                "select thread_id, max(thread_name) as name from messages where thread_id = ? group by thread_id",
                (thread_id,),
            )
        }
        group_row = conn.execute(
            "select max(is_group) from messages where thread_id = ?", (thread_id,)
        ).fetchone()
    finally:
        conn.close()

    name = episode["name"] or names.get(thread_id) or thread_name(thread_id, names)
    is_group = bool(group_row and group_row[0]) or "," in (name or "")
    lane = None if is_group else friend_for(name)
    bucket = "group" if is_group else (lane or "other")
    paused = store.thread_paused(thread_id) or store.thread_paused(episode["episode_id"])
    paused_source = store.paused_source(thread_id) or store.paused_source(episode["episode_id"])
    ai_on = store.thread_ai_enabled(thread_id) or store.thread_ai_enabled(episode["episode_id"])

    window = float(os.environ.get("HARNESS_THREAD_ACTIVE_MIN", "30")) * 60
    now = datetime.now(timezone.utc).timestamp()
    active = False
    if episode["last_ai_ts"] and not paused:
        ai_at = epoch(episode["last_ai_ts"])
        end_at = epoch(episode["end"])
        if ai_at and end_at:
            active = now - ai_at < window and now - end_at < window

    messages = []
    for row in rows:
        is_ai = bool(row["is_ai"]) or row["id"] in ai_seen
        detail = details.get(row["id"])
        try:
            media = json.loads(row["media"]) if row["media"] else {}
        except (ValueError, TypeError):
            media = {}
        messages.append({
            "id": row["id"],
            "who": "ai" if is_ai else ("me" if row["is_me"] else "them"),
            "author": row["author"] or ("You" if row["is_me"] else ""),
            "text": row["text"] or "",
            "ts": iso(row["ts"]),
            "is_ai": is_ai,
            "priority": detail["priority"] if detail else None,
            "reason": (detail["reason"] if detail else "") or "",
            "reply": detail["reply"] if detail else None,
            "reply_status": detail["reply_status"] if detail else None,
            "skip": detail["skip"] if detail else None,
            "media": media,
            "has_media": bool(media),
        })

    return {
        "thread_id": thread_id,
        "episode_id": episode["episode_id"],
        "name": name,
        "lane": lane,
        "bucket": bucket,
        "start": iso(episode["start"]),
        "end": iso(episode["end"]),
        "count": len(messages),
        "current": episode["current"],
        "paused": paused,
        "paused_source": paused_source,
        "ai": ai_on,
        "hyper": store.thread_hyper(thread_id),
        "active": active,
        "standing": standing_public(thread_id),
        "goal_context": store.goal_context(thread_id),
        "messages": messages,
    }


def proactive_public(row):
    if not row:
        return None
    return {
        "id": row["id"],
        "episode_id": row["episode_id"],
        "thread_id": row["thread_id"],
        "thread_name": row["thread_name"],
        "goal": row["goal"],
        "plan": row["plan"],
        "message": row["message"],
        "status": row["status"],
        "revision": row.get("revision") or 1,
        "advice": row.get("advice") or "",
        "steps": json.loads(row.get("steps") or "[]"),
        "step": int(row.get("step") or 0),
        "force_send": bool(row.get("force_send")),
        "created_at": iso(row["created_at"]),
        "updated_at": iso(row.get("updated_at")),
        "sent_at": iso(row["sent_at"]),
        "sent_id": row["sent_id"],
        "error": row["error"],
    }


def standing_public(thread_id):
    row = store.standing_goal(thread_id)
    if not row or row.get("status") == "cleared":
        return None
    with store.conn() as db:
        name = db.execute(
            "select max(thread_name) from thread_messages where thread_id = ?",
            (thread_id,),
        ).fetchone()[0]
    run = store.latest_proactive_for_goal(
        thread_id, row.get("goal") or "", after=row.get("updated_at")
    )
    return {
        "thread_id": row["thread_id"],
        "name": name or thread_name(thread_id, {}),
        "goal": row["goal"],
        "enabled": bool(row["enabled"]),
        "status": row.get("status") or "active",
        "done_at": iso(row.get("done_at")),
        "done_reason": row.get("done_reason") or "",
        "updated_at": iso(row["updated_at"]),
        "stage": (run or {}).get("status") or "",
        "stage_error": (run or {}).get("error") or "",
        "stage_message": (run or {}).get("message") or "",
        "stage_at": iso((run or {}).get("created_at")),
    }


def plan_proactive(thread_id, start, goal, force=False, advice="", regenerate_id=None):
    goal = " ".join((goal or "").split())[:300]
    if not goal:
        raise ValueError("Give it a goal.")
    conv = conversation(thread_id, start)
    if not conv.get("messages"):
        raise ValueError("No conversation to start from.")
    if not conv.get("current"):
        raise ValueError("Open the current conversation, not history.")
    if conv.get("bucket") == "group":
        raise ValueError("Group conversations are read-only.")
    if conv.get("paused"):
        raise ValueError("This conversation is stopped.")
    lane_on = conv.get("lane") in reply_lanes()
    if not (conv.get("ai") or lane_on):
        raise ValueError("Turn AI on for this conversation first.")

    existing = store.proactive_for(conv["episode_id"])
    if existing and not regenerate_id:
        if existing["status"] in ("draft", "queued"):
            if (existing.get("goal") or "") == goal:
                return proactive_public(existing)
            store.set_proactive_status(existing["id"], "cancelled", error="goal changed")
            existing = None
        if existing and existing["status"] == "sent" and not force:
            age = epoch(existing["created_at"])
            if age and datetime.now(timezone.utc).timestamp() - age < 7 * 86400:
                raise ValueError("This conversation already got a proactive opener this week.")

    last = conv["messages"][-1]
    last_age = epoch(last.get("ts"))
    dormant = float(os.environ.get("HARNESS_PROACTIVE_DORMANT_HOURS", "6")) * 3600
    if not force and last_age and datetime.now(timezone.utc).timestamp() - last_age < dormant:
        raise ValueError("The conversation is active. Let the normal reply path handle it.")

    friend = replygen.friend_for(conv.get("name")) or "generic"
    lane, examples, bursts = replygen.load(friend)
    display = replygen.display_for(friend) or conv.get("name") or "them"
    active = store.active_persona()
    cloned = bool(active and active.get("kind") != "self")
    context = "\n".join(
        f"{'them' if m.get('who') == 'them' else 'me'}: "
        f"{((m.get('text') or '') + (' [media]' if m.get('has_media') else '')).strip()[:300]}"
        for m in conv["messages"][-20:]
    )
    hours = (datetime.now(timezone.utc).timestamp() - last_age) / 3600 if last_age else 999
    link_block = ""
    if hours < 6:
        urls = replygen.link_urls(last)
        if urls:
            links = replygen.read_many(urls, limit=2)
            if any(link.get("ok") for link in links):
                link_block = "\n" + replygen.format_links(links) + "\n"
    advice_text = store.advice_block(conv.get("lane") or friend, thread_id)
    advice_block = (
        "Advice from past sessions. Follow it. Do not quote it back:\n"
        f"{advice_text}\n\n"
        if advice_text else ""
    )
    if advice:
        advice_block += f"Extra advice for this draft: {advice}\n\n"
    style_path = ROOT / "eval" / "style" / "proactive.md"
    proactive_style = style_path.read_text().strip() if style_path.exists() else ""
    if cloned:
        voice_name = active.get("name") or "this person"
        prompt = (
            f"You are writing the first message as {voice_name} in a Discord DM with {display}.\n"
            f"The goal for the whole conversation is: {goal}\n"
            "Never guess a person's gender or pronouns. Use names or they/them.\n"
            "You are writing ONLY the opening ping. The goal is not this message.\n"
            "A ping gets a reply. It does not invite anyone anywhere.\n\n"
            f"{personas.profile_block(active)}\n\n"
            f"{replygen.profile_block(friend)}\n\n"
            f"{advice_block}"
            f"The last message was {hours:.1f} hours ago.\n"
            f"Recent conversation, oldest first:\n{context}\n"
            f"{link_block}\n"
            "Return one JSON object and nothing else:\n"
            '{"plan":"the first step and the next step","steps":["first concrete move","second concrete move","final ask if they stay interested"],"message":"the opening ping"}\n\n'
            "FAIL CONDITIONS for message:\n"
            "- It contains a time, a place, or an invitation.\n"
            "- It contains a reason to meet, or any part of the goal.\n"
            "- It is longer than 6 words.\n"
            "- It continues an old topic after hours of silence.\n"
            "If the message fails, rewrite it before returning."
        )
    else:
        prompt = (
            f"You are writing the first message as Ahsan in a Discord DM with {display}.\n"
            f"The goal for the whole conversation is: {goal}\n"
            "Never guess a person's gender or pronouns. Use names or they/them.\n"
            "You are writing ONLY the opening ping. The goal is not this message.\n"
            "A ping gets a reply. It does not invite anyone anywhere.\n\n"
            f"{lane}\n\n"
            f"{replygen.profile_block(friend)}\n\n"
            f"{advice_block}"
            f"{proactive_style}\n\n"
            "Examples of Ahsan opening a conversation:\n"
            "wyd rn\nu around today\nyo u free later\nu busy today or nah\nwhat u on rn\n\n"
            f"The last message was {hours:.1f} hours ago.\n"
            f"Recent conversation, oldest first:\n{context}\n"
            f"{link_block}\n"
            "Return one JSON object and nothing else:\n"
            '{"plan":"the first step and the next step","steps":["first concrete move","second concrete move","final ask if they stay interested"],"message":"the opening ping"}\n\n'
            "FAIL CONDITIONS for message:\n"
            "- It contains a time, a place, or an invitation.\n"
            "- It contains a reason to meet, or any part of the goal.\n"
            "- It is longer than 6 words.\n"
            "- It continues an old topic after hours of silence.\n"
            "If the message fails, rewrite it before returning."
        )
    parts = [{"type": "text", "text": prompt}]
    if hours < 2:
        for url in replygen.image_urls(last):
            data = replygen.read_image_data(url)
            if data:
                parts.append({"type": "image_url", "image_url": {"url": data}})
    body = {
        "model": triage.MODEL,
        "messages": [
            {"role": "system", "content": "Return one JSON object and nothing else. The message must be a short ping, not an invitation."},
            {"role": "user", "content": parts if len(parts) > 1 else prompt},
        ],
        "temperature": 0.9,
        "max_tokens": 800,
    }
    def parse_object(text):
        try:
            value = json.loads(text)
            return value if isinstance(value, dict) else {}
        except ValueError:
            pass
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            try:
                value = json.loads(text[start:end + 1])
                return value if isinstance(value, dict) else {}
            except ValueError:
                pass
        return {}

    def parse_content(content):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (content or "").strip(), flags=re.S).strip()
        parsed = parse_object(raw)
        if isinstance(parsed.get("message"), str) and parsed["message"].strip().startswith("{"):
            inner = parse_object(parsed["message"])
            if inner:
                parsed = inner
        if not parsed:
            parsed = {"plan": "start a conversation", "message": raw}
        plan = " ".join((parsed.get("plan") or "start a conversation").split())[:200]
        raw_steps = parsed.get("steps") or []
        if isinstance(raw_steps, str):
            try:
                raw_steps = json.loads(raw_steps)
            except ValueError:
                raw_steps = [
                    line.strip("-*• ") for line in raw_steps.splitlines() if line.strip()
                ]
        if not isinstance(raw_steps, list):
            raw_steps = []
        steps = [
            " ".join(str(item).split())[:300]
            for item in raw_steps
            if str(item).strip()
        ][:6]
        message = " ".join((parsed.get("message") or "").split())[:500]
        if (
            message.startswith(("{", "[", '"'))
            or '"plan"' in message
            or '"message"' in message
            or len(message.split()) > 12
        ):
            message = ""
        return plan, steps, message

    data = {}
    content = ""
    try:
        data = triage.post(body)
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    except Exception as exc:  # noqa: BLE001
        print(f"plan model failed: {exc}")
    plan, steps, message = parse_content(content)
    if not message:
        retry_prompt = (
            prompt
            + "\n\nYour last response had no message. Return a non-empty message now. "
            "It must be a short ping under 6 words. JSON only."
        )
        retry_body = {
            "model": triage.MODEL,
            "messages": [
                {"role": "system", "content": "Return one JSON object and nothing else."},
                {"role": "user", "content": retry_prompt},
            ],
            "temperature": 0.85,
            "max_tokens": 600,
        }
        try:
            data = triage.post(retry_body)
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            plan, steps, message = parse_content(content)
        except Exception as exc:  # noqa: BLE001
            print(f"plan retry failed: {exc}")
    if not message:
        message = "u around"
        if not plan or plan == "start a conversation":
            plan = f"Ping them, then steer toward: {goal}"
        if not steps:
            steps = [
                "Send a short ping.",
                f"Steer the conversation toward: {goal}",
                "Stop once they answer.",
            ]
    if regenerate_id:
        row = store.update_proactive_draft(regenerate_id, plan, message, advice, steps)
        return proactive_public(row)
    store.save_proactive(
        conv["episode_id"], thread_id, conv.get("name") or "", goal, plan, message,
        advice=advice, steps=steps,
    )
    return proactive_public(store.proactive_for(conv["episode_id"]))


def notify(title, body):
    if sys.platform != "darwin":
        return
    clean = re.sub(r'["\n\r]+', " ", body or "").strip()[:180]
    script = f'display notification "{clean}" with title "{title}"'
    try:
        subprocess.run(
            ["osascript", "-e", script],
            timeout=6,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def standing_dormant_hours():
    return float(os.environ.get("HARNESS_PROACTIVE_STANDING_HOURS", "6"))


def standing_window():
    start = int(os.environ.get("HARNESS_PROACTIVE_HOURS_START", "9"))
    end = int(os.environ.get("HARNESS_PROACTIVE_HOURS_END", "23"))
    return start, end


def draft_standing(row):
    thread_id = row["thread_id"]
    if store.get_state("control:paused") == "1":
        return 0
    conn = db()
    try:
        episodes = build_episodes(conn, thread_id)
        if not episodes:
            return 0
        episode = episodes[-1]
        group = conn.execute(
            "select max(is_group) from messages where thread_id = ?", (thread_id,)
        ).fetchone()[0]
        pending = conn.execute(
            "select count(*) from proactive where status in ('draft','queued')"
        ).fetchone()[0]
        recent = conn.execute(
            """select id from proactive
               where thread_id = ?
                 and ((status in ('draft','queued','sent')
                       and created_at > datetime('now', '-7 days'))
                   or (status in ('cancelled','error')
                       and created_at > datetime('now', '-1 day')))
               limit 1""",
            (thread_id,),
        ).fetchone()
    finally:
        conn.close()

    name = episode["name"] or thread_name(thread_id, {})
    if group:
        return 0
    if pending >= 2 or recent:
        return 0
    lane = friend_for(name)
    if not (lane in reply_lanes() or store.thread_ai_enabled(episode["episode_id"])):
        return 0
    if store.thread_paused(thread_id) or store.thread_paused(episode["episode_id"]):
        return 0
    last_at = epoch(episode["end"])
    if not last_at:
        return 0
    if datetime.now(timezone.utc).timestamp() - last_at < standing_dormant_hours() * 3600:
        return 0
    item = plan_proactive(thread_id, iso(episode["start"]), row["goal"])
    notify("TemuBot: draft ready", f"{name}: {item['message']}")
    print(f"standing: drafted for {name}: {item['message']}")
    return 1


def watch_standing_goals():
    start, end = standing_window()
    if not (start <= datetime.now().hour < end):
        return 0
    made = 0
    for row in store.standing_goals(enabled_only=True, active_only=True):
        try:
            made += draft_standing(row)
        except ValueError as exc:
            print(f"standing: skip {row['thread_id']}: {exc}")
        except sqlite3.Error as exc:
            print(f"standing: db error {row['thread_id']}: {exc}")
        except Exception as exc:  # noqa: BLE001
            print(f"standing: failed {row['thread_id']}: {exc}")
    return made


def standing_loop():
    time.sleep(20)
    while True:
        try:
            made = watch_standing_goals()
            if made:
                print(f"standing: {made} draft(s) made")
        except Exception as exc:  # noqa: BLE001
            print(f"standing: watcher error: {exc}")
        time.sleep(300)


def analyze_lane(thread_id, name):
    rows = store.thread_messages_for(thread_id, 80) if thread_id else []
    messages = rows[-30:]
    label = (name or "this person").strip()[:80]
    existing = store.lane(store.lane_for_name(label) or "") or {}
    lines = []
    for row in messages:
        text = (row.get("text") or "").strip()
        if not text:
            continue
        who = "ahsan" if row.get("is_me") else "them"
        if row.get("is_ai"):
            who = "ahsan (ai)"
        lines.append(f"{who}: {text[:300]}")
    context = "\n".join(lines) or "(no conversation yet)"
    prompt = (
        f"Build a profile for Ahsan's text clone for one Discord DM lane.\n"
        f"Person: {label}\n"
        f"Existing style card: {(existing.get('card') or '')[:800]}\n"
        f"Existing interests: {existing.get('interests') or ''}\n\n"
        f"Conversation, oldest first:\n{context}\n\n"
        "Return one JSON object and nothing else:\n"
        '{"traits":["3-6 lowercase adjectives"],'
        '"interests":["3-8 topics"],'
        '"keywords":["5-12 words or phrases they use"],'
        '"tone":"one line",'
        '"avoid":"one line",'
        '"questions":["2-3 specific questions for Ahsan about this person"]}\n'
        "Rules: use only the conversation. Do not invent private facts. "
        "Tags are 1-3 words, lowercase. Questions should fill gaps in the profile."
    )
    body = {
        "model": triage.MODEL,
        "messages": [
            {"role": "system", "content": "Return one JSON object and nothing else."},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.4,
        "max_tokens": 2500,
    }
    data = triage.post(body)
    content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.S).strip()
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {}

    def tags(value):
        if not isinstance(value, list):
            return []
        out = []
        for item in value:
            text = " ".join(str(item).strip().lower().replace("-", " ").split())[:40]
            if text and text not in out:
                out.append(text)
        return out[:12]

    def line(value):
        if isinstance(value, list):
            value = ", ".join(str(item) for item in value)
        return " ".join(str(value or "").split())[:200]

    questions = [str(item).strip()[:200] for item in (parsed.get("questions") or []) if str(item).strip()][:4]

    return {
        "thread_id": thread_id,
        "name": label,
        "traits": tags(parsed.get("traits")),
        "interests": tags(parsed.get("interests")),
        "keywords": tags(parsed.get("keywords")),
        "tone": line(parsed.get("tone")),
        "avoid": line(parsed.get("avoid")),
        "questions": questions or [
            f"What do you usually talk about with {label}?",
            f"What should the AI avoid with {label}?",
        ],
        "messages": len(messages),
    }


def log_tail(lines=120):
    if not HARNESS_LOG.exists():
        return []
    with HARNESS_LOG.open("r", errors="replace") as handle:
        rows = handle.readlines()
    return [row.rstrip("\n") for row in rows[-max(1, min(lines, 500)):]]


def allowed_hostnames():
    names = set()
    for item in os.environ.get("DASHBOARD_ALLOWED_HOSTS", "").split(","):
        host = item.strip().lower()
        if not host:
            continue
        if host.startswith("["):
            end = host.find("]")
            host = host[1:end] if end != -1 else host
        elif host.count(":") == 1:
            host = host.rsplit(":", 1)[0]
        names.add(host)
    return names


def parse_host_header(value):
    host = (value or "").strip().lower()
    if not host:
        return None
    if host.startswith("["):
        end = host.find("]")
        if end == -1:
            return None
        literal = host[1:end]
        rest = host[end + 1:]
        if rest and not re.fullmatch(r":\d+", rest):
            return None
        return literal
    if host.count(":") == 1:
        name, port = host.rsplit(":", 1)
        if not port.isdigit():
            return None
        return name
    if host.count(":") > 1:
        return host
    return host


def host_allowed(value):
    if value is None or not str(value).strip():
        return True
    parsed = parse_host_header(value)
    if not parsed:
        return False
    literal = parsed.split("%", 1)[0]
    try:
        ipaddress.ip_address(literal)
        return True
    except ValueError:
        pass
    if parsed in ("localhost", "127.0.0.1", "::1"):
        return True
    return parsed in allowed_hostnames()


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(STATIC), **kwargs)

    def send_json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if not host_allowed(self.headers.get("Host")):
            self.send_json({"error": "host not allowed"}, 403)
            return
        if self.agent_path(parsed.path):
            self.proxy_agent("GET", parsed)
            return
        if parsed.path.startswith("/media/"):
            name = Path(unquote(parsed.path[len("/media/"):])).name
            path = MEDIA / name
            content_type = MEDIA_TYPES.get(path.suffix.lower())
            if not content_type or not path.is_file():
                self.send_error(404)
                return
            body = path.read_bytes()
            safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", name) or "image"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "max-age=86400")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
            self.send_header("Content-Disposition", f'inline; filename="{safe_name}"')
            self.end_headers()
            self.wfile.write(body)
            return
        if parsed.path.startswith("/api/"):
            query = parse_qs(parsed.query)
            try:
                if parsed.path == "/api/status":
                    self.send_json(status())
                elif parsed.path == "/api/presence":
                    self.send_json(presence_data())
                elif parsed.path == "/api/activity":
                    limit = int((query.get("limit") or ["400"])[0])
                    self.send_json({"items": filtered(activity(), query)[:max(1, min(limit, 1000))]})
                elif parsed.path == "/api/needs":
                    active_window = float(os.environ.get("HARNESS_REPLY_HANDS_OFF", "600"))
                    now_epoch = datetime.now(timezone.utc).timestamp()
                    human_ts = {}
                    items = []
                    for item in activity():
                        if not (
                            item["priority"] == "important"
                            and not item.get("reply")
                            and not item.get("reply_status")
                            and not item.get("skip")
                        ):
                            continue
                        thread_id = item.get("thread_id") or ""
                        if thread_id not in human_ts:
                            raw = store.latest_human_message_ts(thread_id)
                            human_ts[thread_id] = _presence_ts(raw) if raw else 0.0
                        human_at = human_ts[thread_id]
                        if human_at:
                            item_at = _presence_ts(item.get("ts"))
                            if item_at and human_at > item_at:
                                continue
                            if now_epoch - human_at < active_window:
                                continue
                        items.append(item)
                    self.send_json({"items": items})
                elif parsed.path == "/api/outbound":
                    raw_limit = (query.get("limit") or ["20"])[0]
                    try:
                        limit = max(1, min(int(raw_limit), 200))
                    except ValueError:
                        self.send_json({"error": "bad limit"}, 400)
                        return
                    self.send_json({"items": store.list_outbound(limit)})
                elif parsed.path == "/api/exceptions":
                    self.send_json({"items": exceptions(activity())})
                elif parsed.path == "/api/lanes":
                    self.send_json({"items": lanes(activity())})
                elif parsed.path == "/api/advice":
                    self.send_json({"items": [advice_public(row) for row in store.all_advice()]})
                elif parsed.path == "/api/personas":
                    items = [persona_public(row) for row in store.personas()]
                    active = next((item for item in items if item["active"]), None)
                    self.send_json({
                        "items": items,
                        "active": active,
                        "sources": personas.catalog(),
                    })
                elif parsed.path == "/api/threads":
                    self.send_json({"items": thread_summaries()})
                elif parsed.path.startswith("/api/thread/"):
                    tid = unquote(parsed.path[len("/api/thread/"):])
                    start = (query.get("start") or [None])[0]
                    at = (query.get("at") or [None])[0]
                    if (query.get("touch") or ["1"])[0] != "0":
                        touch_dashboard(tid)
                    data = conversation(tid, start, at)
                    if not data.get("messages"):
                        self.send_json({"error": "thread not found"}, 404)
                        return
                    self.send_json(data)
                elif parsed.path == "/api/proactive":
                    episode_id = (query.get("episode_id") or [""])[0]
                    self.send_json({"item": proactive_public(store.proactive_for(episode_id))})
                elif parsed.path == "/api/standing":
                    self.send_json({
                        "items": [
                            standing_public(row["thread_id"])
                            for row in store.standing_goals()
                            if row.get("status") != "cleared"
                        ]
                    })
                elif parsed.path == "/api/log":
                    lines = int((query.get("lines") or ["120"])[0])
                    self.send_json({"lines": log_tail(lines)})
                else:
                    self.send_json({"error": "not found"}, 404)
            except sqlite3.Error as exc:
                self.send_json({"error": f"database error: {exc}"}, 500)
            except (OSError, ValueError) as exc:
                self.send_json({"error": str(exc)}, 500)
            return
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def origin_ok(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        return not origin or not host or urlparse(origin).netloc.lower() == host.strip().lower()

    def json_content_type(self):
        raw = (self.headers.get("Content-Type") or "").split(";", 1)[0].strip().lower()
        return raw == "application/json"

    @staticmethod
    def agent_path(path):
        return path == "/api/agent" or path.startswith("/api/agent/")

    def read_json_object(self, limit=512000):
        try:
            length = max(0, min(int(self.headers.get("Content-Length") or 0), limit))
            raw = self.rfile.read(length) or b"{}"
            body = json.loads(raw)
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
            return raw, body
        except (ValueError, OSError):
            return None, None

    def send_raw_json(self, code, body, content_type="application/json; charset=utf-8", extra_headers=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for header_name, header_value in (extra_headers or {}).items():
            self.send_header(header_name, header_value)
        self.end_headers()
        self.wfile.write(body)

    def proxy_agent(self, method, parsed, body=None):
        base = os.environ.get("AGENT_URL", "http://127.0.0.1:8792").rstrip("/")
        target = base + parsed.path + (f"?{parsed.query}" if parsed.query else "")
        headers = {"Accept": "application/json"}
        if body is not None:
            headers["Content-Type"] = self.headers.get("Content-Type") or "application/json"
        authorization = self.headers.get("Authorization")
        if authorization is not None:
            headers["Authorization"] = authorization
        agent_token = self.headers.get("X-Dispatch-Agent-Token")
        if agent_token is not None:
            headers["X-Dispatch-Agent-Token"] = agent_token
        request = urllib.request.Request(target, data=body, headers=headers, method=method)
        timeout = float(os.environ.get("AGENT_TIMEOUT", "60"))
        content_type = "application/json; charset=utf-8"
        extra_headers = {}
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read()
                code = response.status
                content_type = response.headers.get("Content-Type") or content_type
                if content_type.lower().startswith("application/json"):
                    content_type = "application/json; charset=utf-8"
                for hdr in ("X-Content-Type-Options", "Content-Security-Policy"):
                    val = response.headers.get(hdr)
                    if val:
                        extra_headers[hdr] = val
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            finally:
                exc.close()
            code = exc.code
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            self.send_json({"error": "agent daemon unreachable"}, 502)
            return
        self.send_raw_json(code, payload, content_type=content_type, extra_headers=extra_headers)

    def handle_agent_write(self, method, parsed):
        if not self.origin_ok():
            self.send_json({"error": "origin mismatch"}, 403)
            return
        try:
            length = max(0, int(self.headers.get("Content-Length") or 0))
        except ValueError:
            length = 1
        has_body = method in ("POST", "PUT", "PATCH") or length > 0
        if has_body:
            if not self.json_content_type():
                self.send_json({"error": "content type must be application/json"}, 415)
                return
            limit = 20_000_000 if parsed.path == "/api/agent/message" else 512000
            raw, body = self.read_json_object(limit=limit)
            if body is None:
                self.send_json({"error": "bad json"}, 400)
                return
            self.proxy_agent(method, parsed, raw)
            return
        self.proxy_agent(method, parsed, None)

    def handle_agent_method(self, method):
        parsed = urlparse(self.path)
        if not host_allowed(self.headers.get("Host")):
            self.send_json({"error": "host not allowed"}, 403)
            return
        if not self.agent_path(parsed.path):
            self.send_json({"error": "not found"}, 404)
            return
        self.handle_agent_write(method, parsed)

    def do_PUT(self):
        self.handle_agent_method("PUT")

    def do_PATCH(self):
        self.handle_agent_method("PATCH")

    def do_DELETE(self):
        self.handle_agent_method("DELETE")

    def do_POST(self):
        parsed = urlparse(self.path)
        if not host_allowed(self.headers.get("Host")):
            self.send_json({"error": "host not allowed"}, 403)
            return
        if self.agent_path(parsed.path):
            self.handle_agent_write("POST", parsed)
            return
        if parsed.path not in ("/api/pause", "/api/thread", "/api/proactive/plan",
                               "/api/proactive/send", "/api/proactive/cancel",
                               "/api/standing", "/api/lane", "/api/lane/new",
                               "/api/lane/update", "/api/lane/analyze",
                               "/api/personas/scan", "/api/personas/draft",
                               "/api/personas/preview", "/api/personas/save",
                               "/api/personas/activate", "/api/personas/delete",
                               "/api/advice", "/api/advice/delete", "/api/hyper",
                               "/api/proactive/regenerate", "/api/threads/resume",
                               "/api/needs/handled", "/api/outbound", "/api/poll"):
            self.send_json({"error": "not found"}, 404)
            return
        if not self.origin_ok():
            self.send_json({"error": "origin mismatch"}, 403)
            return
        if not self.json_content_type():
            self.send_json({"error": "content type must be application/json"}, 415)
            return
        try:
            length = max(0, min(int(self.headers.get("Content-Length") or 0), 512000))
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("body must be a JSON object")
        except (ValueError, OSError):
            self.send_json({"error": "bad json"}, 400)
            return
        if parsed.path == "/api/poll":
            try:
                timeout = max(0.1, min(float(body.get("timeout", 20)), 30.0))
            except (TypeError, ValueError):
                timeout = 20.0
            wait = body.get("wait", True) is not False
            pid, started_at = pid_alive()
            running_now = bool(pid and started_at)
            paused_now = store.get_state("control:paused") == "1"
            requested = datetime.now(timezone.utc)
            requested_iso = requested.isoformat()
            requested_ts = requested.timestamp()
            try:
                store.set_state("dashboard:poll", requested_iso)
            except sqlite3.Error as exc:
                self.send_json({"error": f"database error: {exc}"}, 500)
                return
            polled = False
            heartbeat = {}
            if wait and running_now and not paused_now:
                deadline = time.time() + timeout
                while time.time() < deadline:
                    try:
                        raw_heartbeat = store.get_state("harness:heartbeat")
                        if store.get_state("control:paused") == "1":
                            paused_now = True
                            break
                    except sqlite3.Error:
                        raw_heartbeat = None
                    heartbeat = {}
                    if raw_heartbeat:
                        try:
                            parsed_heartbeat = json.loads(raw_heartbeat)
                            if isinstance(parsed_heartbeat, dict):
                                heartbeat = parsed_heartbeat
                        except (TypeError, ValueError):
                            heartbeat = {}
                    last_ts = epoch(heartbeat.get("last_poll_ok_at"))
                    if last_ts is not None and last_ts >= requested_ts:
                        polled = True
                        break
                    time.sleep(0.15)
                if not polled:
                    try:
                        if store.get_state("dashboard:poll") == requested_iso:
                            store.set_state("dashboard:poll", "")
                    except sqlite3.Error:
                        pass
            self.send_json({
                "ok": True,
                "requested_at": requested_iso,
                "polled": polled,
                "waited": bool(wait and running_now and not paused_now),
                "running": running_now,
                "paused": paused_now,
                "last_poll_ok_at": heartbeat.get("last_poll_ok_at") if heartbeat else None,
            })
            return
        if parsed.path == "/api/personas/scan":
            try:
                bundle = personas.collect(
                    str(body.get("source") or "text"),
                    str(body.get("ref") or ""),
                    str(body.get("text") or ""),
                )
                measured = personas.stats(bundle["messages"])
                picked = personas.samples(bundle["messages"], 24)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({
                "name": str(body.get("name") or "").strip() or bundle["suggested_name"],
                "source": bundle["source"],
                "ref": bundle["ref"],
                "lane": bundle["lane"],
                "messages": measured["messages"],
                "stats": measured,
                "samples": picked,
            })
            return
        if parsed.path == "/api/personas/draft":
            try:
                bundle = personas.collect(
                    str(body.get("source") or "text"),
                    str(body.get("ref") or ""),
                    str(body.get("text") or ""),
                )
                name = str(body.get("name") or "").strip() or bundle["suggested_name"]
                result = personas.draft(name, bundle["messages"])
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": f"draft failed: {exc}"}, 502)
                return
            self.send_json({
                "name": name,
                "source": bundle["source"],
                "ref": bundle["ref"],
                **result,
            })
            return
        if parsed.path == "/api/personas/preview":
            key = str(body.get("key") or "").strip().lower()
            row = store.persona(key) if key else None
            if key and not row:
                self.send_json({"error": "unknown persona"}, 400)
                return
            if not row:
                row = {
                    "key": "draft",
                    "name": str(body.get("name") or "this person").strip()[:80],
                    "kind": "friend",
                    "card": str(body.get("card") or ""),
                    "traits": str(body.get("traits") or ""),
                    "interests": str(body.get("interests") or ""),
                    "keywords": str(body.get("keywords") or ""),
                    "tone": str(body.get("tone") or ""),
                    "avoid": str(body.get("avoid") or ""),
                    "notes": str(body.get("notes") or ""),
                    "stats": json.dumps(body.get("stats") or {}),
                    "samples": json.dumps(body.get("samples") or []),
                }
            text = str(body.get("message") or "").strip()
            if not text:
                self.send_json({"error": "write something for them to reply to"}, 400)
                return
            recipient = str(body.get("recipient") or "someone").strip()[:80] or "someone"
            sample = {
                "thread_name": recipient,
                "text": text[:1500],
                "recent": json.dumps([{"who": "them", "text": text[:1500]}]),
            }
            try:
                lines = replygen.generate(sample, voice=row)
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": f"preview failed: {exc}"}, 502)
                return
            self.send_json({"lines": lines, "name": row.get("name")})
            return
        if parsed.path == "/api/personas/save":
            name = str(body.get("name") or "").strip()
            if not name:
                self.send_json({"error": "name required"}, 400)
                return
            key = str(body.get("key") or "").strip().lower()
            if key == "ahsan":
                self.send_json({"error": "the default voice cannot be replaced"}, 400)
                return
            fields = {
                "name": name,
                "card": str(body.get("card") or ""),
                "traits": str(body.get("traits") or ""),
                "interests": str(body.get("interests") or ""),
                "keywords": str(body.get("keywords") or ""),
                "tone": str(body.get("tone") or ""),
                "avoid": str(body.get("avoid") or ""),
                "onboarded": True,
            }
            if "notes" in body:
                fields["notes"] = str(body.get("notes") or "")
            if body.get("source"):
                fields["source"] = str(body["source"])
            if body.get("ref") or body.get("source_ref"):
                fields["source_ref"] = str(body.get("ref") or body.get("source_ref"))
            if "stats" in body:
                fields["stats"] = body.get("stats") or {}
            if "samples" in body:
                fields["samples"] = body.get("samples") or []
            try:
                existing = store.persona(key) if key else None
                if existing:
                    if existing["kind"] == "self":
                        self.send_json({"error": "the default voice cannot be replaced"}, 400)
                        return
                    row = store.update_persona(existing["key"], fields)
                else:
                    row = store.add_persona(
                        key, name, card=fields["card"],
                        source=fields.get("source", "manual"),
                        source_ref=fields.get("source_ref", ""), traits=fields["traits"],
                        interests=fields["interests"], keywords=fields["keywords"],
                        tone=fields["tone"], avoid=fields["avoid"],
                        notes=fields.get("notes", ""), stats=fields.get("stats", {}),
                        samples=fields.get("samples", []), onboarded=1,
                    )
                if body.get("activate"):
                    row = store.set_active_persona(row["key"])
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            items = [persona_public(item) for item in store.personas()]
            self.send_json({
                "item": persona_public(row),
                "items": items,
                "active": next((item for item in items if item["active"]), None),
            })
            return
        if parsed.path == "/api/personas/activate":
            try:
                row = store.set_active_persona(str(body.get("key") or ""))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            items = [persona_public(item) for item in store.personas()]
            self.send_json({
                "item": persona_public(row),
                "items": items,
                "active": next((item for item in items if item["active"]), None),
            })
            return
        if parsed.path == "/api/personas/delete":
            try:
                store.delete_persona(str(body.get("key") or ""))
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            items = [persona_public(item) for item in store.personas()]
            self.send_json({
                "items": items,
                "active": next((item for item in items if item["active"]), None),
            })
            return
        if parsed.path == "/api/needs/handled":
            message_id = str(body.get("message_id") or "").strip()
            row = store.message_by_id(message_id)
            if not row:
                self.send_json({"error": "message not found"}, 404)
                return
            store.save_skip(message_id, row.get("thread_id") or "", "handled")
            self.send_json({"ok": True, "message_id": message_id})
            return
        if parsed.path == "/api/outbound":
            thread_id = body.get("thread_id")
            message = body.get("message")
            approval_id = body.get("approval_id")
            force = body.get("force", False)
            idempotency_key = body.get("idempotency_key", "")
            thread_name = body.get("thread_name", "")
            if not isinstance(thread_id, str) or not thread_id.strip():
                self.send_json({"error": "thread_id required"}, 400)
                return
            if not isinstance(message, str) or not message.strip():
                self.send_json({"error": "message required"}, 400)
                return
            if len(message) > 2000:
                self.send_json({"error": "message too long"}, 400)
                return
            if not isinstance(approval_id, str) or not approval_id.strip():
                self.send_json({"error": "approval_id required"}, 400)
                return
            if not isinstance(force, bool):
                self.send_json({"error": "force must be true or false"}, 400)
                return
            if not isinstance(idempotency_key, str):
                self.send_json({"error": "idempotency_key must be text"}, 400)
                return
            if not isinstance(thread_name, str):
                self.send_json({"error": "thread_name must be text"}, 400)
                return
            idem = idempotency_key.strip()
            if idem:
                existing = store.get_outbound_by_key(idem)
                if existing:
                    self.send_json({"item": existing})
                    return
            thread_id = thread_id.strip()
            thread_name = store.thread_name_for(thread_id)
            if not thread_name:
                self.send_json({"error": "unknown thread"}, 400)
                return
            approval_ok, approval_reason = store.verify_agent_approval(
                approval_id.strip(), thread_id, message
            )
            if not approval_ok:
                self.send_json({"error": f"approval invalid: {approval_reason}"}, 403)
                return
            try:
                item = store.enqueue_outbound(
                    thread_id,
                    message,
                    approval_id,
                    force=force,
                    idempotency_key=idempotency_key,
                    thread_name=thread_name,
                )
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            try:
                store.set_state("dashboard:poll", datetime.now(timezone.utc).isoformat())
            except sqlite3.Error:
                pass
            self.send_json({"item": item})
            return
        if parsed.path == "/api/threads/resume":
            lane = str(body.get("lane") or "").strip()
            cleared = 0
            for item in thread_summaries(limit=None):
                if item.get("bucket") == "group" or not item.get("paused"):
                    continue
                if lane and item.get("bucket") != lane:
                    continue
                store.set_thread_paused(item["thread_id"], False)
                cleared += 1
            self.send_json({"cleared": cleared, "items": thread_summaries()})
            return
        if parsed.path == "/api/advice":
            text = str(body.get("text") or "").strip()
            lane = str(body.get("lane") or "").strip().lower()
            thread_id = str(body.get("thread_id") or "").strip()
            if not lane and thread_id:
                lane = lane_for_thread(thread_id)
            try:
                row = store.add_advice(
                    text, lane, thread_id, str(body.get("source") or "manual")
                )
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({
                "item": advice_public(row),
                "items": [advice_public(item) for item in store.all_advice()],
            })
            return
        if parsed.path == "/api/advice/delete":
            advice_id = body.get("id")
            if not isinstance(advice_id, int):
                self.send_json({"error": "id required"}, 400)
                return
            store.delete_advice(advice_id)
            self.send_json({"items": [advice_public(item) for item in store.all_advice()]})
            return
        if parsed.path == "/api/hyper":
            thread_id = str(body.get("thread_id") or "").strip()
            if not thread_id:
                self.send_json({"error": "thread_id required"}, 400)
                return
            if not isinstance(body.get("enabled"), bool):
                self.send_json({"error": "enabled must be true or false"}, 400)
                return
            conv = conversation(thread_id)
            if not conv.get("messages"):
                self.send_json({"error": "unknown conversation"}, 400)
                return
            if conv.get("bucket") == "group":
                self.send_json({"error": "group conversations are read-only"}, 400)
                return
            if body["enabled"]:
                if not conv.get("current"):
                    self.send_json({"error": "open the current conversation"}, 400)
                    return
                if conv.get("paused"):
                    self.send_json({"error": "resume this chat before starting hyper"}, 400)
                    return
            try:
                hyper = store.set_thread_hyper(
                    thread_id,
                    body["enabled"],
                    body.get("max_turns") or 24,
                    body.get("max_minutes") or 30,
                    body.get("max_followups", 6),
                    body.get("followup_seconds", 60),
                )
            except (TypeError, ValueError) as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            if body["enabled"]:
                store.set_state("control:paused", "0")
                store.set_hot(thread_id)
            self.send_json({"thread_id": thread_id, "hyper": hyper})
            return
        if parsed.path == "/api/proactive/regenerate":
            row_id = body.get("id")
            if not isinstance(row_id, int):
                self.send_json({"error": "id required"}, 400)
                return
            row = store.proactive_by_id(row_id)
            if not row:
                self.send_json({"error": "not found"}, 404)
                return
            if row["status"] != "draft":
                self.send_json({"error": "only a draft can be regenerated"}, 400)
                return
            advice = str(body.get("advice") or "").strip()
            remember = bool(body.get("remember"))
            if advice and remember:
                store.add_advice(
                    advice, lane_for_thread(row["thread_id"]), row["thread_id"],
                    "regenerate",
                )
            start = ""
            if "@" in (row.get("episode_id") or ""):
                start = row["episode_id"].split("@", 1)[1]
            try:
                item = plan_proactive(
                    row["thread_id"], start, row["goal"],
                    force=True, advice=advice, regenerate_id=row_id,
                )
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": f"regenerate failed: {exc}"}, 502)
                return
            self.send_json({
                "item": item,
                "advice": [advice_public(a) for a in store.all_advice()],
            })
            return
        if parsed.path == "/api/lane/new":
            try:
                row = store.add_lane(
                    str(body.get("key") or ""),
                    str(body.get("name") or ""),
                    str(body.get("aliases") or ""),
                    str(body.get("card") or ""),
                    str(body.get("traits") or ""),
                    str(body.get("interests") or ""),
                    str(body.get("keywords") or ""),
                    str(body.get("tone") or ""),
                    str(body.get("avoid") or ""),
                    str(body.get("notes") or ""),
                )
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({
                "item": lane_public(row),
                "reply_lanes": sorted(reply_lanes()),
            })
            return
        if parsed.path == "/api/lane/update":
            key = str(body.get("lane") or "").strip().lower()
            try:
                row = store.update_lane(key, body)
            except ValueError as exc:
                self.send_json({"error": str(exc)}, 400)
                return
            self.send_json({"item": lane_public(row)})
            return
        if parsed.path == "/api/lane/analyze":
            try:
                result = analyze_lane(
                    str(body.get("thread_id") or ""),
                    str(body.get("name") or ""),
                )
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": f"scan failed: {exc}"}, 502)
                return
            self.send_json(result)
            return
        if parsed.path == "/api/lane":
            lane = str(body.get("lane") or "").strip().lower()
            if not store.lane(lane):
                self.send_json({"error": "unknown lane"}, 400)
                return
            if not isinstance(body.get("enabled"), bool):
                self.send_json({"error": "enabled must be true or false"}, 400)
                return
            current = reply_lanes()
            if body["enabled"]:
                current.add(lane)
            else:
                current.discard(lane)
            store.set_state("reply:lanes", ",".join(sorted(current)))
            stopped = None
            if not body["enabled"]:
                stopped = store.stop_hyper_for_lane(lane)
            self.send_json({
                "lane": lane,
                "enabled": body["enabled"],
                "reply_lanes": sorted(current),
                "hyper_stopped": stopped,
            })
            return
        if parsed.path == "/api/standing":
            thread_id = body.get("thread_id")
            if not isinstance(thread_id, str) or not thread_id:
                self.send_json({"error": "thread_id required"}, 400)
                return
            if body.get("delete"):
                if store.standing_goal(thread_id):
                    store.clear_standing_goal(thread_id)
                else:
                    store.complete_goal(thread_id, "manual")
                self.send_json({"item": None})
                return
            if body.get("done"):
                if store.complete_goal(thread_id, "manual"):
                    goal = store.standing_goal(thread_id) or {}
                    notify("Goal complete", f"{goal.get('goal') or thread_id} · marked done")
                self.send_json({"item": standing_public(thread_id)})
                return
            if "goal" in body:
                try:
                    store.save_standing_goal(thread_id, str(body.get("goal") or ""), True)
                except ValueError as exc:
                    self.send_json({"error": str(exc)}, 400)
                    return
            elif "enabled" in body:
                if not isinstance(body["enabled"], bool):
                    self.send_json({"error": "enabled must be true or false"}, 400)
                    return
                store.set_standing_enabled(thread_id, body["enabled"])
            else:
                self.send_json({"error": "goal or enabled required"}, 400)
                return
            self.send_json({"item": standing_public(thread_id)})
            return
        if parsed.path == "/api/proactive/plan":
            thread_id = str(body.get("thread_id") or "")
            start = str(body.get("start") or "")
            goal = str(body.get("goal") or "")
            advice = str(body.get("advice") or "").strip()
            watch = str(body.get("mode") or "once") == "watch"
            force = bool(body.get("force"))
            queue = bool(body.get("queue"))
            force_send = bool(body.get("force_send"))
            try:
                if watch and thread_id and goal.strip():
                    store.save_standing_goal(thread_id, goal, True)
                if advice and thread_id:
                    lane_key = lane_for_thread(thread_id)
                    existing_advice = {
                        row["text"].strip().lower()
                        for row in store.advice_for(lane_key, thread_id)
                    }
                    if advice.lower() not in existing_advice:
                        store.add_advice(advice, lane_key, thread_id, "goal")
                item = plan_proactive(thread_id, start, goal, force=force, advice=advice)
                if queue and item and item.get("status") == "draft":
                    store.set_proactive_status(item["id"], "queued")
                    if force_send:
                        store.set_proactive_force(item["id"], True)
                    item = proactive_public(store.proactive_by_id(item["id"]))
            except ValueError as exc:
                if watch and store.standing_goal(thread_id):
                    self.send_json({
                        "item": None,
                        "standing": standing_public(thread_id),
                        "note": f"goal saved, opener not started: {exc}",
                    })
                    return
                self.send_json({"error": str(exc)}, 400)
                return
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": f"planning failed: {exc}"}, 502)
                return
            self.send_json({"item": item, "standing": standing_public(thread_id)})
            return
        if parsed.path in ("/api/proactive/send", "/api/proactive/cancel"):
            row_id = body.get("id")
            if not isinstance(row_id, int):
                self.send_json({"error": "id required"}, 400)
                return
            row = None
            with store.conn() as db:
                row = db.execute("select * from proactive where id = ?", (row_id,)).fetchone()
            if not row:
                self.send_json({"error": "not found"}, 404)
                return
            if parsed.path == "/api/proactive/send":
                if row["status"] == "queued":
                    store.set_proactive_force(row_id, True)
                    self.send_json({"item": proactive_public(store.proactive_by_id(row_id))})
                    return
                if row["status"] != "draft":
                    self.send_json({"error": "already queued or sent"}, 400)
                    return
                force = bool(body.get("force"))
                quiet_min = float(os.environ.get("HARNESS_PROACTIVE_MIN_QUIET_MIN", "60"))
                latest = store.latest_thread_message(row["thread_id"])
                age = None
                if latest:
                    age = time.time() - (epoch(latest.get("ts")) or 0)
                if age is not None and age < quiet_min * 60 and not force:
                    self.send_json({
                        "error": f"thread active {max(1, round(age / 60))}m ago",
                        "needs_force": True,
                        "last_age_minutes": max(1, round(age / 60)),
                        "quiet_minutes": int(quiet_min),
                    }, 409)
                    return
                store.set_proactive_force(row_id, force)
                store.set_proactive_status(row_id, "queued")
            else:
                if row["status"] not in ("draft", "queued"):
                    self.send_json({"error": "cannot discard this one"}, 400)
                    return
                store.set_proactive_status(row_id, "cancelled")
            self.send_json({"item": proactive_public(store.proactive_for(row["episode_id"]))})
            return
        if parsed.path == "/api/thread":
            thread_id = body.get("thread_id")
            if not isinstance(thread_id, str) or not thread_id:
                self.send_json({"error": "thread_id required"}, 400)
                return
            changed = False
            forced = None
            if "paused" in body:
                if not isinstance(body["paused"], bool):
                    self.send_json({"error": "paused must be true or false"}, 400)
                    return
                store.set_thread_paused(thread_id, body["paused"])
                if body["paused"]:
                    store.stop_hyper(thread_id, "paused")
                else:
                    store.clear_episode_controls(thread_id)
                    store.set_thread_ai(thread_id, True)
                    store.set_state("control:paused", "0")
                    forced = store.queue_forced_reply(thread_id)
                    store.set_hot(thread_id)
                changed = True
            if "ai" in body:
                if not isinstance(body["ai"], bool):
                    self.send_json({"error": "ai must be true or false"}, 400)
                    return
                store.set_thread_ai(thread_id, body["ai"])
                if body["ai"]:
                    store.clear_episode_controls(thread_id)
                    store.set_state("control:paused", "0")
                    forced = store.queue_forced_reply(thread_id)
                    store.set_hot(thread_id)
                else:
                    store.stop_hyper(thread_id, "ai off")
                changed = True
            if not changed:
                self.send_json({"error": "paused or ai required"}, 400)
                return
            self.send_json({
                "thread_id": thread_id,
                "paused": store.thread_paused(thread_id),
                "ai": store.thread_ai_enabled(thread_id),
                "forced": forced,
            })
            return
        if not isinstance(body.get("paused"), bool):
            self.send_json({"error": "paused must be true or false"}, 400)
            return
        store.set_state("control:paused", "1" if body["paused"] else "0")
        self.send_json(status())

    def end_headers(self):
        if not self.path.startswith("/api/") and not self.path.startswith("/media/"):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))


def main():
    if not DB.exists():
        print(f"database not found: {DB}")
        print("start the harness first: harness/.venv/bin/python harness/run.py")
        return 1
    store.init()
    try:
        backfill_skips()
        store.sync_incoming()
        store.mark_all_ai()
        store.backfill_context()
        store.dedupe_context()
        store.merge_export_threads()
        store.backfill_ai_replies()
    except sqlite3.Error as exc:
        print(f"backfill failed: {exc}")
    threading.Thread(target=standing_loop, name="standing", daemon=True).start()
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    local = "localhost" if HOST in ("0.0.0.0", "::") else HOST
    print(f"dashboard: http://{local}:{PORT}")
    if HOST in ("0.0.0.0", "::"):
        try:
            print(f"lan:       http://{socket.gethostbyname(socket.gethostname())}:{PORT}")
        except OSError:
            pass
    print(f"database:  {DB}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
