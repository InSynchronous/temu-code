"""SQLite store for the TemuBot agent runtime."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager

from . import config
from .util import iso, json_dump, json_load, new_code, now, parse_iso

_WAL_READY = set()
_LOCK = threading.RLock()


@contextmanager
def conn():
    path = config.db_path()
    config.ensure_dirs()
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("pragma busy_timeout=5000")
    key = str(path)
    if key not in _WAL_READY:
        with _LOCK:
            if key not in _WAL_READY:
                try:
                    db.execute("pragma journal_mode=wal").fetchone()
                    _WAL_READY.add(key)
                except sqlite3.Error:
                    pass
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


SCHEMA = """
create table if not exists state (
  key text primary key,
  value text not null,
  updated_at text default current_timestamp
);
create table if not exists messages (
  id integer primary key autoincrement,
  conversation_id text not null,
  role text not null,
  text text not null,
  channel text not null default 'webchat',
  run_id integer,
  external_id text,
  meta text not null default '{}',
  created_at text not null
);
create table if not exists inbound_messages (
  id integer primary key autoincrement,
  channel text not null,
  external_id text not null,
  conversation_id text not null,
  sender text not null,
  text text not null,
  message_id integer,
  created_at text not null,
  unique(channel, external_id)
);
create table if not exists runs (
  id integer primary key autoincrement,
  session_id text not null default 'main',
  trigger_message_id integer,
  source_conversation_id text not null default 'webchat:main',
  source_channel text not null default 'webchat',
  prompt text not null,
  status text not null default 'queued',
  transcript text not null default '[]',
  pending text not null default '',
  error text not null default '',
  stop_requested integer not null default 0,
  lease_until text,
  attempts integer not null default 0,
  created_at text not null,
  started_at text,
  finished_at text
);
create table if not exists processes (
  id integer primary key autoincrement,
  command text not null,
  cwd text not null,
  pid integer,
  status text not null default 'running',
  exit_code integer,
  log_path text not null default '',
  created_at text not null,
  finished_at text
);
create table if not exists jobs (
  id integer primary key autoincrement,
  run_id integer,
  kind text not null,
  input text not null default '{}',
  status text not null default 'queued',
  result text not null default '',
  error text not null default '',
  idempotency_key text unique,
  attempts integer not null default 0,
  lease_until text,
  created_at text not null,
  updated_at text not null
);
create table if not exists agent_events (
  id integer primary key autoincrement,
  run_id integer,
  job_id integer,
  kind text not null,
  text text not null default '',
  data text not null default '{}',
  created_at text not null
);
create table if not exists coding_messages (
  id integer primary key autoincrement,
  job_id integer not null,
  role text not null,
  kind text not null default 'note',
  text text not null default '',
  turn integer not null default 0,
  created_at text not null
);
create index if not exists idx_coding_messages_job on coding_messages(job_id, id);
create table if not exists approvals (
  id text primary key,
  code text not null,
  run_id integer,
  job_id integer,
  tool text not null,
  args text not null default '{}',
  payload_hash text not null,
  summary text not null default '',
  risk text not null default 'R2',
  status text not null default 'pending',
  decision text not null default '',
  created_at text not null,
  expires_at text not null,
  resolved_at text
);
create table if not exists memories (
  id integer primary key autoincrement,
  content text not null,
  scope text not null default 'owner',
  source text not null default '',
  created_at text not null,
  updated_at text not null
);
create virtual table if not exists memories_fts using fts5(content, content='memories', content_rowid='id');
create trigger if not exists memories_ai after insert on memories begin
  insert into memories_fts(rowid, content) values (new.id, new.content);
end;
create trigger if not exists memories_ad after delete on memories begin
  insert into memories_fts(memories_fts, rowid, content) values('delete', old.id, old.content);
end;
create trigger if not exists memories_au after update on memories begin
  insert into memories_fts(memories_fts, rowid, content) values('delete', old.id, old.content);
  insert into memories_fts(rowid, content) values (new.id, new.content);
