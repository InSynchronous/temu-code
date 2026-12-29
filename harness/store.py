#!/usr/bin/env python3
"""SQLite store for the message triage harness."""

import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB = Path(os.environ.get("HARNESS_DB") or (Path(__file__).resolve().parent / "harness.db"))
SCHEMA_VERSION = 3
_WAL_READY = set()


@contextmanager
def conn():
    db = sqlite3.connect(DB, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("pragma busy_timeout=5000")
    key = str(DB)
    if key not in _WAL_READY:
        try:
            mode = db.execute("pragma journal_mode").fetchone()[0]
            if str(mode).lower() != "wal":
                db.execute("pragma journal_mode=wal").fetchone()
            _WAL_READY.add(key)
        except sqlite3.Error:
            # Read-only files or a concurrent writer can reject the switch.
            pass
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init():
    with conn() as db:
        db.executescript(
            """
            create table if not exists messages (
              id text primary key,
              platform text not null,
              thread_id text not null,
              thread_name text,
              sender text,
              sender_id text,
              text text,
              ts text,
              is_group integer not null default 0,
              recent text,
              received_at text default current_timestamp
            );
            create table if not exists decisions (
              message_id text primary key,
              priority text not null,
              notify integer not null default 0,
              leave_unread integer not null default 0,
              reason text,
              draft text,
              confidence real,
              model text,
              created_at text default current_timestamp
            );
            create table if not exists notifications (
              message_id text primary key,
              sent_at text default current_timestamp,
              title text,
              body text
            );
            create index if not exists idx_messages_received on messages(received_at);
            create table if not exists state (
              key text primary key,
              value text,
              updated_at text default current_timestamp
            );
            create table if not exists replies (
              incoming_id text primary key,
              thread_id text,
              text text,
              status text,
              sent_id text,
              created_at text default current_timestamp
            );
            create table if not exists reply_skips (
              message_id text primary key,
              thread_id text,
              reason text,
              created_at text default current_timestamp
            );
            create table if not exists thread_messages (
              id text primary key,
              thread_id text not null,
              author_id text,
              author text,
              text text,
              ts text,
              is_me integer not null default 0,
              is_ai integer not null default 0,
              created_at text default current_timestamp
            );
            create index if not exists idx_thread_messages_thread
              on thread_messages(thread_id, ts);
            create table if not exists thread_controls (
              thread_id text primary key,
              paused integer not null default 0,
              ai integer not null default 0,
              source text not null default 'manual',
              hyper integer not null default 0,
              hyper_turns integer not null default 0,
              hyper_max_turns integer not null default 24,
              hyper_max_minutes integer not null default 30,
              hyper_followups integer not null default 0,
              hyper_max_followups integer not null default 2,
              hyper_followup_seconds integer not null default 75,
              hyper_last_ai_at text,
              hyper_started_at text,
              updated_at text default current_timestamp
            );
            create table if not exists proactive (
              id integer primary key autoincrement,
              episode_id text not null,
              thread_id text not null,
              thread_name text,
              goal text not null,
              plan text,
              message text,
              status text not null default 'draft',
              revision integer not null default 1,
              advice text not null default '',
              steps text not null default '[]',
              step integer not null default 0,
              force_send integer not null default 0,
              created_at text default current_timestamp,
              updated_at text default current_timestamp,
              sent_at text,
              sent_id text,
              error text
            );
            create table if not exists forced_replies (
              thread_id text primary key,
              message_id text not null,
              created_at text default current_timestamp
            );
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
            create table if not exists advice (
              id integer primary key autoincrement,
              lane text not null default '',
              thread_id text not null default '',
              text text not null,
              source text not null default 'manual',
              active integer not null default 1,
              created_at text default current_timestamp
            );
            create index if not exists idx_advice_lane on advice(lane, active);
            create index if not exists idx_proactive_episode on proactive(episode_id, created_at);
            create table if not exists standing_goals (
              thread_id text primary key,
              goal text not null,
              enabled integer not null default 1,
              created_at text default current_timestamp,
              updated_at text default current_timestamp
            );
            create table if not exists lanes (
              key text primary key,
              name text not null,
              aliases text not null default '',
              card text not null default '',
              position integer not null default 100,
              created_at text default current_timestamp
            );
            create table if not exists personas (
              key text primary key,
              name text not null,
              kind text not null default 'friend',
              source text not null default 'manual',
              source_ref text not null default '',
              card text not null default '',
              traits text not null default '',
              interests text not null default '',
              keywords text not null default '',
              tone text not null default '',
              avoid text not null default '',
              notes text not null default '',
              stats text not null default '{}',
              samples text not null default '[]',
              active integer not null default 0,
              onboarded integer not null default 0,
              created_at text default current_timestamp,
              updated_at text default current_timestamp
            );
            """
        )
        columns = {row[1] for row in db.execute("pragma table_info(messages)")}
        for name, decl in (
            ("reply_to_me", "integer not null default 0"),
            ("reply_to_ai", "integer not null default 0"),
            ("reply_to_author", "text"),
            ("reply_to_text", "text"),
            ("media", "text"),
        ):
            if name not in columns:
                db.execute(f"alter table messages add column {name} {decl}")
        tcols = {row[1] for row in db.execute("pragma table_info(thread_messages)")}
        if "media" not in tcols:
            db.execute("alter table thread_messages add column media text")
        if "thread_name" not in tcols:
            db.execute("alter table thread_messages add column thread_name text")
            db.execute(
                """update thread_messages set thread_name = (
                     select thread_name from messages m
                     where m.thread_id = thread_messages.thread_id limit 1
                   ) where thread_name is null or thread_name = ''"""
            )
        lcols = {row[1] for row in db.execute("pragma table_info(lanes)")}
        if "position" not in lcols:
            db.execute("alter table lanes add column position integer not null default 100")
        for name, decl in (
            ("traits", "text not null default ''"),
            ("interests", "text not null default ''"),
            ("keywords", "text not null default ''"),
            ("tone", "text not null default ''"),
            ("avoid", "text not null default ''"),
            ("notes", "text not null default ''"),
            ("onboarded", "integer not null default 0"),
        ):
            if name not in lcols:
                db.execute(f"alter table lanes add column {name} {decl}")
        seed_lanes = (
            ("roger", "Roger", "roger", "", 0),
            ("mynameisegg", "MyNameIsEgg", "mynameisegg,my name is egg", "", 1),
            ("pivonka", "pivonka", "pivonka,suyog", "", 2),
            ("tomatofu", "Tomatofu", "tomatofu", "", 3),
            ("imnotthatsmart", "Nimish", "imnotthatsmart,not that smart,nimish", "", 4),
            ("kaida", "Kaida", "kaida", "", 5),
        )
        for key, name, aliases, card, position in seed_lanes:
            db.execute(
                "insert or ignore into lanes (key, name, aliases, card, position) values (?,?,?,?,?)",
                (key, name, aliases, card, position),
            )
            db.execute(
                "update lanes set position = ? where key = ? and position = 100",
                (position, key),
            )
        gcols = {row[1] for row in db.execute("pragma table_info(standing_goals)")}
        for name, decl in (
            ("status", "text not null default 'active'"),
            ("done_at", "text"),
            ("done_reason", "text"),
        ):
            if name not in gcols:
                db.execute(f"alter table standing_goals add column {name} {decl}")
        ccols = {row[1] for row in db.execute("pragma table_info(thread_controls)")}
        if "ai" not in ccols:
            db.execute("alter table thread_controls add column ai integer not null default 0")
        if "source" not in ccols:
            db.execute("alter table thread_controls add column source text not null default 'manual'")
        for name, decl in (
            ("hyper", "integer not null default 0"),
            ("hyper_turns", "integer not null default 0"),
            ("hyper_max_turns", "integer not null default 24"),
            ("hyper_max_minutes", "integer not null default 30"),
            ("hyper_followups", "integer not null default 0"),
            ("hyper_max_followups", "integer not null default 2"),
            ("hyper_followup_seconds", "integer not null default 75"),
            ("hyper_last_ai_at", "text"),
            ("hyper_started_at", "text"),
        ):
            if name not in ccols:
                db.execute(f"alter table thread_controls add column {name} {decl}")
        prows = {row[1] for row in db.execute("pragma table_info(proactive)")}
        for name, decl in (
            ("revision", "integer not null default 1"),
            ("advice", "text not null default ''"),
            ("steps", "text not null default '[]'"),
            ("step", "integer not null default 0"),
            ("force_send", "integer not null default 0"),
            ("updated_at", "text"),
        ):
            if name not in prows:
                db.execute(f"alter table proactive add column {name} {decl}")
        pcols = {row[1] for row in db.execute("pragma table_info(personas)")}
        for name, decl in (
            ("stats", "text not null default '{}'"),
            ("samples", "text not null default '[]'"),
            ("active", "integer not null default 0"),
            ("onboarded", "integer not null default 0"),
            ("source_ref", "text not null default ''"),
            ("updated_at", "text default current_timestamp"),
        ):
            if name not in pcols:
                db.execute(f"alter table personas add column {name} {decl}")
        # Seed after the active column exists, then keep exactly one active
        # persona before creating the partial unique index.
        db.execute(
            """insert or ignore into personas
               (key, name, kind, source, card, active, onboarded)
               values ('ahsan', 'Ahsan', 'self', 'manual', '', 0, 1)"""
        )
        active_rows = [
            row[0]
            for row in db.execute(
                """select key from personas where active = 1
                   order by case when key = 'ahsan' then 0 else 1 end, key"""
            )
        ]
        if not active_rows:
            db.execute("update personas set active = 1 where key = 'ahsan'")
        elif len(active_rows) > 1:
            db.execute(
                "update personas set active = 0 where active = 1 and key != ?",
                (active_rows[0],),
            )
        db.execute(
            """create unique index if not exists idx_personas_active
               on personas(active) where active = 1"""
        )
        db.execute(f"pragma user_version = {SCHEMA_VERSION}")


def add_message(msg):
    key = msg["id"]
    if ":" not in key:
        key = f"{msg['platform']}:{key}"
    with conn() as db:
        db.execute(
            """insert or ignore into messages
               (id, platform, thread_id, thread_name, sender, sender_id, text, ts, is_group, recent,
                reply_to_me, reply_to_ai, reply_to_author, reply_to_text, media)
               values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                key,
                msg.get("platform", ""),
                msg.get("thread_id", ""),
                msg.get("thread_name", ""),
                msg.get("sender", ""),
                msg.get("sender_id", ""),
                (msg.get("text") or "")[:4000],
                msg.get("ts", ""),
                1 if msg.get("is_group") else 0,
                json.dumps(msg.get("recent") or [], ensure_ascii=False)[:12000],
                1 if msg.get("reply_to_me") else 0,
                1 if msg.get("reply_to_ai") else 0,
                (msg.get("reply_to_author") or "")[:120],
                (msg.get("reply_to_text") or "")[:300],
                json.dumps(msg.get("media") or {}, ensure_ascii=False)[:6000],
            ),
        )
        return db.total_changes


def undecided(limit=5):
    with conn() as db:
        rows = db.execute(
            """select m.* from messages m
               left join decisions d on d.message_id = m.id
               where d.message_id is null
               order by m.received_at asc limit ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def save_decision(message_id, decision, model):
    with conn() as db:
        db.execute(
            """insert or replace into decisions
               (message_id, priority, notify, leave_unread, reason, draft, confidence, model)
               values (?,?,?,?,?,?,?,?)""",
            (
                message_id,
                decision["priority"],
                1 if decision.get("notify") else 0,
                1 if decision.get("leave_unread") else 0,
                (decision.get("reason") or "")[:240],
                (decision.get("draft") or "")[:500],
                float(decision.get("confidence") or 0),
                model,
            ),
        )


def mark_notified(message_id, title, body):
    with conn() as db:
        db.execute(
            "insert or ignore into notifications (message_id, title, body) values (?,?,?)",
            (message_id, title, body[:500]),
        )


def already_notified(message_id):
    with conn() as db:
        return db.execute(
            "select 1 from notifications where message_id = ?", (message_id,)
        ).fetchone() is not None


def already_replied(incoming_id):
    with conn() as db:
        return db.execute(
            "select 1 from replies where incoming_id = ? and status = 'sent'", (incoming_id,)
        ).fetchone() is not None


def save_reply(incoming_id, thread_id, text, status, sent_id=""):
    with conn() as db:
        db.execute(
            """insert or replace into replies
               (incoming_id, thread_id, text, status, sent_id)
               values (?,?,?,?,?)""",
            (incoming_id, thread_id, text, status, sent_id or ""),
        )
        for mid in [part.strip() for part in (sent_id or "").split(",") if part.strip()]:
            db.execute("update thread_messages set is_ai = 1 where id = ?", (mid,))


def save_thread_messages(rows):
    if not rows:
        return
    with conn() as db:
        db.executemany(
            """insert into thread_messages
               (id, thread_id, thread_name, author_id, author, text, ts, is_me, is_ai, media)
               values (?,?,?,?,?,?,?,?,?,?)
               on conflict(id) do update set
                 text = excluded.text,
                 ts = case when excluded.ts != '' then excluded.ts else thread_messages.ts end,
                 thread_name = coalesce(nullif(excluded.thread_name, ''), thread_messages.thread_name),
                 is_me = case when excluded.is_me = 1 then 1 else thread_messages.is_me end,
                 is_ai = case when excluded.is_ai = 1 then 1 else thread_messages.is_ai end,
                 media = case when excluded.media != '{}' then excluded.media else thread_messages.media end""",
            [
                (
                    row["id"], row["thread_id"], (row.get("thread_name") or "")[:120],
                    row.get("author_id", ""),
                    (row.get("author") or "")[:120], (row.get("text") or "")[:4000],
                    row.get("ts", ""), 1 if row.get("is_me") else 0,
                    1 if row.get("is_ai") else 0,
                    json.dumps(row.get("media") or {}, ensure_ascii=False)[:6000],
                )
                for row in rows
                if row.get("id") and ((row.get("text") or "").strip() or row.get("media"))
            ],
        )
        name = next(
            ((row.get("thread_name") or "").strip() for row in rows if (row.get("thread_name") or "").strip()),
            "",
        )
        if name:
            db.execute(
                """update thread_messages set thread_name = ?
                   where thread_id = ? and (thread_name is null or thread_name = '')""",
                (name[:120], rows[0]["thread_id"]),
            )
        db.execute(
            """delete from thread_messages
               where id like 'ctx:%' and exists (
                 select 1 from thread_messages real
                 where real.id not like 'ctx:%'
                   and real.thread_id = thread_messages.thread_id
                   and real.ts = thread_messages.ts
                   and real.text = thread_messages.text
               )"""
        )


def ai_ids(thread_id):
    with conn() as db:
        rows = db.execute(
            "select sent_id from replies where thread_id = ? and status = 'sent'",
            (thread_id,),
        ).fetchall()
    found = set()
    for row in rows:
        for part in (row[0] or "").split(","):
            part = part.strip()
            if part:
                found.add(part)
    return found


def thread_paused(thread_id):
    with conn() as db:
        row = db.execute(
            "select paused from thread_controls where thread_id = ?", (thread_id,)
        ).fetchone()
        return bool(row[0]) if row else False


def thread_ai_enabled(thread_id):
    with conn() as db:
        row = db.execute(
            "select ai from thread_controls where thread_id = ?", (thread_id,)
        ).fetchone()
        return bool(row[0]) if row else False


def latest_incoming_message(thread_id):
    with conn() as db:
        row = db.execute(
            """select * from messages where thread_id = ?
               order by ts desc, received_at desc limit 1""",
            (thread_id,),
        ).fetchone()
        return dict(row) if row else None


def message_by_id(message_id):
    with conn() as db:
        row = db.execute("select * from messages where id = ?", (message_id,)).fetchone()
        return dict(row) if row else None


def queue_forced_reply(thread_id):
    with conn() as db:
        row = db.execute(
            """select id from messages where thread_id = ?
               order by ts desc, received_at desc limit 1""",
            (thread_id,),
        ).fetchone()
        if not row:
            return None
        db.execute(
            """insert into forced_replies (thread_id, message_id)
               values (?,?)
               on conflict(thread_id) do update set
                 message_id = excluded.message_id,
                 created_at = current_timestamp""",
            (thread_id, row["id"]),
        )
    return row["id"]


def pending_forced_replies():
    with conn() as db:
        return [
            dict(row)
            for row in db.execute(
                "select thread_id, message_id, created_at from forced_replies order by created_at"
            )
        ]


def clear_forced_reply(thread_id):
    with conn() as db:
        db.execute("delete from forced_replies where thread_id = ?", (thread_id,))


def clear_episode_controls(thread_id):
    """Drop stale per-episode overrides after an explicit thread takeover."""
    with conn() as db:
        db.execute(
            """delete from thread_controls
               where thread_id like ? and thread_id != ?""",
            (f"{thread_id}@%", thread_id),
        )


def set_thread_ai(thread_id, enabled):
    with conn() as db:
        if enabled:
            db.execute(
                """insert into thread_controls (thread_id, ai, paused, source)
                   values (?,1,0,'manual')
                   on conflict(thread_id) do update set
                     ai = 1, paused = 0, source = 'manual',
                     updated_at = current_timestamp""",
                (thread_id,),
            )
        else:
            db.execute(
                """update thread_controls
                   set ai = 0, updated_at = current_timestamp
                   where thread_id = ?""",
                (thread_id,),
            )


HYPER_DEFAULTS = {
    "enabled": False,
    "turns": 0,
    "max_turns": 24,
    "max_minutes": 30,
    "followups": 0,
    "max_followups": 6,
    "followup_seconds": 60,
    "last_ai_at": None,
    "started_at": None,
    "remaining_seconds": None,
}


def _hyper_public(row):
    data = dict(HYPER_DEFAULTS)
    if row:
        data.update({
            "enabled": bool(row["hyper"]),
            "turns": int(row["hyper_turns"] or 0),
            "max_turns": int(row["hyper_max_turns"] or 24),
            "max_minutes": int(row["hyper_max_minutes"] or 30),
            "followups": int(row["hyper_followups"] or 0),
            "max_followups": int(row["hyper_max_followups"] or 6),
            "followup_seconds": int(row["hyper_followup_seconds"] or 60),
            "last_ai_at": row["hyper_last_ai_at"],
            "started_at": row["hyper_started_at"],
        })
    if data["enabled"] and data["started_at"]:
        try:
            started = datetime.fromisoformat(
                str(data["started_at"]).replace("Z", "+00:00")
            )
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            left = data["max_minutes"] * 60 - (
                datetime.now(timezone.utc) - started
            ).total_seconds()
            data["remaining_seconds"] = max(0, int(left))
        except (ValueError, TypeError):
            data["remaining_seconds"] = None
    return data


def thread_hyper(thread_id):
    with conn() as db:
        row = db.execute(
            """select hyper, hyper_turns, hyper_max_turns, hyper_max_minutes,
                      hyper_followups, hyper_max_followups, hyper_followup_seconds,
                      hyper_last_ai_at, hyper_started_at
               from thread_controls where thread_id = ?""",
            (thread_id,),
        ).fetchone()
    data = _hyper_public(row)
    if data["enabled"]:
        if data["turns"] >= data["max_turns"] or (
            data["remaining_seconds"] is not None and data["remaining_seconds"] <= 0
        ):
            stop_hyper(thread_id, "limit")
            data = dict(HYPER_DEFAULTS)
    return data


def hyper_thread():
    with conn() as db:
        row = db.execute(
            "select thread_id from thread_controls where hyper = 1 limit 1"
        ).fetchone()
    if not row:
        return None
    if not thread_hyper(row["thread_id"])["enabled"]:
        return None
    return row["thread_id"]


def set_thread_hyper(thread_id, enabled, max_turns=24, max_minutes=30,
                     max_followups=6, followup_seconds=60):
    max_turns = max(2, min(int(max_turns), 200))
    max_minutes = max(1, min(int(max_minutes), 600))
    max_followups = max(0, min(int(max_followups), 10))
    followup_seconds = max(20, min(int(followup_seconds), 900))
    with conn() as db:
        if enabled:
            db.execute(
                """update thread_controls
                   set hyper = 0, hyper_started_at = null,
                       updated_at = current_timestamp
                   where hyper = 1 and thread_id <> ?""",
                (thread_id,),
            )
            db.execute(
                """insert into thread_controls
                     (thread_id, hyper, hyper_turns, hyper_max_turns,
                      hyper_max_minutes, hyper_followups, hyper_max_followups,
                      hyper_followup_seconds, hyper_last_ai_at,
                      hyper_started_at)
                   values (?,1,0,?,?,0,?,?,null,current_timestamp)
                   on conflict(thread_id) do update set
                     hyper = 1, hyper_turns = 0, hyper_followups = 0,
                     hyper_max_turns = excluded.hyper_max_turns,
                     hyper_max_minutes = excluded.hyper_max_minutes,
                     hyper_max_followups = excluded.hyper_max_followups,
                     hyper_followup_seconds = excluded.hyper_followup_seconds,
                     hyper_last_ai_at = null,
                     hyper_started_at = current_timestamp,
                     updated_at = current_timestamp""",
                (thread_id, max_turns, max_minutes, max_followups,
                 followup_seconds),
            )
        else:
            db.execute(
                """update thread_controls
                   set hyper = 0, hyper_started_at = null,
                       updated_at = current_timestamp
                   where thread_id = ?""",
                (thread_id,),
            )
    return thread_hyper(thread_id)


def increment_hyper_turn(thread_id, reset_followups=True):
    with conn() as db:
        db.execute(
            """update thread_controls
               set hyper_turns = hyper_turns + 1,
                   hyper_followups = case when ? then 0 else hyper_followups end,
                   hyper_last_ai_at = current_timestamp,
                   updated_at = current_timestamp
               where thread_id = ? and hyper = 1""",
            (1 if reset_followups else 0, thread_id),
        )
        row = db.execute(
            """select hyper, hyper_turns, hyper_max_turns, hyper_max_minutes,
                      hyper_followups, hyper_max_followups, hyper_followup_seconds,
                      hyper_last_ai_at, hyper_started_at
               from thread_controls where thread_id = ?""",
            (thread_id,),
        ).fetchone()
    data = _hyper_public(row)
    ended = data["turns"] >= data["max_turns"] or (
        data["remaining_seconds"] is not None and data["remaining_seconds"] <= 0
    )
    if ended:
        stop_hyper(thread_id, "limit")
        data["enabled"] = False
    return {"turns": data["turns"], "ended": ended, "hyper": data}


def increment_hyper_followup(thread_id):
    with conn() as db:
        db.execute(
            """update thread_controls
               set hyper_turns = hyper_turns + 1,
                   hyper_followups = hyper_followups + 1,
                   hyper_last_ai_at = current_timestamp,
                   updated_at = current_timestamp
               where thread_id = ? and hyper = 1""",
            (thread_id,),
        )
        row = db.execute(
            """select hyper, hyper_turns, hyper_max_turns, hyper_max_minutes,
                      hyper_followups, hyper_max_followups, hyper_followup_seconds,
                      hyper_last_ai_at, hyper_started_at
               from thread_controls where thread_id = ?""",
            (thread_id,),
        ).fetchone()
    data = _hyper_public(row)
    ended = data["turns"] >= data["max_turns"] or (
        data["remaining_seconds"] is not None and data["remaining_seconds"] <= 0
    )
    if ended:
        stop_hyper(thread_id, "limit")
        data["enabled"] = False
    return {"turns": data["turns"], "followups": data["followups"],
            "ended": ended, "hyper": data}


def latest_thread_message(thread_id):
    with conn() as db:
        row = db.execute(
            """select id, thread_name, text, ts, is_me, is_ai
               from thread_messages where thread_id = ?
               order by ts desc, id desc limit 1""",
            (thread_id,),
        ).fetchone()
    return dict(row) if row else None


def recent_thread_messages(thread_id, limit=20):
    with conn() as db:
        rows = db.execute(
            """select * from thread_messages where thread_id = ?
               order by ts desc, id desc limit ?""",
            (thread_id, limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def stop_hyper(thread_id, reason=""):
    with conn() as db:
        db.execute(
            """update thread_controls
               set hyper = 0, hyper_started_at = null,
                   updated_at = current_timestamp
               where thread_id = ?""",
            (thread_id,),
        )
    if reason:
        set_state("hyper:last_stop", json.dumps({
            "thread_id": thread_id,
            "reason": reason,
            "ts": datetime.now(timezone.utc).isoformat(),
        }))
    return reason


def stop_hyper_for_lane(lane):
    """Stop the active hyper session if it belongs to a lane."""
    current = hyper_thread()
    if not current:
        return None
    with conn() as db:
        row = db.execute(
            "select thread_name from thread_messages where thread_id = ? limit 1",
            (current,),
        ).fetchone()
        if not row:
            row = db.execute(
                "select thread_name from messages where thread_id = ? limit 1",
                (current,),
            ).fetchone()
    name = (row["thread_name"] if row else "") or ""
    if lane_for_name(name) != lane:
        return None
    stop_hyper(current, "lane off")
    return current


def expire_hyper_sessions():
    with conn() as db:
        rows = [
            dict(row)
            for row in db.execute(
                """select thread_id, hyper_turns, hyper_max_turns,
                          hyper_max_minutes, hyper_followups,
                          hyper_max_followups, hyper_followup_seconds,
                          hyper_last_ai_at, hyper_started_at
                   from thread_controls where hyper = 1"""
            )
        ]
    stopped = []
    for row in rows:
        data = _hyper_public({
            "hyper": 1,
            "hyper_turns": row["hyper_turns"],
            "hyper_max_turns": row["hyper_max_turns"],
            "hyper_max_minutes": row["hyper_max_minutes"],
            "hyper_followups": row["hyper_followups"],
            "hyper_max_followups": row["hyper_max_followups"],
            "hyper_followup_seconds": row["hyper_followup_seconds"],
            "hyper_last_ai_at": row["hyper_last_ai_at"],
            "hyper_started_at": row["hyper_started_at"],
        })
        if data["turns"] >= data["max_turns"] or (
            data["remaining_seconds"] is not None and data["remaining_seconds"] <= 0
        ):
            stop_hyper(row["thread_id"], "limit")
            stopped.append(row["thread_id"])
    return stopped


def all_advice():
    with conn() as db:
        return [
            dict(row)
            for row in db.execute(
                "select * from advice where active = 1 order by created_at, id"
            )
        ]


def advice_for(lane="", thread_id=""):
    lane = (lane or "").strip().lower()
    thread_id = (thread_id or "").strip()
    with conn() as db:
        return [
            dict(row)
            for row in db.execute(
                """select * from advice
                   where active = 1 and (
                     (lane != '' and lane = ?) or
                     (thread_id != '' and thread_id = ?) or
                     (lane = '' and thread_id = '')
                   )
                   order by created_at, id""",
                (lane, thread_id),
            )
        ]


def add_advice(text, lane="", thread_id="", source="manual"):
    text = " ".join((text or "").split())[:500]
    if not text:
        raise ValueError("advice required")
    with conn() as db:
        cur = db.execute(
            """insert into advice (lane, thread_id, text, source)
               values (?,?,?,?)""",
            ((lane or "").strip().lower(), (thread_id or "").strip(),
             text, (source or "manual")[:30]),
        )
        row = db.execute("select * from advice where id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def delete_advice(advice_id):
    with conn() as db:
        cur = db.execute("delete from advice where id = ?", (int(advice_id),))
        return bool(cur.rowcount)


def advice_block(lane="", thread_id=""):
    rows = advice_for(lane, thread_id)
    if not rows:
        return ""
    return "\n".join(f"- {row['text']}" for row in rows[:12])


def paused_since(thread_id):
    with conn() as db:
        row = db.execute(
            "select updated_at from thread_controls where thread_id = ? and paused = 1",
            (thread_id,),
        ).fetchone()
    if not row or not row[0]:
        return 0.0
    try:
        at = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
    except ValueError:
        return 0.0
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return at.timestamp()


def set_thread_paused(thread_id, paused, source="manual"):
    source = source if paused else "manual"
    with conn() as db:
        db.execute(
            """insert into thread_controls (thread_id, paused, source) values (?,?,?)
               on conflict(thread_id) do update set
                 paused = excluded.paused,
                 source = excluded.source,
                 updated_at = current_timestamp""",
            (thread_id, 1 if paused else 0, source[:20]),
        )
        if paused or source == "human":
            db.execute(
                """update thread_controls
                   set hyper = 0, hyper_started_at = null,
                       updated_at = current_timestamp
                   where thread_id = ?""",
                (thread_id,),
            )


def paused_source(thread_id):
    with conn() as db:
        row = db.execute(
            "select source from thread_controls where thread_id = ? and paused = 1",
            (thread_id,),
        ).fetchone()
        return (row[0] if row else "") or ""


def thread_messages_for(thread_id, limit=500):
    with conn() as db:
        rows = db.execute(
            """select * from thread_messages where thread_id = ?
               order by ts asc, id asc limit ?""",
            (thread_id, limit),
        ).fetchall()
        return [dict(row) for row in rows]


def backfill_context():
    with conn() as db:
        rows = db.execute(
            "select thread_id, thread_name, recent from messages where recent is not null and recent != '[]'"
        ).fetchall()
        sent = db.execute(
            "select thread_id, text from replies where status = 'sent' and text != ''"
        ).fetchall()
        existing = {
            (row["thread_id"], row["ts"], row["text"])
            for row in db.execute("select thread_id, ts, text from thread_messages")
        }
    reply_map = {}
    for row in sent:
        reply_map.setdefault(row["thread_id"], []).append(row["text"])
    add = []
    for row in rows:
        try:
            recent = json.loads(row["recent"] or "[]")
        except ValueError:
            continue
        for item in recent:
            text = (item.get("text") or "").strip()
            ts = item.get("ts")
            if not text or not ts:
                continue
            key = (row["thread_id"], ts, text)
            if key in existing:
                continue
            existing.add(key)
            who = item.get("who") or ""
            is_me = 1 if who == "me" else 0
            is_ai = 1 if any(text in reply for reply in reply_map.get(row["thread_id"], [])) else 0
            ident = "ctx:" + hashlib.sha1(f"{row['thread_id']}|{ts}|{text}".encode()).hexdigest()[:20]
            add.append((ident, row["thread_id"], row["thread_name"] or "", "", who[:120], text[:4000], ts, is_me, is_ai))
    if add:
        with conn() as db:
            db.executemany(
                """insert or ignore into thread_messages
                   (id, thread_id, thread_name, author_id, author, text, ts, is_me, is_ai)
                   values (?,?,?,?,?,?,?,?,?)""",
                add,
            )
    return len(add)


def last_reply(thread_id):
    with conn() as db:
        row = db.execute(
            "select created_at from replies where thread_id = ? and status = 'sent' order by created_at desc limit 1",
            (thread_id,),
        ).fetchone()
        return row[0] if row else None


def replies_last_hour(thread_id=None):
    with conn() as db:
        if thread_id:
            return db.execute(
                """select count(*) from replies
                   where status = 'sent' and thread_id = ?
                     and created_at > datetime('now','-1 hour')""",
                (thread_id,),
            ).fetchone()[0]
        return db.execute(
            "select count(*) from replies where status = 'sent' and created_at > datetime('now','-1 hour')"
        ).fetchone()[0]


def save_skip(message_id, thread_id, reason):
    with conn() as db:
        db.execute(
            """insert into reply_skips (message_id, thread_id, reason)
               values (?,?,?)
               on conflict(message_id) do update set reason = excluded.reason""",
            (message_id, thread_id or "", (reason or "")[:200]),
        )


def save_skip_if_missing(message_id, thread_id, reason):
    with conn() as db:
        db.execute(
            """insert or ignore into reply_skips (message_id, thread_id, reason)
               values (?,?,?)""",
            (message_id, thread_id or "", (reason or "")[:200]),
        )


def get_state(key, default=None):
    with conn() as db:
        row = db.execute("select value from state where key = ?", (key,)).fetchone()
        return row[0] if row else default


def set_state(key, value):
    with conn() as db:
        db.execute(
            """insert into state (key, value, updated_at) values (?,?,current_timestamp)
               on conflict(key) do update set value=excluded.value, updated_at=current_timestamp""",
            (key, str(value)),
        )


PRESENCE_KEY = "presence:snapshot"
PRESENCE_CHANNELS_KEY = "presence:channels"


def _presence_default():
    return {
        "ok": False,
        "status": "unavailable",
        "source": "",
        "error": "",
        "updated_at": None,
        "collected_at": None,
        "presences": [],
    }


def save_presence(snapshot):
    set_state(
        PRESENCE_KEY,
        json.dumps(snapshot or {}, ensure_ascii=False, separators=(",", ":")),
    )


def presence_snapshot():
    raw = get_state(PRESENCE_KEY)
    if not raw:
        return _presence_default()
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return _presence_default()
    if not isinstance(data, dict):
        return _presence_default()
    out = _presence_default()
    out.update(data)
    if not isinstance(out.get("presences"), list):
        out["presences"] = []
    return out


def save_channel_recipients(mapping):
    if not mapping:
        return
    current = channel_recipients()
    changed = False
    for key, ids in mapping.items():
        if not key:
            continue
        values = [str(value) for value in (ids or []) if value]
        if current.get(str(key)) != values:
            current[str(key)] = values
            changed = True
    if changed:
        set_state(
            PRESENCE_CHANNELS_KEY,
            json.dumps(current, ensure_ascii=False, separators=(",", ":")),
        )


def channel_recipients():
    raw = get_state(PRESENCE_CHANNELS_KEY)
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for key, values in data.items():
        if not isinstance(values, list):
            continue
        out[str(key)] = [str(value) for value in values if value]
    return out


def stats():
    with conn() as db:
        messages = db.execute("select count(*) from messages").fetchone()[0]
        decisions = db.execute("select count(*) from decisions").fetchone()[0]
        important = db.execute(
            "select count(*) from decisions where priority = 'important'"
        ).fetchone()[0]
        notifications = db.execute("select count(*) from notifications").fetchone()[0]
        pending = db.execute(
            """select count(*) from messages m left join decisions d
               on d.message_id = m.id where d.message_id is null"""
        ).fetchone()[0]
        return {
            "messages": messages,
            "decisions": decisions,
            "important": important,
            "notifications": notifications,
            "pending": pending,
        }


def recent(limit=20):
    with conn() as db:
        rows = db.execute(
            """select m.id, m.platform, m.thread_name, m.sender, m.text,
                      d.priority, d.reason, d.confidence, d.created_at
               from messages m join decisions d on d.message_id = m.id
               order by d.created_at desc limit ?""",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


if __name__ == "__main__":
    init()
    print(stats())


def normalize_name(value):
    return re.sub(r"[^a-z0-9]", "", (value or "").lower().replace("\u2019", "'"))


def sync_incoming():
    with conn() as db:
        before = db.execute("select count(*) from thread_messages").fetchone()[0]
        db.execute(
            """insert or ignore into thread_messages
               (id, thread_id, thread_name, author_id, author, text, ts, is_me, is_ai)
               select case when instr(id, ':') > 0 then substr(id, instr(id, ':') + 1) else id end,
                      thread_id, thread_name, sender_id, sender, text, ts, 0, 0
               from messages"""
        )
        after = db.execute("select count(*) from thread_messages").fetchone()[0]
    return after - before


def mark_all_ai():
    ids = []
    with conn() as db:
        for row in db.execute("select sent_id from replies where status = 'sent'"):
            for part in (row[0] or "").split(","):
                part = part.strip()
                if part:
                    ids.append(part)
        for mid in ids:
            db.execute("update thread_messages set is_ai = 1 where id = ?", (mid,))
    return len(ids)


def import_exports(folder=None):
    folder = Path(folder) if folder else DB.parent.parent / "data" / "discord" / "raw" / "full"
    if not folder.exists():
        return 0
    viewer = os.environ.get("HARNESS_VIEWER_ID", "848254459409596496")
    with conn() as db:
        names = {}
        for row in db.execute("select distinct thread_name, thread_id from messages"):
            names[normalize_name(row["thread_name"])] = row["thread_id"]
    total = 0
    for path in sorted(folder.glob("dm-*.json")):
        try:
            payload = json.loads(path.read_text())
        except ValueError:
            continue
        channel = payload.get("channel") or {}
        name = channel.get("name") or path.stem.replace("dm-", "")
        thread_id = names.get(normalize_name(name)) or f"discord:export:{normalize_name(name)}"
        batch = []
        for message in payload.get("messages") or []:
            text = (message.get("content") or "").strip()
            if not text:
                continue
            author = message.get("author") or {}
            batch.append({
                "id": message.get("id"),
                "thread_id": thread_id,
                "thread_name": name,
                "author_id": author.get("id", ""),
                "author": author.get("nickname") or author.get("name") or "",
                "text": text,
                "ts": message.get("timestamp", ""),
                "is_me": author.get("id") == viewer,
                "is_ai": False,
            })
            if len(batch) >= 500:
                save_thread_messages(batch)
                total += len(batch)
                batch = []
        if batch:
            save_thread_messages(batch)
            total += len(batch)
    return total


def dedupe_context():
    with conn() as db:
        before = db.execute("select count(*) from thread_messages where id like 'ctx:%'").fetchone()[0]
        db.execute(
            """delete from thread_messages
               where id like 'ctx:%' and exists (
                 select 1 from thread_messages real
                 where real.id not like 'ctx:%'
                   and real.thread_id = thread_messages.thread_id
                   and real.ts = thread_messages.ts
                   and real.text = thread_messages.text
               )"""
        )
        after = db.execute("select count(*) from thread_messages where id like 'ctx:%'").fetchone()[0]
    return before - after


def recent_ai_reply(seconds=600):
    with conn() as db:
        row = db.execute(
            """select 1 from replies
               where status = 'sent' and created_at > datetime('now', ?)
               limit 1""",
            (f"-{int(seconds)} seconds",),
        ).fetchone()
        return row is not None


def _parse_ts(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def episode_key(thread_id, ts, gap_minutes=None):
    """Return the conversation episode containing this message."""
    if not ts:
        return thread_id
    gap = float(gap_minutes if gap_minutes is not None else os.environ.get("HARNESS_THREAD_GAP", "90")) * 60
    current = _parse_ts(ts)
    if current is None:
        return f"{thread_id}@{ts}"
    with conn() as db:
        rows = db.execute(
            "select ts from thread_messages where thread_id = ? and ts < ? order by ts desc limit 500",
            (thread_id, ts),
        ).fetchall()
    stamps = [(ts, current)]
    for row in rows:
        parsed = _parse_ts(row[0])
        if parsed:
            stamps.append((row[0], parsed))
    start_text = stamps[0][0]
    previous = stamps[0][1]
    for text, parsed in stamps[1:]:
        if (previous - parsed).total_seconds() > gap:
            break
        start_text = text
        previous = parsed
    return f"{thread_id}@{start_text}"


def merge_export_threads():
    moved = 0
    with conn() as db:
        exports = db.execute(
            "select distinct thread_id from thread_messages where thread_id like 'discord:export:%'"
        ).fetchall()
        live_names = {}
        for msg in db.execute(
            """select thread_id, thread_name from thread_messages
               where thread_id not like 'discord:export:%'
                 and thread_name is not null and thread_name != ''
               group by thread_id"""
        ):
            live_names.setdefault(normalize_name(msg["thread_name"]), msg["thread_id"])
        for row in exports:
            tid = row["thread_id"]
            slug = normalize_name(tid.rsplit(":", 1)[-1])
            live = live_names.get(slug)
            if not live:
                continue
            moved += db.execute(
                "update thread_messages set thread_id = ? where thread_id = ?", (live, tid)
            ).rowcount
            db.execute("delete from thread_messages where thread_id = ?", (tid,))
    return moved


def backfill_ai_replies():
    added = 0
    with conn() as db:
        rows = db.execute(
            """select thread_id, text, sent_id, created_at from replies
               where status = 'sent' and sent_id != ''"""
        ).fetchall()
        for row in rows:
            ids = [part.strip() for part in (row["sent_id"] or "").split(",") if part.strip()]
            lines = [line.strip() for line in (row["text"] or "").splitlines() if line.strip()]
            if not ids or not lines:
                continue
            name_row = db.execute(
                """select thread_name from thread_messages
                   where thread_id = ? and thread_name is not null and thread_name != ''
                   limit 1""",
                (row["thread_id"],),
            ).fetchone()
            name = name_row[0] if name_row else ""
            ts = (row["created_at"] or "").replace(" ", "T")
            if not ts:
                continue
            ts += "+00:00"
            if len(ids) == len(lines):
                pairs = list(zip(ids, lines))
            else:
                pairs = [(ids[0], "\n".join(lines))]
            for mid, text in pairs:
                added += db.execute(
                    """insert or ignore into thread_messages
                       (id, thread_id, thread_name, author_id, author, text, ts, is_me, is_ai)
                       values (?,?,?,?,?,?,?,?,?)""",
                    (mid, row["thread_id"], name, "", "you", text, ts, 1, 1),
                ).rowcount
    return added


def save_proactive(episode_id, thread_id, thread_name, goal, plan, message,
                   advice="", steps=None):
    with conn() as db:
        cur = db.execute(
            """insert into proactive
               (episode_id, thread_id, thread_name, goal, plan, message, status, advice, steps)
               values (?,?,?,?,?,?, 'draft', ?, ?)""",
            (episode_id, thread_id, thread_name, goal, plan, message,
             (advice or "")[:1000],
             json.dumps([str(s)[:300] for s in (steps or [])][:6], ensure_ascii=False)),
        )
        return cur.lastrowid


def proactive_by_id(row_id):
    with conn() as db:
        row = db.execute("select * from proactive where id = ?", (int(row_id),)).fetchone()
        return dict(row) if row else None


def update_proactive_draft(row_id, plan, message, advice="", steps=None):
    with conn() as db:
        cur = db.execute(
            """update proactive
               set plan = ?, message = ?, status = 'draft', error = '',
                   advice = ?, steps = ?, revision = revision + 1,
                   created_at = current_timestamp,
                   updated_at = current_timestamp
               where id = ? and status = 'draft'""",
            (plan, message, (advice or "")[:1000],
             json.dumps([str(s)[:300] for s in (steps or [])][:6], ensure_ascii=False),
             int(row_id)),
        )
        if not cur.rowcount:
            raise ValueError("only a draft can be regenerated")
    return proactive_by_id(row_id)


def proactive_for(episode_id):
    with conn() as db:
        row = db.execute(
            """select * from proactive where episode_id = ?
               order by created_at desc, id desc limit 1""",
            (episode_id,),
        ).fetchone()
        return dict(row) if row else None


def latest_sent_proactive(thread_id, hours=36):
    with conn() as db:
        row = db.execute(
            """select * from proactive
               where thread_id = ? and status = 'sent'
                 and sent_at > datetime('now', ?)
               order by sent_at desc, id desc limit 1""",
            (thread_id, f"-{int(hours)} hours"),
        ).fetchone()
        return dict(row) if row else None


def latest_sent_proactive_for_goal(thread_id, goal, after=None):
    """The sent opener for this exact goal, ignoring the 36-hour window."""
    query = (
        "select * from proactive where thread_id = ? and status = 'sent' "
        "and goal = ?"
    )
    args = [thread_id, goal]
    if after:
        query += " and sent_at >= ?"
        args.append(after)
    query += " order by sent_at desc, id desc limit 1"
    with conn() as db:
        row = db.execute(query, args).fetchone()
        return dict(row) if row else None


def latest_proactive_for_goal(thread_id, goal, after=None):
    query = "select * from proactive where thread_id = ? and goal = ?"
    args = [thread_id, goal]
    if after:
        query += " and created_at >= ?"
        args.append(after)
    query += " order by created_at desc, id desc limit 1"
    with conn() as db:
        row = db.execute(query, args).fetchone()
        return dict(row) if row else None


def set_proactive_force(row_id, force=True):
    with conn() as db:
        db.execute(
            "update proactive set force_send = ? where id = ?",
            (1 if force else 0, int(row_id)),
        )


def advance_goal_step(row_id):
    with conn() as db:
        db.execute(
            """update proactive
               set step = step + 1, updated_at = current_timestamp
               where id = ? and status = 'sent'""",
            (int(row_id),),
        )


def goal_context(thread_id):
    """Goal, plan, and current step. A goal does not need a sent opener."""
    goal = standing_goal(thread_id)
    if not goal or (goal.get("status") not in (None, "active")) or not goal.get("enabled"):
        return None
    opener = latest_sent_proactive_for_goal(
        thread_id, goal.get("goal") or "", after=goal.get("updated_at")
    )
    if not opener:
        return {
            "goal": goal.get("goal") or "",
            "plan": "",
            "steps": [],
            "step": 0,
            "opener": "",
            "proactive_id": None,
            "exhausted": False,
        }
    try:
        steps = json.loads(opener.get("steps") or "[]")
    except ValueError:
        steps = []
    step = int(opener.get("step") or 0)
    exhausted = bool(steps) and step >= len(steps)
    if steps:
        step = min(step, len(steps) - 1)
    return {
        "goal": goal.get("goal") or "",
        "plan": opener.get("plan") or "",
        "steps": [str(s) for s in steps if str(s).strip()],
        "step": max(0, step),
        "opener": opener.get("message") or "",
        "proactive_id": opener.get("id"),
        "exhausted": exhausted,
    }


def queued_proactive(limit=1):
    with conn() as db:
        rows = db.execute(
            """select * from proactive where status = 'queued'
               order by created_at asc limit ?""",
            (limit,),
        ).fetchall()
        return [dict(row) for row in rows]


def set_proactive_status(row_id, status, sent_id="", error=""):
    with conn() as db:
        db.execute(
            """update proactive set status = ?, sent_id = ?, error = ?,
               sent_at = case when ? = 'sent' then current_timestamp else sent_at end
               where id = ?""",
            (status, sent_id or "", (error or "")[:300], status, row_id),
        )


def latest_message_ts(thread_id):
    with conn() as db:
        row = db.execute(
            "select max(ts) from thread_messages where thread_id = ?", (thread_id,)
        ).fetchone()
        return row[0] if row else None


def latest_human_message_ts(thread_id):
    with conn() as db:
        row = db.execute(
            """select max(ts) from thread_messages
               where thread_id = ? and is_me = 1 and is_ai = 0""",
            (thread_id,),
        ).fetchone()
        return row[0] if row else None


def add_sent_message(thread_id, thread_name, message_id, text):
    if not message_id:
        return
    save_thread_messages([{
        "id": str(message_id),
        "thread_id": thread_id,
        "thread_name": thread_name or "",
        "author": "You",
        "text": text,
        "ts": datetime.now(timezone.utc).isoformat(),
        "is_me": True,
        "is_ai": True,
    }])


def lanes():
    with conn() as db:
        return [dict(row) for row in db.execute("select * from lanes order by position, created_at, key")]


def lane(key):
    with conn() as db:
        row = db.execute("select * from lanes where key = ?", (str(key or "").lower(),)).fetchone()
        return dict(row) if row else None


def add_lane(key, name, aliases="", card="", traits="", interests="",
             keywords="", tone="", avoid="", notes=""):
    name = " ".join((name or "").split())[:80]
    if not name:
        raise ValueError("name required")
    slug = re.sub(r"[^a-z0-9_]+", "_", (key or name).strip().lower()).strip("_")
    if not slug:
        raise ValueError("key required")
    aliases = ",".join(
        part.strip()[:40] for part in (aliases or "").split(",") if part.strip()
    )[:300]
    with conn() as db:
        try:
            db.execute(
                """insert into lanes
                   (key, name, aliases, card, traits, interests, keywords, tone,
                    avoid, notes, position)
                   values (?,?,?,?,?,?,?,?,?,?,100)""",
                (
                    slug, name, aliases, (card or "").strip()[:2000],
                    (traits or "").strip()[:600],
                    (interests or "").strip()[:600],
                    (keywords or "").strip()[:600],
                    (tone or "").strip()[:300],
                    (avoid or "").strip()[:300],
                    (notes or "").strip()[:4000],
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"lane {slug} already exists") from exc
    return lane(slug)


def update_lane(key, fields):
    allowed = {
        "name", "aliases", "card", "traits", "interests", "keywords",
        "tone", "avoid", "notes", "onboarded",
    }
    clean = {k: v for k, v in fields.items() if k in allowed}
    if "name" in clean:
        if clean["name"] is not None and not isinstance(clean["name"], str):
            raise ValueError("name must be text")
        clean["name"] = " ".join((clean["name"] or "").split())[:80]
        if not clean["name"]:
            raise ValueError("name required")
    if not clean:
        raise ValueError("nothing to update")
    if not lane(key):
        raise ValueError("unknown lane")
    sets = ", ".join(f"{k} = ?" for k in clean)
    values = []
    for k, v in clean.items():
        if k == "onboarded":
            values.append(1 if v else 0)
        elif v is None:
            values.append("")
        elif isinstance(v, str):
            values.append(v.strip())
        else:
            raise ValueError(f"{k} must be text")
    with conn() as db:
        db.execute(f"update lanes set {sets} where key = ?", (*values, key))
    return lane(key)


def _persona_row(row):
    return dict(row) if row else None


def personas():
    with conn() as db:
        return [
            dict(row)
            for row in db.execute(
                """select * from personas
                   order by case when kind = 'self' then 0 else 1 end, created_at, key"""
            )
        ]


def persona(key):
    with conn() as db:
        row = db.execute(
            "select * from personas where key = ?", (str(key or "").lower(),)
        ).fetchone()
        return _persona_row(row)


def active_persona():
    with conn() as db:
        row = db.execute("select * from personas where active = 1 limit 1").fetchone()
        if row:
            return dict(row)
        row = db.execute("select * from personas where key = 'ahsan'").fetchone()
        return dict(row) if row else None


def _persona_json(value, fallback):
    if value is None or value == "":
        return json.dumps(fallback, ensure_ascii=False)
    if isinstance(value, str):
        try:
            json.loads(value)
            return value
        except ValueError:
            return json.dumps(fallback, ensure_ascii=False)
    return json.dumps(value, ensure_ascii=False)


def add_persona(key, name, card="", kind="friend", source="manual",
                source_ref="", traits="", interests="", keywords="", tone="",
                avoid="", notes="", stats=None, samples=None, onboarded=0):
    name = " ".join((name or "").split())[:80]
    if not name:
        raise ValueError("name required")
    slug = re.sub(r"[^a-z0-9_]+", "_", (key or name).strip().lower()).strip("_")
    if not slug:
        raise ValueError("key required")
    kind = "self" if kind == "self" else "friend"
    with conn() as db:
        try:
            db.execute(
                """insert into personas
                   (key, name, kind, source, source_ref, card, traits, interests,
                    keywords, tone, avoid, notes, stats, samples, onboarded)
                   values (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    slug, name, kind, (source or "manual")[:30],
                    (source_ref or "")[:300], (card or "").strip()[:4000],
                    (traits or "").strip()[:600],
                    (interests or "").strip()[:600],
                    (keywords or "").strip()[:600],
                    (tone or "").strip()[:300],
                    (avoid or "").strip()[:300],
                    (notes or "").strip()[:4000],
                    _persona_json(stats, {}),
                    _persona_json(samples, []),
                    1 if onboarded else 0,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"persona {slug} already exists") from exc
    return persona(slug)


def update_persona(key, fields):
    allowed = {
        "name", "card", "kind", "source", "source_ref", "traits", "interests",
        "keywords", "tone", "avoid", "notes", "stats", "samples", "onboarded",
    }
    clean = {k: v for k, v in fields.items() if k in allowed}
    if "name" in clean:
        if clean["name"] is not None and not isinstance(clean["name"], str):
            raise ValueError("name must be text")
        clean["name"] = " ".join((clean["name"] or "").split())[:80]
        if not clean["name"]:
            raise ValueError("name required")
    if clean.get("kind") not in (None, "self", "friend"):
        raise ValueError("bad kind")
    if not clean:
        raise ValueError("nothing to update")
    if not persona(key):
        raise ValueError("unknown persona")
    values = []
    for k, v in clean.items():
        if k in ("stats", "samples"):
            values.append(_persona_json(v, {} if k == "stats" else []))
        elif k == "onboarded":
            values.append(1 if v else 0)
        elif v is None:
            values.append("")
        elif isinstance(v, str):
            values.append(v.strip())
        else:
            raise ValueError(f"{k} must be text")
    sets = ", ".join(f"{k} = ?" for k in clean)
    with conn() as db:
        db.execute(
            f"update personas set {sets}, updated_at = current_timestamp where key = ?",
            (*values, key),
        )
    return persona(key)


def set_active_persona(key):
    row = persona(key)
    if not row:
        raise ValueError("unknown persona")
    with conn() as db:
        db.execute("update personas set active = 0 where active = 1")
        db.execute(
            "update personas set active = 1, updated_at = current_timestamp where key = ?",
            (row["key"],),
        )
    return persona(row["key"])


def delete_persona(key):
    row = persona(key)
    if not row:
        raise ValueError("unknown persona")
    if row["kind"] == "self" or row["key"] == "ahsan":
        raise ValueError("the default voice cannot be deleted")
    if row["active"]:
        set_active_persona("ahsan")
    with conn() as db:
        db.execute("delete from personas where key = ?", (row["key"],))
    return True


def lane_for_name(name):
    lowered = (name or "").lower()
    if not lowered:
        return None
    for row in lanes():
        aliases = [row["key"], row["name"], *row["aliases"].split(",")]
        if any(alias.strip().lower() and alias.strip().lower() in lowered for alias in aliases):
            return row["key"]
    return None


def set_hot(thread_id):
    set_state("hot:thread", json.dumps({
        "thread_id": thread_id,
        "ts": datetime.now(timezone.utc).isoformat(),
    }))


def hot_thread(minutes=15):
    hyper = hyper_thread()
    if hyper:
        return hyper
    raw = get_state("hot:thread")
    if not raw:
        return None
    try:
        data = json.loads(raw)
        at = datetime.fromisoformat(str(data.get("ts", "")).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    if time.time() - at.timestamp() > minutes * 60:
        return None
    return data.get("thread_id") or None


def complete_goal(thread_id, reason="manual"):
    with conn() as db:
        cur = db.execute(
            """update standing_goals
               set status = 'cleared', enabled = 0,
                   done_at = current_timestamp, done_reason = ?
               where thread_id = ? and status = 'active'""",
            (reason[:40], thread_id),
        )
        if cur.rowcount:
            return True
        existing = db.execute(
            "select status from standing_goals where thread_id = ?",
            (thread_id,),
        ).fetchone()
        if existing:
            return False
        row = db.execute(
            """select goal from proactive
               where thread_id = ? and status = 'sent'
                 and created_at > datetime('now', '-2 days')
               order by created_at desc, id desc limit 1""",
            (thread_id,),
        ).fetchone()
        if not row or not row[0]:
            return False
        db.execute(
            """insert into standing_goals
               (thread_id, goal, enabled, status, done_at, done_reason)
               values (?,?,0,'cleared',current_timestamp,?)
               on conflict(thread_id) do update set
                 goal = excluded.goal,
                 enabled = 0,
                 status = 'cleared',
                 done_at = current_timestamp,
                 done_reason = excluded.done_reason,
                 updated_at = current_timestamp""",
            (thread_id, row[0], reason[:40]),
        )
        return True


def active_goal(thread_id, hours=24):
    with conn() as db:
        row = db.execute(
            "select goal, status from standing_goals where thread_id = ?",
            (thread_id,),
        ).fetchone()
        if row:
            return row["goal"] if row["status"] == "active" else None
        row = db.execute(
            """select goal from proactive
               where thread_id = ? and status = 'sent'
                 and created_at > datetime('now', ?)
               order by created_at desc, id desc limit 1""",
            (thread_id, f"-{hours} hours"),
        ).fetchone()
        return row[0] if row else None


def save_standing_goal(thread_id, goal, enabled=True):
    goal = " ".join((goal or "").split())[:300]
    if not goal:
        raise ValueError("goal required")
    with conn() as db:
        db.execute(
            """insert into standing_goals (thread_id, goal, enabled)
               values (?, ?, ?)
               on conflict(thread_id) do update set
                 goal = excluded.goal,
                 enabled = excluded.enabled,
                 status = 'active',
                 done_at = null,
                 done_reason = null,
                 updated_at = current_timestamp""",
            (thread_id, goal, 1 if enabled else 0),
        )
    return standing_goal(thread_id)


def standing_goal(thread_id):
    with conn() as db:
        row = db.execute(
            "select * from standing_goals where thread_id = ?", (thread_id,)
        ).fetchone()
        return dict(row) if row else None


def standing_goals(enabled_only=False, active_only=False):
    query = "select * from standing_goals"
    if enabled_only:
        query += " where enabled = 1"
    if active_only:
        query += " and status = 'active'" if enabled_only else " where status = 'active'"
    query += " order by updated_at desc"
    with conn() as db:
        return [dict(row) for row in db.execute(query)]


def set_standing_enabled(thread_id, enabled):
    with conn() as db:
        db.execute(
            """update standing_goals set enabled = ?, updated_at = current_timestamp
               where thread_id = ?""",
            (1 if enabled else 0, thread_id),
        )


def delete_standing_goal(thread_id):
    with conn() as db:
        db.execute("delete from standing_goals where thread_id = ?", (thread_id,))


def clear_standing_goal(thread_id):
    with conn() as db:
        db.execute(
            """update standing_goals
               set status = 'cleared', enabled = 0, updated_at = current_timestamp
               where thread_id = ?""",
            (thread_id,),
        )


def _outbound_iso(value):
    if not value:
        return None
    text = str(value).strip()
    if "T" not in text:
        text = text.replace(" ", "T", 1)
    if not re.search(r"(Z|[+-]\d\d:\d\d)$", text):
        text += "Z"
    return text


def outbound_item(row):
    if not row:
        return None
    data = dict(row)
    return {
        "id": int(data["id"]),
        "idempotency_key": str(data.get("idempotency_key") or ""),
        "thread_id": str(data.get("thread_id") or ""),
        "thread_name": str(data.get("thread_name") or ""),
        "message": str(data.get("message") or ""),
        "approval_id": str(data.get("approval_id") or ""),
        "force": bool(data.get("force")),
        "status": str(data.get("status") or "queued"),
        "error": str(data.get("error") or ""),
        "external_id": str(data.get("external_id") or ""),
        "created_at": _outbound_iso(data.get("created_at")),
        "updated_at": _outbound_iso(data.get("updated_at")),
    }


def verify_agent_approval(approval_id, thread_id, message):
    """Verify an approval against the agent DB (default ~/.dispatch/agent/agent.db).

    Returns (ok, reason). Every approved outbound send must match an approved
    dispatch_send_dm approval for the same thread and exact message text.
    """
    approval_id = str(approval_id or "").strip()
    if not approval_id:
        return False, "approval_id required"
    agent_db = (os.environ.get("DISPATCH_AGENT_DB") or "").strip()
    path = Path(agent_db).expanduser() if agent_db else (Path.home() / ".dispatch" / "agent" / "agent.db")
    if not path.exists():
        return False, "approval database missing"
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute("select status, tool, args from approvals where id = ?", (approval_id,)).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return False, "approval could not be verified"
    if not row:
        return False, "approval not found"
    if row["status"] != "approved":
        return False, f"approval {row['status']}"
    if row["tool"] != "dispatch_send_dm":
        return False, "approval is for another tool"
    try:
        args = json.loads(row["args"] or "{}")
    except ValueError:
        return False, "approval args invalid"
    if str(args.get("thread_id") or "") != str(thread_id or ""):
        return False, "approval thread mismatch"
    if str(args.get("text") or "") != str(message or ""):
        return False, "approval message mismatch"
    return True, ""


def _outbound_text(value, name):
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    text = value.strip()
    if not text:
        raise ValueError(f"{name} required")
    return text


def enqueue_outbound(thread_id, message, approval_id="", force=False,
                     idempotency_key="", thread_name=""):
    thread_id = _outbound_text(thread_id, "thread_id")
    if len(thread_id) > 200:
        raise ValueError("thread_id too long")
    if not isinstance(message, str):
        raise ValueError("message must be text")
    if not message.strip():
        raise ValueError("message required")
    if len(message) > 2000:
        raise ValueError("message too long")
    if approval_id is None:
        approval_id = ""
    if not isinstance(approval_id, str):
        raise ValueError("approval_id must be text")
    approval_id = approval_id.strip()
    if len(approval_id) > 200:
        raise ValueError("approval_id too long")
    if thread_name is None:
        thread_name = ""
    if not isinstance(thread_name, str):
        raise ValueError("thread_name must be text")
    thread_name = thread_name.strip()[:120]
    if idempotency_key is None:
        idempotency_key = ""
    if not isinstance(idempotency_key, str):
        raise ValueError("idempotency_key must be text")
    key = idempotency_key.strip()
    if not key:
        key = uuid.uuid4().hex
    if len(key) > 200:
        raise ValueError("idempotency_key too long")
    with conn() as db:
        db.execute(
            """insert or ignore into outbound_messages
               (idempotency_key, thread_id, thread_name, message, approval_id,
                force, status)
               values (?,?,?,?,?,?, 'queued')""",
            (key, thread_id, thread_name, message, approval_id, 1 if force else 0),
        )
        row = db.execute(
            "select * from outbound_messages where idempotency_key = ?", (key,)
        ).fetchone()
    return outbound_item(row)


def _outbound_limit(limit):
    try:
        value = int(limit)
    except (TypeError, ValueError) as exc:
        raise ValueError("limit must be an integer") from exc
    if value < 1:
        raise ValueError("limit must be positive")
    return min(value, 200)


def list_outbound(limit=20):
    limit = _outbound_limit(limit)
    with conn() as db:
        rows = db.execute(
            "select * from outbound_messages order by id desc limit ?", (limit,)
        ).fetchall()
    return [outbound_item(row) for row in rows]


def get_outbound(row_id):
    if isinstance(row_id, bool):
        return None
    try:
        row_id = int(row_id)
    except (TypeError, ValueError):
        return None
    with conn() as db:
        row = db.execute(
            "select * from outbound_messages where id = ?", (row_id,)
        ).fetchone()
    return outbound_item(row)


def get_outbound_by_key(idempotency_key):
    key = str(idempotency_key or "").strip()
    if not key:
        return None
    with conn() as db:
        row = db.execute(
            "select * from outbound_messages where idempotency_key = ?", (key,)
        ).fetchone()
    return outbound_item(row)


def pending_outbound(limit=1):
    limit = _outbound_limit(limit)
    with conn() as db:
        rows = db.execute(
            """select * from outbound_messages
               where status = 'queued'
               order by created_at asc, id asc limit ?""",
            (limit,),
        ).fetchall()
    return [outbound_item(row) for row in rows]


def set_outbound_sending(row_id):
    if isinstance(row_id, bool):
        return False
    with conn() as db:
        cur = db.execute(
            """update outbound_messages
               set status = 'sending', error = '', updated_at = current_timestamp
               where id = ? and status = 'queued'""",
            (int(row_id),),
        )
        return bool(cur.rowcount)


def set_outbound_sent(row_id, external_id=""):
    if isinstance(row_id, bool):
        return False
    with conn() as db:
        cur = db.execute(
            """update outbound_messages
               set status = 'sent', external_id = ?, error = '',
                   updated_at = current_timestamp
               where id = ?""",
            (str(external_id or ""), int(row_id)),
        )
        return bool(cur.rowcount)


def set_outbound_error(row_id, error=""):
    if isinstance(row_id, bool):
        return False
    with conn() as db:
        cur = db.execute(
            """update outbound_messages
               set status = 'error', error = ?, updated_at = current_timestamp
               where id = ?""",
            (str(error or "")[:500], int(row_id)),
        )
        return bool(cur.rowcount)


def count_queued_outbound():
    with conn() as db:
        row = db.execute(
            "select count(*) from outbound_messages where status = 'queued'"
        ).fetchone()
    return int(row[0] if row else 0)


def recover_outbound_sending():
    with conn() as db:
        cur = db.execute(
            """update outbound_messages
               set status = 'error',
                   error = 'uncertain: interrupted while sending',
                   updated_at = current_timestamp
               where status = 'sending'"""
        )
        return int(cur.rowcount)


def recover_sending():
    return recover_outbound_sending()


def thread_name_for(thread_id):
    thread_id = str(thread_id or "").strip()
    if not thread_id:
        return ""
    with conn() as db:
        for sql in (
            """select thread_name from messages
               where thread_id = ? and thread_name is not null and thread_name != ''
               order by ts desc, received_at desc limit 1""",
            """select thread_name from thread_messages
               where thread_id = ? and thread_name is not null and thread_name != ''
               order by ts desc, id desc limit 1""",
        ):
            row = db.execute(sql, (thread_id,)).fetchone()
            if row and row[0]:
                return str(row[0])[:120]
    return ""


def thread_is_group(thread_id, thread_name=""):
    thread_id = str(thread_id or "").strip()
    names = [str(thread_name or "")]
    if thread_id:
        with conn() as db:
            row = db.execute(
                "select max(is_group) from messages where thread_id = ?", (thread_id,)
            ).fetchone()
            if row and row[0]:
                return True
            for sql in (
                """select thread_name from messages
                   where thread_id = ? and thread_name is not null and thread_name != ''
                   limit 1""",
                """select thread_name from thread_messages
                   where thread_id = ? and thread_name is not null and thread_name != ''
                   limit 1""",
            ):
                row = db.execute(sql, (thread_id,)).fetchone()
                if row and row[0]:
                    names.append(str(row[0]))
    return any("," in name for name in names if name)