end;
create table if not exists reminders (
  id integer primary key autoincrement,
  text text not null,
  due_at text not null,
  status text not null default 'pending',
  created_at text not null,
  fired_at text
);
create table if not exists routines (
  id integer primary key autoincrement,
  name text not null,
  prompt text not null,
  schedule text not null,
  enabled integer not null default 1,
  last_run_at text,
  next_run_at text,
  created_at text not null
);
create table if not exists mcp_servers (
  name text primary key,
  transport text not null default 'stdio',
  command text not null default '',
  args text not null default '[]',
  env text not null default '{}',
  url text not null default '',
  headers text not null default '{}',
  enabled integer not null default 1,
  status text not null default 'unchecked',
  error text not null default '',
  created_at text not null,
  updated_at text not null
);
create table if not exists mcp_tools (
  server text not null,
  name text not null,
  description text not null default '',
  schema text not null default '{}',
  schema_hash text not null default '',
  risk text not null default 'R2',
  enabled integer not null default 1,
  updated_at text not null,
  primary key(server, name)
);
create table if not exists audit_log (
  id integer primary key autoincrement,
  run_id integer,
  job_id integer,
  tool text not null,
  args text not null default '{}',
  risk text not null default '',
  decision text not null default '',
  approval_id text not null default '',
  result text not null default '',
  error text not null default '',
  duration_ms integer not null default 0,
  created_at text not null
);
create table if not exists outbox (
  id integer primary key autoincrement,
  channel text not null,
  conversation_id text not null,
  text text not null,
  media text not null default '{}',
  idempotency_key text not null unique,
  status text not null default 'queued',
  attempts integer not null default 0,
  error text not null default '',
  external_id text not null default '',
  created_at text not null,
  updated_at text not null
);
create table if not exists conversations (
  id text primary key,
  title text not null default '',
  channel text not null default 'webchat',
  pinned integer not null default 0,
  archived integer not null default 0,
  created_at text not null,
  updated_at text not null
);
create table if not exists secretary_inbox (
  id integer primary key autoincrement,
  update_id text not null unique,
  chat_id text not null,
  user_id text not null,
  username text not null default '',
  display_name text not null default '',
  text text not null,
  status text not null default 'queued',
  error text not null default '',
  created_at text not null,
  started_at text,
  finished_at text
);
create index if not exists idx_secretary_inbox_status on secretary_inbox(status, id);
create index if not exists idx_secretary_inbox_user on secretary_inbox(user_id, created_at);
create table if not exists secretary_messages (
  id integer primary key autoincrement,
  chat_id text not null,
  user_id text not null default '',
  username text not null default '',
  display_name text not null default '',
  role text not null,
  text text not null,
  created_at text not null
);
create index if not exists idx_secretary_messages_chat on secretary_messages(chat_id, id);
create table if not exists secretary_notes (
  id integer primary key autoincrement,
  user_id text not null,
  username text not null default '',
  display_name text not null default '',
  text text not null,
  created_at text not null
);
create table if not exists secretary_peers (
  user_id text primary key,
  username text not null default '',
  display_name text not null default '',
  first_seen text not null,
  last_seen text not null
);
create index if not exists idx_secretary_peers_first_seen on secretary_peers(first_seen);
"""


def init():
    config.ensure_dirs()
    with conn() as db:
        db.executescript(SCHEMA)
        outbox_cols = {row["name"] for row in db.execute("pragma table_info(outbox)").fetchall()}
        if "media" not in outbox_cols:
            db.execute("alter table outbox add column media text not null default '{}'")
        mcp_cols = {row["name"] for row in db.execute("pragma table_info(mcp_servers)").fetchall()}
        if "headers" not in mcp_cols:
            db.execute("alter table mcp_servers add column headers text not null default '{}'")
        stamp = iso()
        db.execute(
            """insert or ignore into conversations (id, title, channel, pinned, archived, created_at, updated_at)
               select distinct conversation_id,
                      case when conversation_id = 'webchat:main' then 'Main thread' else '' end,
                      coalesce(max(channel), 'webchat'), 0, 0, ?, ?
               from messages group by conversation_id""",
            (stamp, stamp),
        )
        db.execute(
            """insert or ignore into conversations (id, title, channel, pinned, archived, created_at, updated_at)
               select distinct source_conversation_id,
                      case when source_conversation_id = 'webchat:main' then 'Main thread' else '' end,
                      coalesce(max(source_channel), 'webchat'), 0, 0, ?, ?
               from runs group by source_conversation_id""",
            (stamp, stamp),
        )
        db.execute(
            """insert or ignore into conversations (id, title, channel, pinned, archived, created_at, updated_at)
               values ('webchat:main', 'Main thread', 'webchat', 0, 0, ?, ?)""",
            (stamp, stamp),
        )
        db.execute(
            "update conversations set title = 'Main thread' where id = 'webchat:main' and (title is null or title = '')"
        )
        try:
            config.token_path().chmod(0o600)
        except OSError:
            pass
    recover_interrupted()


def recover_interrupted():
    stamp = iso()
    with conn() as db:
        db.execute(
            "update runs set status = 'queued', lease_until = null, error = 'recovered after restart' where status = 'running'"
        )
        db.execute(
            "update jobs set status = 'queued', lease_until = null, updated_at = ? where status = 'running'",
            (stamp,),
        )
        db.execute(
            "update outbox set status = 'error', error = 'uncertain: interrupted while sending', updated_at = ? where status = 'sending'",
            (stamp,),
        )
        db.execute(
            "update approvals set status = 'expired', resolved_at = ? where status = 'pending' and expires_at < ?",
            (stamp, stamp),
        )


# ---- generic helpers -------------------------------------------------------

def get_state(key, default=None):
    with conn() as db:
        row = db.execute("select value from state where key = ?", (key,)).fetchone()
        return row[0] if row else default


def set_state(key, value):
    with conn() as db:
        db.execute(
            """insert into state (key, value, updated_at) values (?,?,?)
               on conflict(key) do update set value = excluded.value, updated_at = excluded.updated_at""",
            (key, str(value), iso()),
        )


def add_event(run_id=None, job_id=None, kind="info", text="", data=None):
    with conn() as db:
        cur = db.execute(
            "insert into agent_events (run_id, job_id, kind, text, data, created_at) values (?,?,?,?,?,?)",
            (run_id, job_id, kind, (text or "")[:2000], json_dump(data or {}), iso()),
        )
        return cur.lastrowid


def list_events(after=0, limit=100, tail=False):
    limit = max(1, min(int(limit or 100), 500))
    after = max(0, int(after or 0))
    with conn() as db:
        if tail and after == 0:
            rows = db.execute(
                "select * from (select * from agent_events order by id desc limit ?) order by id asc",
                (limit,),
            ).fetchall()
        else:
            rows = db.execute(
                "select * from agent_events where id > ? order by id asc limit ?",
                (after, limit),
            ).fetchall()
    return [event_public(row) for row in rows]


def event_public(row):
    return {
        "id": row["id"],
        "run_id": row["run_id"],
        "job_id": row["job_id"],
        "kind": row["kind"],
        "text": row["text"] or "",
        "data": json_load(row["data"], {}),
        "created_at": row["created_at"],
    }


# ---- conversations ---------------------------------------------------------

def _title_from_text(text, limit=72):
    clean = " ".join((text or "").split())
    if not clean:
        return ""
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1].rstrip() + "…"


def _touch_conversation(db, conversation_id, channel="webchat", stamp=None, owner_text=None):
    conversation_id = str(conversation_id or "").strip()
    if not conversation_id:
        return
    stamp = stamp or iso()
    channel = str(channel or "webchat")
    row = db.execute("select id, title from conversations where id = ?", (conversation_id,)).fetchone()
    if not row:
        title = "Main thread" if conversation_id == "webchat:main" else _title_from_text(owner_text)
        db.execute(
            """insert into conversations (id, title, channel, pinned, archived, created_at, updated_at)
               values (?,?,?,0,0,?,?)""",
            (conversation_id, title, channel, stamp, stamp),
        )
        return
    if owner_text and conversation_id != "webchat:main" and not (row["title"] or "").strip():
        db.execute(
            "update conversations set title = ?, updated_at = ? where id = ?",
            (_title_from_text(owner_text), stamp, conversation_id),
        )
    else:
        db.execute("update conversations set updated_at = ? where id = ?", (stamp, conversation_id))


def _conversation_item(db, row):
    conv_id = row["id"]
    title = (row["title"] or "").strip()
    if not title:
        first = db.execute(
            "select text from messages where conversation_id = ? and role = 'owner' order by id asc limit 1",
            (conv_id,),
        ).fetchone()
        title = _title_from_text(first["text"]) if first else ""
    if not title:
        title = "Main thread" if conv_id == "webchat:main" else "New session"
    last = db.execute(
        "select role, text, created_at, channel from messages where conversation_id = ? order by id desc limit 1",
        (conv_id,),
    ).fetchone()
    count = db.execute("select count(*) from messages where conversation_id = ?", (conv_id,)).fetchone()[0]
    active = db.execute(
        """select id, status, prompt, created_at from runs
           where source_conversation_id = ? and status in ('queued', 'running', 'waiting_approval')
           order by id desc limit 1""",
        (conv_id,),
    ).fetchone()
    pending = db.execute(
        """select count(*) from approvals a join runs r on r.id = a.run_id
           where r.source_conversation_id = ? and a.status = 'pending'""",
        (conv_id,),
    ).fetchone()[0]
    return {
        "id": conv_id,
        "title": title[:120],
        "channel": row["channel"] or "webchat",
        "pinned": bool(row["pinned"]),
        "archived": bool(row["archived"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "last_message": (last["text"] or "")[:160] if last else "",
        "last_message_at": last["created_at"] if last else None,
        "last_role": last["role"] if last else "",
        "message_count": int(count),
        "pending_approvals": int(pending),
        "active_run": {
            "id": active["id"], "status": active["status"], "prompt": active["prompt"][:160],
            "created_at": active["created_at"],
        } if active else None,
    }


def list_conversations(include_archived=False, limit=100):
    limit = max(1, min(int(limit or 100), 300))
    with conn() as db:
        if include_archived:
            rows = db.execute(
                "select * from conversations order by pinned desc, updated_at desc, created_at desc limit ?",
                (limit,),
            ).fetchall()
        else:
            rows = db.execute(
                """select * from conversations where archived = 0
                   order by pinned desc, updated_at desc, created_at desc limit ?""",
                (limit,),
            ).fetchall()
        return [_conversation_item(db, row) for row in rows]


def get_conversation(conversation_id):
    with conn() as db:
        row = db.execute("select * from conversations where id = ?", (str(conversation_id),)).fetchone()
        return _conversation_item(db, row) if row else None


def create_conversation(title="", channel="webchat"):
    stamp = iso()
    channel = str(channel or "webchat")
    conversation_id = f"webchat:{uuid.uuid4().hex[:12]}"
    with conn() as db:
        db.execute(
            """insert into conversations (id, title, channel, pinned, archived, created_at, updated_at)
               values (?,?,?,0,0,?,?)""",
            (conversation_id, _title_from_text(title, 120), channel, stamp, stamp),
        )
        row = db.execute("select * from conversations where id = ?", (conversation_id,)).fetchone()
        return _conversation_item(db, row)


def update_conversation(conversation_id, title=None, pinned=None, archived=None):
    with conn() as db:
        row = db.execute("select * from conversations where id = ?", (str(conversation_id),)).fetchone()
        if not row:
            return None
        sets, args = [], []
        if title is not None:
            sets.append("title = ?")
            args.append(_title_from_text(title, 120))
        if pinned is not None:
            sets.append("pinned = ?")
            args.append(1 if pinned else 0)
        if archived is not None:
            sets.append("archived = ?")
            args.append(1 if archived else 0)
        if sets:
            args.append(str(conversation_id))
            db.execute(f"update conversations set {', '.join(sets)} where id = ?", args)
        updated = db.execute("select * from conversations where id = ?", (str(conversation_id),)).fetchone()
        return _conversation_item(db, updated)


# ---- messages --------------------------------------------------------------

def add_message(conversation_id, role, text, channel="webchat", run_id=None, external_id=None, meta=None):
    stamp = iso()
    with conn() as db:
        cur = db.execute(
            """insert into messages (conversation_id, role, text, channel, run_id, external_id, meta, created_at)
               values (?,?,?,?,?,?,?,?)""",
            (conversation_id, role, (text or "")[:8000], channel, run_id, external_id, json_dump(meta or {}), stamp),
        )
        _touch_conversation(db, conversation_id, channel, stamp, owner_text=text if role == "owner" else None)
        return cur.lastrowid


def message_public(row):
    return {
        "id": row["id"],
        "conversation_id": row["conversation_id"],
        "role": row["role"],
        "text": row["text"] or "",
        "created_at": row["created_at"],
        "channel": row["channel"],
        "run_id": row["run_id"],
        "meta": json_load(row["meta"], {}),
    }


def list_messages(conversation_id=None, after=0, limit=100, session_limit=200):
    with conn() as db:
        if conversation_id:
            rows = db.execute(
                "select * from messages where conversation_id = ? and id > ? order by id asc limit ?",
                (conversation_id, max(0, int(after or 0)), max(1, min(int(limit or 100), 500))),
            ).fetchall()
        else:
            rows = db.execute(
                "select * from messages where id > ? order by id desc limit ?", (max(0, int(after or 0)), session_limit)
            ).fetchall()
            rows = list(reversed(rows))
    return [message_public(row) for row in rows]


def recent_messages(limit=20, conversation_id=None, after=0):
    with conn() as db:
        if conversation_id:
            rows = db.execute(
                "select * from messages where conversation_id = ? and id > ? order by id desc limit ?",
                (conversation_id, int(after or 0), int(limit)),
            ).fetchall()
        else:
            rows = db.execute("select * from messages order by id desc limit ?", (int(limit),)).fetchall()
    return [message_public(row) for row in reversed(rows)]


def latest_message_id(conversation_id):
    with conn() as db:
        row = db.execute(
            "select max(id) from messages where conversation_id = ?",
            (str(conversation_id),),
        ).fetchone()
    return int(row[0] or 0)


def latest_run_id(conversation_id):
    with conn() as db:
        row = db.execute(
            "select max(id) from runs where source_conversation_id = ?",
            (str(conversation_id),),
        ).fetchone()
    return int(row[0] or 0)


def run_has_agent_message(run_id):
    with conn() as db:
        row = db.execute(
            "select 1 from messages where run_id = ? and role = 'agent' limit 1",
            (int(run_id),),
        ).fetchone()
    return bool(row)


def record_inbound(channel, external_id, conversation_id, sender, text, meta=None):
    """Store an inbound message once; returns (message_id, duplicate)."""
    stamp = iso()
    with conn() as db:
        existing = db.execute(
            "select message_id from inbound_messages where channel = ? and external_id = ?",
            (channel, str(external_id)),
        ).fetchone()
        if existing:
            return existing["message_id"], True
        cur = db.execute(
            "insert into inbound_messages (channel, external_id, conversation_id, sender, text, created_at) values (?,?,?,?,?,?)",
            (channel, str(external_id), conversation_id, sender, (text or "")[:8000], stamp),
        )
        inbound_id = cur.lastrowid
        message_meta = {"inbound_id": inbound_id}
        if isinstance(meta, dict):
            message_meta.update(meta)
        msg = db.execute(
            "insert into messages (conversation_id, role, text, channel, external_id, meta, created_at) values (?,?,?,?,?,?,?)",
            (conversation_id, "owner", (text or "")[:8000], channel, str(external_id), json_dump(message_meta), stamp),
        )
        message_id = msg.lastrowid
        db.execute("update inbound_messages set message_id = ? where id = ?", (message_id, inbound_id))
        _touch_conversation(db, conversation_id, channel, stamp, owner_text=text)
        return message_id, False


# ---- runs ------------------------------------------------------------------

def create_run(prompt, trigger_message_id=None, conversation_id="webchat:main", channel="webchat", session_id="main", run_id=None):
    stamp = iso()
    with conn() as db:
        _touch_conversation(db, conversation_id, channel, stamp)
        if run_id:
            db.execute(
                """insert into runs (id, session_id, trigger_message_id, source_conversation_id, source_channel, prompt, status, created_at)
                   values (?,?,?,?,?,?,'queued',?)""",
                (run_id, session_id, trigger_message_id, conversation_id, channel, prompt[:16000], stamp),
            )
            return run_id
        cur = db.execute(
            """insert into runs (session_id, trigger_message_id, source_conversation_id, source_channel, prompt, status, created_at)
               values (?,?,?,?,?,'queued',?)""",
            (session_id, trigger_message_id, conversation_id, channel, prompt[:16000], stamp),
        )
        return cur.lastrowid


def run_public(row, include_private=False):
    item = {
        "id": row["id"],
        "status": row["status"],
        "prompt": (row["prompt"] or "")[:500],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "finished_at": row["finished_at"],
        "error": row["error"] or "",
        "source_channel": row["source_channel"],
        "source_conversation_id": row["source_conversation_id"],
    }
    if include_private:
        item["transcript"] = json_load(row["transcript"], [])
        item["pending"] = json_load(row["pending"], {}) if row["pending"] else {}
        item["attempts"] = row["attempts"]
    return item


def get_run(run_id, include_private=False):
    with conn() as db:
        row = db.execute("select * from runs where id = ?", (run_id,)).fetchone()
    return run_public(row, include_private) if row else None


def get_run_row(run_id):
    with conn() as db:
        row = db.execute("select * from runs where id = ?", (run_id,)).fetchone()
    return dict(row) if row else None


def list_runs(limit=20):
    with conn() as db:
        rows = db.execute("select * from runs order by id desc limit ?", (max(1, min(int(limit or 20), 200)),)).fetchall()
    return [run_public(row) for row in rows]


def claim_run():
    stamp = iso()
    with conn() as db:
        row = db.execute(
            """select * from runs
               where status = 'queued'
                 and (lease_until is null or lease_until = '' or lease_until <= ?)
               order by id asc limit 1""",
            (stamp,),
        ).fetchone()
        if not row:
            return None
        # Serialize the main session: do not start another run while one is active.
        active = db.execute(
            "select 1 from runs where status = 'running' and id != ? limit 1",
            (row["id"],),
        ).fetchone()
        if active:
            return None
        cur = db.execute(
            """update runs set status = 'running', started_at = coalesce(started_at, ?),
                      attempts = attempts + 1, error = '', lease_until = null
               where id = ? and status = 'queued'
                 and (lease_until is null or lease_until = '' or lease_until <= ?)""",
            (stamp, row["id"], stamp),
        )
        if not cur.rowcount:
            return None
        return get_run_row(row["id"])


def update_run(run_id, **fields):
    allowed = {"status", "transcript", "pending", "error", "stop_requested", "finished_at", "lease_until", "prompt"}
    sets = []
    args = []
    for key, value in fields.items():
        if key not in allowed:
            continue
        if key in ("transcript", "pending") and not isinstance(value, str):
            value = json_dump(value)
        sets.append(f"{key} = ?")
        args.append(value)
    if not sets:
        return
    args.append(run_id)
    with conn() as db:
        db.execute(f"update runs set {', '.join(sets)} where id = ?", args)


def request_stop_run(run_id):
    with conn() as db:
        db.execute("update runs set stop_requested = 1 where id = ?", (run_id,))


def cancel_conversation_runs(conversation_id, reason="context cleared"):
    """Cancel queued/running/waiting runs and deny their pending approvals."""
    stamp = iso()
    with conn() as db:
        rows = db.execute(
            """select id from runs
               where source_conversation_id = ?
                 and status in ('queued', 'running', 'waiting_approval')""",
            (str(conversation_id),),
        ).fetchall()
        run_ids = [int(row["id"]) for row in rows]
        if not run_ids:
            return {"runs": 0, "approvals": 0, "run_ids": []}
        placeholders = ",".join("?" for _ in run_ids)
        db.execute(
            f"""update runs set status = 'cancelled', stop_requested = 1,
                       finished_at = ?, error = ?
                where id in ({placeholders})""",
            [stamp, str(reason)[:200], *run_ids],
        )
        approvals = db.execute(
            f"""update approvals set status = 'denied', decision = ?, resolved_at = ?
                where status = 'pending' and run_id in ({placeholders})""",
            [str(reason)[:40], stamp, *run_ids],
        ).rowcount
        for run_id in run_ids:
            db.execute(
                """insert into agent_events (run_id, kind, text, data, created_at)
                   values (?,?,?,?,?)""",
                (run_id, "run_cancelled", f"run {run_id} cancelled: {reason}",
                 json_dump({"reason": reason, "conversation_id": str(conversation_id)}), stamp),
            )
    return {"runs": len(run_ids), "approvals": int(approvals), "run_ids": run_ids}


def request_stop_all():
    stamp = iso()
    with conn() as db:
        runs = db.execute("update runs set stop_requested = 1 where status in ('queued','running','waiting_approval')").rowcount
        jobs = db.execute("update jobs set status = 'cancelled', updated_at = ? where status in ('queued','running')", (stamp,)).rowcount
        db.execute(
            "update approvals set status = 'denied', decision = 'stopped by owner', resolved_at = ? where status = 'pending'",
            (stamp,),
        )
    return runs, jobs


# ---- approvals -------------------------------------------------------------

def approval_public(row):
    return {
        "id": row["id"],
        "code": row["code"],
        "status": row["status"],
        "tool": row["tool"],
        "summary": row["summary"] or "",
        "args": json_load(row["args"], {}),
        "risk": row["risk"],
        "run_id": row["run_id"],
        "job_id": row["job_id"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "resolved_at": row["resolved_at"],
    }


def approval_row(row):
    if not row:
        return None
    out = dict(row)
    out["args"] = json_load(row["args"], {})
    out["payload_hash"] = row["payload_hash"]
    return out


def create_approval(run_id, job_id, tool, args, risk, summary, ttl_seconds):
    from .util import new_code  # local avoid cycles
    from datetime import timedelta
    stamp = now()
    expires = stamp + timedelta(seconds=int(ttl_seconds))
    ident = "ap_" + hashlib.sha1(f"{stamp.timestamp()}|{new_code(10)}".encode()).hexdigest()[:16]
    payload = json_dump(args)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    with conn() as db:
        code = None
        for _ in range(10):
            candidate = new_code(4)
            exists = db.execute("select 1 from approvals where code = ? and status = 'pending'", (candidate,)).fetchone()
            if not exists:
                code = candidate
                break
        code = code or new_code(5)
        db.execute(
            """insert into approvals (id, code, run_id, job_id, tool, args, payload_hash, summary, risk, status, created_at, expires_at)
               values (?,?,?,?,?,?,?,?,?,'pending',?,?)""",
            (ident, code, run_id, job_id, tool, payload, digest, summary[:1000], risk, iso(stamp), iso(expires)),
        )
        row = db.execute("select * from approvals where id = ?", (ident,)).fetchone()
    return approval_row(row)


def list_approvals(status=None, limit=50):
    with conn() as db:
        if status:
            rows = db.execute("select * from approvals where status = ? order by created_at desc limit ?", (status, limit)).fetchall()
        else:
            rows = db.execute("select * from approvals order by created_at desc limit ?", (limit,)).fetchall()
    return [approval_public(row) for row in rows]


def get_approval(ident=None, code=None):
    with conn() as db:
        if ident:
            row = db.execute("select * from approvals where id = ?", (ident,)).fetchone()
        elif code:
            row = db.execute("select * from approvals where upper(code) = upper(?) order by created_at desc limit 1", (code,)).fetchone()
        else:
            row = None
    return approval_row(row) if row else None


def pending_approvals():
    with conn() as db:
        rows = db.execute("select * from approvals where status = 'pending' order by created_at asc").fetchall()
    return [approval_row(row) for row in rows]


def resolve_approval(ident, decision, resolver="owner"):
    stamp = iso()
    with conn() as db:
        row = db.execute("select * from approvals where id = ?", (ident,)).fetchone()
        if not row:
            return None
        if row["status"] != "pending":
            return approval_row(row)
        if parse_iso(row["expires_at"]) and parse_iso(row["expires_at"]) < parse_iso(stamp):
            db.execute("update approvals set status = 'expired', resolved_at = ? where id = ?", (stamp, ident))
            return approval_row(db.execute("select * from approvals where id = ?", (ident,)).fetchone())
        if decision == "approve":
            actual_hash = hashlib.sha256((row["args"] or "{}").encode()).hexdigest()
            if actual_hash != row["payload_hash"]:
                db.execute(
                    "update approvals set status = 'denied', decision = 'payload changed', resolved_at = ? where id = ? and status = 'pending'",
                    (stamp, ident),
                )
                updated = db.execute("select * from approvals where id = ?", (ident,)).fetchone()
                return approval_row(updated)
        status = "approved" if decision == "approve" else "denied"
        db.execute(
            "update approvals set status = ?, decision = ?, resolved_at = ? where id = ? and status = 'pending'",
            (status, decision[:40], stamp, ident),
        )
        updated = db.execute("select * from approvals where id = ?", (ident,)).fetchone()
    return approval_row(updated)


def expire_approvals():
    stamp = iso()
    with conn() as db:
        cur = db.execute(
            "update approvals set status = 'expired', resolved_at = ? where status = 'pending' and expires_at < ?",
            (stamp, stamp),
        )
        return cur.rowcount


# ---- memory ----------------------------------------------------------------

def memory_public(row):
    return {
        "id": row["id"],
        "content": row["content"],
        "scope": row["scope"],
        "source": row["source"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def add_memory(content, scope="owner", source=""):
    content = " ".join((content or "").split())
    if not content:
        raise ValueError("memory content is required")
    stamp = iso()
    with conn() as db:
        cur = db.execute(
            "insert into memories (content, scope, source, created_at, updated_at) values (?,?,?,?,?)",
            (content[:2000], (scope or "owner")[:40], (source or "")[:200], stamp, stamp),
        )
        row = db.execute("select * from memories where id = ?", (cur.lastrowid,)).fetchone()
    return memory_public(row)


def _fts_tokens(query, max_tokens=10):
    import re as _re
    stop = {
        "the", "and", "for", "with", "that", "this", "from", "have", "what",
        "when", "where", "your", "about", "just", "like", "know", "can", "you",
        "are", "was", "were", "will", "would", "could", "should", "into", "not",
        "but", "his", "her", "him", "she", "they", "them", "been", "being",
    }
    raw = _re.findall(r"[A-Za-z0-9_]{2,}", str(query or "").lower())
    seen = set()
    out = []
    for token in raw:
        if token in stop or token in seen:
            continue
        seen.add(token)
        out.append(token)
        if len(out) >= max_tokens:
            break
    return out


def list_memories(query="", limit=50):
    limit = max(1, min(int(limit or 50), 200))
    with conn() as db:
        cleaned = (query or "").strip()
        if cleaned:
            tokens = _fts_tokens(cleaned)
            fts_query = " OR ".join(f'"{tok}"' for tok in tokens) if tokens else ""
            rows = []
            if fts_query:
                try:
                    rows = db.execute(
                        """select m.* from memories m
                           join memories_fts f on f.rowid = m.id
                           where memories_fts match ? order by rank limit ?""",
                        (fts_query, limit),
                    ).fetchall()
                except sqlite3.Error:
                    rows = []
            if not rows:
                try:
                    rows = db.execute(
                        """select m.* from memories m
                           join memories_fts f on f.rowid = m.id
                           where memories_fts match ? order by rank limit ?""",
                        (cleaned, limit),
                    ).fetchall()
                except sqlite3.Error:
                    rows = []
            if not rows and tokens:
                clauses = " or ".join("content like ?" for _ in tokens)
                rows = db.execute(
                    f"select * from memories where {clauses} order by id desc limit ?",
                    [*(f"%{tok}%" for tok in tokens), limit],
                ).fetchall()
            elif not rows:
                rows = db.execute(
                    "select * from memories where content like ? order by id desc limit ?",
                    (f"%{cleaned}%", limit),
                ).fetchall()
        else:
            rows = db.execute("select * from memories order by id desc limit ?", (limit,)).fetchall()
    return [memory_public(row) for row in rows]


def delete_memory(item_id):
    with conn() as db:
        cur = db.execute("delete from memories where id = ?", (int(item_id),))
        return bool(cur.rowcount)


# ---- reminders -------------------------------------------------------------

def reminder_public(row):
    return {
        "id": row["id"],
        "text": row["text"],
        "due_at": row["due_at"],
        "status": row["status"],
        "created_at": row["created_at"],
        "fired_at": row["fired_at"],
    }


def add_reminder(text, due_at):
    text = (text or "").strip()
    if not text or not due_at:
        raise ValueError("reminder text and due_at are required")
    with conn() as db:
        cur = db.execute(
            "insert into reminders (text, due_at, status, created_at) values (?,?,'pending',?)",
            (text[:1000], iso(due_at), iso()),
        )
        row = db.execute("select * from reminders where id = ?", (cur.lastrowid,)).fetchone()
    return reminder_public(row)


def list_reminders(limit=50):
    with conn() as db:
        rows = db.execute(
            """select * from reminders
               order by case when status = 'pending' then 0 else 1 end,
                        case when status = 'pending' then due_at end asc,
                        case when status != 'pending' then coalesce(fired_at, created_at) end desc,
                        id desc
               limit ?""",
            (max(1, min(int(limit or 50), 200)),),
        ).fetchall()
    return [reminder_public(row) for row in rows]


def cancel_reminder(item_id):
    with conn() as db:
        cur = db.execute("update reminders set status = 'cancelled' where id = ? and status = 'pending'", (int(item_id),))
        return bool(cur.rowcount)


def due_reminders():
    with conn() as db:
        rows = db.execute(
            "select * from reminders where status = 'pending' and due_at <= ? order by due_at asc limit 20",
            (iso(),),
        ).fetchall()
    return [reminder_public(row) for row in rows]


def mark_reminder_fired(item_id):
    with conn() as db:
        db.execute("update reminders set status = 'done', fired_at = ? where id = ?", (iso(), int(item_id)))


# ---- routines --------------------------------------------------------------

def routine_public(row):
    return {
        "id": row["id"],
        "name": row["name"],
        "prompt": row["prompt"],
        "schedule": row["schedule"],
        "enabled": bool(row["enabled"]),
        "last_run_at": row["last_run_at"],
        "next_run_at": row["next_run_at"],
        "created_at": row["created_at"],
    }


def add_routine(name, prompt, schedule, next_run_at, enabled=True):
    with conn() as db:
        cur = db.execute(
            "insert into routines (name, prompt, schedule, enabled, next_run_at, created_at) values (?,?,?,?,?,?)",
            (name[:120], prompt[:4000], schedule[:120], 1 if enabled else 0, iso(next_run_at) if next_run_at else None, iso()),
        )
        row = db.execute("select * from routines where id = ?", (cur.lastrowid,)).fetchone()
    return routine_public(row)


def list_routines():
    with conn() as db:
        rows = db.execute("select * from routines order by id asc").fetchall()
    return [routine_public(row) for row in rows]


def get_routine(item_id):
    with conn() as db:
        row = db.execute("select * from routines where id = ?", (int(item_id),)).fetchone()
    return routine_public(row) if row else None


def delete_routine(item_id):
    with conn() as db:
        cur = db.execute("delete from routines where id = ?", (int(item_id),))
        return bool(cur.rowcount)


def due_routines():
    with conn() as db:
        rows = db.execute(
            "select * from routines where enabled = 1 and next_run_at is not null and next_run_at <= ? order by next_run_at asc limit 10",
            (iso(),),
        ).fetchall()
    return [routine_public(row) for row in rows]


def find_routine_by_name(name):
    with conn() as db:
        row = db.execute("select * from routines where name = ? order by id asc limit 1", (name,)).fetchone()
    return routine_public(row) if row else None


def update_routine(item_id, **fields):
    allowed = {"name", "prompt", "schedule", "last_run_at", "next_run_at", "enabled"}
    sets, args = [], []
    for key, value in fields.items():
        if key in allowed:
            sets.append(f"{key} = ?")
            args.append(1 if key == "enabled" and value else (0 if key == "enabled" else value))
    if not sets:
        return
    args.append(int(item_id))
    with conn() as db:
        db.execute(f"update routines set {', '.join(sets)} where id = ?", args)


# ---- local shell processes -------------------------------------------------

def process_public(row):
    return {
        "id": row["id"],
        "command": row["command"],
        "cwd": row["cwd"],
        "pid": row["pid"],
        "status": row["status"],
        "exit_code": row["exit_code"],
        "log_path": row["log_path"] or "",
        "created_at": row["created_at"],
        "finished_at": row["finished_at"],
    }


def add_process(command, cwd, pid, log_path):
    with conn() as db:
        cur = db.execute(
            """insert into processes (command, cwd, pid, status, log_path, created_at)
               values (?,?,?,'running',?,?)""",
            (command[:4000], cwd, int(pid), log_path, iso()),
        )
        row = db.execute("select * from processes where id = ?", (cur.lastrowid,)).fetchone()
    return process_public(row)


def get_process(item_id):
    with conn() as db:
        row = db.execute("select * from processes where id = ?", (int(item_id),)).fetchone()
    return process_public(row) if row else None


def list_processes(limit=20):
    with conn() as db:
        rows = db.execute(
            "select * from processes order by id desc limit ?",
            (max(1, min(int(limit or 20), 100)),),
        ).fetchall()
    return [process_public(row) for row in rows]


def finish_process(item_id, exit_code=None, status="exited"):
    with conn() as db:
        db.execute(
            """update processes set status = ?, exit_code = ?, finished_at = ?
               where id = ? and status = 'running'""",
            (status, exit_code, iso(), int(item_id)),
        )
        row = db.execute("select * from processes where id = ?", (int(item_id),)).fetchone()
    return process_public(row) if row else None


# ---- jobs ------------------------------------------------------------------

def job_public(row):
    return {
        "id": row["id"],
        "run_id": row["run_id"],
        "kind": row["kind"],
        "status": row["status"],
        "input": json_load(row["input"], {}),
        "result": json_load(row["result"], None),
        "error": row["error"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def create_job(kind, input_data, run_id=None, idempotency_key=None):
    stamp = iso()
    with conn() as db:
        if idempotency_key:
            existing = db.execute("select * from jobs where idempotency_key = ?", (idempotency_key,)).fetchone()
            if existing:
                return job_public(existing)
        cur = db.execute(
            """insert into jobs (run_id, kind, input, status, idempotency_key, created_at, updated_at)
               values (?,?,?,'queued',?,?,?)""",
            (run_id, kind, json_dump(input_data or {}), idempotency_key, stamp, stamp),
        )
        row = db.execute("select * from jobs where id = ?", (cur.lastrowid,)).fetchone()
    return job_public(row)


def list_jobs(limit=30):
    with conn() as db:
        rows = db.execute("select * from jobs order by id desc limit ?", (max(1, min(int(limit or 30), 200)),)).fetchall()
    return [job_public(row) for row in rows]


def get_job(job_id):
    with conn() as db:
        row = db.execute("select * from jobs where id = ?", (int(job_id),)).fetchone()
    return job_public(row) if row else None


def get_job_row(job_id):
    with conn() as db:
        row = db.execute("select * from jobs where id = ?", (int(job_id),)).fetchone()
    return dict(row) if row else None


def claim_job():
    stamp = iso()
    with conn() as db:
        row = db.execute("select * from jobs where status = 'queued' order by id asc limit 1").fetchone()
        if not row:
            return None
        cur = db.execute(
            "update jobs set status = 'running', attempts = attempts + 1, updated_at = ? where id = ? and status = 'queued'",
            (stamp, row["id"]),
        )
        if not cur.rowcount:
            return None
        claimed = db.execute("select * from jobs where id = ?", (row["id"],)).fetchone()
        return job_public(claimed)


def update_job(job_id, **fields):
    allowed = {"status", "result", "error", "lease_until"}
    sets, args = [], []
    for key, value in fields.items():
        if key in allowed:
            if key == "result" and not isinstance(value, str):
                value = json_dump(value)
            sets.append(f"{key} = ?")
            args.append(value)
    sets.append("updated_at = ?")
    args.append(iso())
    args.append(int(job_id))
    with conn() as db:
        db.execute(f"update jobs set {', '.join(sets)} where id = ?", args)


# ---- coding messages -------------------------------------------------------

def coding_message_public(row):
    return {
        "id": row["id"],
        "job_id": row["job_id"],
        "role": row["role"],
        "kind": row["kind"] or "note",
        "text": row["text"] or "",
        "turn": int(row["turn"] or 0),
        "created_at": row["created_at"],
    }


def add_coding_message(job_id, role, kind, text, turn=0):
    with conn() as db:
        cur = db.execute(
            """insert into coding_messages (job_id, role, kind, text, turn, created_at)
               values (?,?,?,?,?,?)""",
            (int(job_id), str(role or "note"), str(kind or "note"),
             (text or "")[:4000], int(turn or 0), iso()),
        )
        row = db.execute("select * from coding_messages where id = ?", (cur.lastrowid,)).fetchone()
    return coding_message_public(row)


def list_coding_messages(job_id, limit=100):
    limit = max(1, min(int(limit or 100), 200))
    with conn() as db:
        rows = db.execute(
            "select * from coding_messages where job_id = ? order by id asc limit ?",
            (int(job_id), limit),
        ).fetchall()
    return [coding_message_public(row) for row in rows]


# ---- audit -----------------------------------------------------------------

def audit(run_id, tool, args, risk, decision, approval_id="", result="", error="", duration_ms=0, job_id=None):
    with conn() as db:
        db.execute(
            """insert into audit_log (run_id, job_id, tool, args, risk, decision, approval_id, result, error, duration_ms, created_at)
               values (?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, job_id, tool, json_dump(args or {})[:8000], risk or "", decision or "",
             approval_id or "", (result or "")[:4000], (error or "")[:1000], int(duration_ms or 0), iso()),
        )


def list_audit(run_id=None, limit=100):
    limit = max(1, min(int(limit or 100), 500))
    with conn() as db:
        if run_id is not None:
            rows = db.execute(
                "select * from audit_log where run_id = ? order by id desc limit ?", (int(run_id), limit)
            ).fetchall()
        else:
            rows = db.execute("select * from audit_log order by id desc limit ?", (limit,)).fetchall()
    return [
        {
            "id": row["id"],
            "run_id": row["run_id"],
            "job_id": row["job_id"],
            "tool": row["tool"],
            "args": json_load(row["args"], {}),
            "risk": row["risk"] or "",
            "decision": row["decision"] or "",
            "approval_id": row["approval_id"] or "",
            "result": row["result"] or "",
            "error": row["error"] or "",
            "duration_ms": int(row["duration_ms"] or 0),
            "created_at": row["created_at"],
        }
        for row in rows
    ]


# ---- outbox ----------------------------------------------------------------

def outbox_public(row):
    media_meta = json_load(row["media"], {}) if "media" in row.keys() else {}
    return {
        "id": row["id"],
        "channel": row["channel"],
        "conversation_id": row["conversation_id"],
        "text": row["text"],
        "media": media_meta if isinstance(media_meta, dict) else {},
        "status": row["status"],
        "error": row["error"] or "",
        "external_id": row["external_id"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def enqueue_outbox(channel, conversation_id, text, idempotency_key, media_meta=None):
    stamp = iso()
    media_json = json_dump(media_meta) if isinstance(media_meta, dict) and media_meta else "{}"
    with conn() as db:
        existing = db.execute("select * from outbox where idempotency_key = ?", (idempotency_key,)).fetchone()
        if existing:
            return outbox_public(existing)
        cur = db.execute(
            """insert into outbox (channel, conversation_id, text, media, idempotency_key, status, created_at, updated_at)
               values (?,?,?,?,?,'queued',?,?)""",
            (channel, conversation_id, (text or "")[:8000], media_json, idempotency_key, stamp, stamp),
        )
        row = db.execute("select * from outbox where id = ?", (cur.lastrowid,)).fetchone()
    return outbox_public(row)


def pending_outbox(limit=10):
    with conn() as db:
        rows = db.execute("select * from outbox where status = 'queued' order by id asc limit ?", (limit,)).fetchall()
    return [dict(row) for row in rows]


def update_outbox(item_id, **fields):
    allowed = {"status", "error", "external_id", "attempts"}
    sets, args = [], []
    for key, value in fields.items():
        if key in allowed:
            sets.append(f"{key} = ?")
            args.append(value)
    sets.append("updated_at = ?")
    args.append(iso())
    args.append(int(item_id))
    with conn() as db:
        db.execute(f"update outbox set {', '.join(sets)} where id = ?", args)


# ---- MCP -------------------------------------------------------------------

def mcp_public(row, tools=None):
    item = {
        "name": row["name"],
        "transport": row["transport"],
        "enabled": bool(row["enabled"]),
        "status": row["status"] or "unchecked",
        "error": row["error"] or "",
        "tools": tools or [],
    }
    return item


def list_mcp_servers():
    with conn() as db:
        servers = db.execute("select * from mcp_servers order by name asc").fetchall()
        out = []
        for row in servers:
            tools = db.execute(
                "select name, description, risk, enabled from mcp_tools where server = ? order by name asc",
                (row["name"],),
            ).fetchall()
            out.append(mcp_public(row, [
                {"name": t["name"], "description": t["description"] or "", "risk": t["risk"], "enabled": bool(t["enabled"])}
                for t in tools
            ]))
    return out


def get_mcp_server(name):
    with conn() as db:
        row = db.execute("select * from mcp_servers where name = ?", (name,)).fetchone()
    return dict(row) if row else None


def save_mcp_server(name, transport, command="", args=None, env=None, url="", headers=None, enabled=True):
    name = " ".join((name or "").split())[:80]
    if not name:
        raise ValueError("name is required")
    transport = (transport or "stdio").lower()
    if transport not in ("stdio", "http"):
        raise ValueError("transport must be stdio or http")
    if transport == "stdio" and not command:
        raise ValueError("command is required for stdio")
    if transport == "http" and not url:
        raise ValueError("url is required for http")
    if headers is not None and not isinstance(headers, dict):
        raise ValueError("headers must be an object")
    clean_headers = {}
    for key, value in (headers or {}).items():
        key = str(key).strip()
        if key:
            clean_headers[key] = str(value)
    stamp = iso()
    with conn() as db:
        existing = db.execute("select * from mcp_servers where name = ?", (name,)).fetchone()
        if existing:
            db.execute(
                """update mcp_servers set transport = ?, command = ?, args = ?, env = ?, url = ?, headers = ?, enabled = ?,
                   status = 'unchecked', error = '', updated_at = ? where name = ?""",
                (transport, command, json_dump(args or []), json_dump(env or {}), url,
                 json_dump(clean_headers), 1 if enabled else 0, stamp, name),
            )
        else:
            db.execute(
                """insert into mcp_servers (name, transport, command, args, env, url, headers, enabled, status, error, created_at, updated_at)
                   values (?,?,?,?,?,?,?,?,'unchecked','',?,?)""",
                (name, transport, command, json_dump(args or []), json_dump(env or {}), url,
                 json_dump(clean_headers), 1 if enabled else 0, stamp, stamp),
            )
    return get_mcp_server(name)


def delete_mcp_server(name):
    with conn() as db:
        db.execute("delete from mcp_tools where server = ?", (name,))
        cur = db.execute("delete from mcp_servers where name = ?", (name,))
        return bool(cur.rowcount)


def update_mcp_status(name, status, error=""):
    with conn() as db:
        db.execute("update mcp_servers set status = ?, error = ?, updated_at = ? where name = ?", (status, (error or "")[:500], iso(), name))


def list_mcp_tools(server=None):
    with conn() as db:
        if server:
            rows = db.execute("select * from mcp_tools where server = ? order by name asc", (server,)).fetchall()
        else:
            rows = db.execute("select * from mcp_tools order by server asc, name asc").fetchall()
    return [dict(row) for row in rows]


def save_mcp_tools(server, tools):
    """Upsert discovered tools; changed schemas disable the tool for review."""
    stamp = iso()
    with conn() as db:
        old = {(r["name"]): dict(r) for r in db.execute("select * from mcp_tools where server = ?", (server,)).fetchall()}
        seen = set()
        for tool in tools:
            name = tool["name"]
            seen.add(name)
            schema = json_dump(tool.get("schema") or {})
            digest = hashlib.sha256(schema.encode()).hexdigest()
            entry = old.get(name)
            enabled = 1
            risk = tool.get("risk") or "R2"
            if entry:
                enabled = int(entry["enabled"])
                risk = entry["risk"]
                if entry["schema_hash"] != digest:
                    enabled = 0
                db.execute(
                    "update mcp_tools set description = ?, schema = ?, schema_hash = ?, risk = ?, enabled = ?, updated_at = ? where server = ? and name = ?",
                    ((tool.get("description") or "")[:1000], schema, digest, risk, enabled, stamp, server, name),
                )
            else:
                db.execute(
                    "insert into mcp_tools (server, name, description, schema, schema_hash, risk, enabled, updated_at) values (?,?,?,?,?,?,1,?)",
                    (server, name, (tool.get("description") or "")[:1000], schema, digest, risk, stamp),
                )
        for name in set(old) - seen:
            db.execute("delete from mcp_tools where server = ? and name = ?", (server, name))


def get_mcp_tool_row(server, name):
    with conn() as db:
        row = db.execute("select * from mcp_tools where server = ? and name = ?", (server, name)).fetchone()
    return dict(row) if row else None


def set_mcp_tool_enabled(server, name, enabled):
    with conn() as db:
        db.execute("update mcp_tools set enabled = ?, updated_at = ? where server = ? and name = ?",
                   (1 if enabled else 0, iso(), server, name))


def count_state():
    with conn() as db:
        def one(sql):
            return db.execute(sql).fetchone()[0]
        return {
            "runs_active": one("select count(*) from runs where status in ('queued','running')"),
            "runs_waiting_approval": one("select count(*) from runs where status = 'waiting_approval'"),
            "approvals_pending": one("select count(*) from approvals where status = 'pending'"),
            "jobs_active": one("select count(*) from jobs where status in ('queued','running')"),
            "memories": one("select count(*) from memories"),
            "reminders": one("select count(*) from reminders where status = 'pending'"),
            "routines": one("select count(*) from routines"),
            "mcp_servers": one("select count(*) from mcp_servers"),
        }

# ---- secretary (guest) inbox -----------------------------------------------

def secretary_inbox_by_update(update_id):
    with conn() as db:
        row = db.execute(
            "select * from secretary_inbox where update_id = ?", (str(update_id),)
        ).fetchone()
    return dict(row) if row else None


def add_secretary_inbox(update_id, chat_id, user_id, username, display_name, text):
    stamp = iso()
    with conn() as db:
        existing = db.execute(
            "select * from secretary_inbox where update_id = ?", (str(update_id),)
        ).fetchone()
        if existing:
            return dict(existing), True
        cur = db.execute(
            """insert into secretary_inbox
               (update_id, chat_id, user_id, username, display_name, text, status, created_at)
               values (?,?,?,?,?,?,'queued',?)""",
            (str(update_id), str(chat_id), str(user_id), username or "", display_name or "",
             (text or "")[:4000], stamp),
        )
        row = db.execute("select * from secretary_inbox where id = ?", (cur.lastrowid,)).fetchone()
    return dict(row), False


def secretary_recent_count(user_id, since_iso):
    with conn() as db:
        row = db.execute(
            "select count(*) from secretary_inbox where user_id = ? and created_at >= ?",
            (str(user_id), str(since_iso)),
        ).fetchone()
    return int(row[0] or 0)


def claim_secretary_inbox():
    stamp = iso()
    with conn() as db:
        row = db.execute(
            "select * from secretary_inbox where status = 'queued' order by id asc limit 1"
        ).fetchone()
        if not row:
            return None
        cur = db.execute(
            """update secretary_inbox set status = 'running', started_at = ?, error = ''
               where id = ? and status = 'queued'""",
            (stamp, row["id"]),
        )
        if not cur.rowcount:
            return None
        return dict(row)


def update_secretary_inbox(row_id, status="done", error=""):
    with conn() as db:
        db.execute(
            "update secretary_inbox set status = ?, error = ?, finished_at = ? where id = ?",
            (status, str(error or "")[:500], iso(), int(row_id)),
        )


def add_secretary_message(chat_id, role, text, user_id="", username="", display_name=""):
    with conn() as db:
        cur = db.execute(
            """insert into secretary_messages
               (chat_id, user_id, username, display_name, role, text, created_at)
               values (?,?,?,?,?,?,?)""",
            (str(chat_id), str(user_id or ""), username or "", display_name or "",
             role, (text or "")[:4000], iso()),
        )
        return cur.lastrowid


def secretary_history(chat_id, limit=8):
    with conn() as db:
        rows = db.execute(
            "select * from secretary_messages where chat_id = ? order by id desc limit ?",
            (str(chat_id), limit),
        ).fetchall()
    return [dict(row) for row in reversed(rows)]


def register_secretary_peer(user_id, username, display_name, day_start_iso, limit):
    """Track first-seen secretary peers and enforce the daily new-peer cap."""
    stamp = iso()
    with conn() as db:
        existing = db.execute(
            "select user_id from secretary_peers where user_id = ?", (str(user_id),)
        ).fetchone()
        if existing:
            db.execute(
                "update secretary_peers set username = ?, display_name = ?, last_seen = ? where user_id = ?",
                (username or "", display_name or "", stamp, str(user_id)),
            )
            return True, False
        count = db.execute(
            "select count(*) from secretary_peers where first_seen >= ?",
            (str(day_start_iso),),
        ).fetchone()[0]
        if int(count or 0) >= int(limit):
            return False, True
        db.execute(
            """insert into secretary_peers (user_id, username, display_name, first_seen, last_seen)
               values (?,?,?,?,?)""",
            (str(user_id), username or "", display_name or "", stamp, stamp),
        )
        return True, True


def add_secretary_note(user_id, username, display_name, text):
    stamp = iso()
    with conn() as db:
        cur = db.execute(
            """insert into secretary_notes (user_id, username, display_name, text, created_at)
               values (?,?,?,?,?)""",
            (str(user_id), username or "", display_name or "", (text or "")[:2000], stamp),
        )
        row = db.execute("select * from secretary_notes where id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def list_secretary_notes(limit=50):
    with conn() as db:
        rows = db.execute(
            "select * from secretary_notes order by id desc limit ?",
            (max(1, min(int(limit or 50), 200)),),
        ).fetchall()
    return [dict(row) for row in rows]

