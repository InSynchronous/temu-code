#!/usr/bin/env python3
"""Backend tests for the dashboard server and SQLite store.

Runs against temp databases, log directories, media directories, and ports.
Never touches the live database, logs, media, profiles, or processes.
"""

from __future__ import annotations

import http.client
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "harness"
sys.path.insert(0, str(HARNESS))

import store  # noqa: E402

warnings.filterwarnings("ignore", category=ResourceWarning)


def harness_python():
    candidate = HARNESS / ".venv" / "bin" / "python"
    return str(candidate) if candidate.exists() else sys.executable


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def use_db(path):
    store.DB = Path(path)
    store._WAL_READY.discard(str(store.DB))


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    hdrs = {"Host": f"127.0.0.1:{port}"}
    if headers:
        hdrs.update(headers)
    raw = None
    if body is not None:
        if isinstance(body, bytes):
            raw = body
        elif isinstance(body, str):
            raw = body.encode()
        else:
            raw = json.dumps(body).encode()
    conn.request(method, path, body=raw, headers=hdrs)
    response = conn.getresponse()
    data = response.read()
    out_headers = {key.lower(): value for key, value in response.getheaders()}
    status = response.status
    conn.close()
    return status, out_headers, data


def json_body(data):
    try:
        return json.loads(data)
    except ValueError:
        return None


def iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class StoreMigrationTests(unittest.TestCase):
    def setUp(self):
        warnings.filterwarnings("ignore", category=ResourceWarning)
        self.old_db = store.DB
        self.temp = Path(tempfile.mkdtemp(prefix="backend-store-"))
        self.db = self.temp / "harness.db"
        use_db(self.db)

    def tearDown(self):
        store.DB = self.old_db
        shutil.rmtree(self.temp, ignore_errors=True)

    def test_wal_and_busy_timeout_enabled(self):
        store.init()
        with store.conn() as db:
            self.assertEqual(db.execute("pragma journal_mode").fetchone()[0].lower(), "wal")
            self.assertEqual(db.execute("pragma busy_timeout").fetchone()[0], 5000)

    def test_legacy_personas_without_active_migrates_idempotently(self):
        raw = sqlite3.connect(self.db)
        raw.executescript(
            """
            create table personas (
              key text primary key,
              name text not null,
              kind text not null default 'friend',
              source text not null default 'manual',
              card text not null default '',
              stats text not null default '{}',
              samples text not null default '[]',
              onboarded integer not null default 0,
              created_at text default current_timestamp,
              updated_at text default current_timestamp
            );
            insert into personas (key, name, kind) values ('alice', 'Alice', 'friend');
            insert into personas (key, name, kind) values ('bob', 'Bob', 'friend');
            """
        )
        raw.commit()
        raw.close()

        store.init()
        store.init()
        with store.conn() as db:
            columns = {row[1] for row in db.execute("pragma table_info(personas)")}
            self.assertIn("active", columns)
            rows = {row["key"]: row["active"] for row in db.execute("select key, active from personas")}
            self.assertEqual(rows.get("ahsan"), 1)
            self.assertEqual(rows.get("alice"), 0)
            self.assertEqual(rows.get("bob"), 0)
            active = db.execute("select count(*) from personas where active = 1").fetchone()[0]
            self.assertEqual(active, 1)
            indexes = {
                row[1] for row in db.execute("pragma index_list(personas)")
            }
            self.assertIn("idx_personas_active", indexes)
            self.assertEqual(db.execute("pragma user_version").fetchone()[0], store.SCHEMA_VERSION)

    def test_legacy_duplicate_active_rows_are_repaired(self):
        raw = sqlite3.connect(self.db)
        raw.executescript(
            """
            create table personas (
              key text primary key,
              name text not null,
              kind text not null default 'friend',
              source text not null default 'manual',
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
            insert into personas (key, name, kind, active) values ('alice', 'Alice', 'friend', 1);
            insert into personas (key, name, kind, active) values ('bob', 'Bob', 'friend', 1);
            """
        )
        raw.commit()
        raw.close()

        store.init()
        with store.conn() as db:
            active = [row["key"] for row in db.execute("select key from personas where active = 1")]
            self.assertEqual(len(active), 1)
            indexes = {row[1] for row in db.execute("pragma index_list(personas)")}
            self.assertIn("idx_personas_active", indexes)

    def test_save_skip_if_missing_keeps_existing_reason(self):
        store.init()
        store.save_skip("discord:m1", "fake:thread", "handled")
        store.save_skip_if_missing("discord:m1", "", "stale")
        store.save_skip_if_missing("discord:m2", "", "superseded")
        with store.conn() as db:
            one = db.execute(
                "select thread_id, reason from reply_skips where message_id = ?",
                ("discord:m1",),
            ).fetchone()
            two = db.execute(
                "select thread_id, reason from reply_skips where message_id = ?",
                ("discord:m2",),
            ).fetchone()
        self.assertEqual(dict(one), {"thread_id": "fake:thread", "reason": "handled"})
        self.assertEqual(dict(two), {"thread_id": "", "reason": "superseded"})

    def test_update_lane_rejects_non_text_values(self):
        store.init()
        with self.assertRaises(ValueError):
            store.update_lane("roger", {"name": 123})
        with self.assertRaises(ValueError):
            store.update_lane("roger", {"notes": ["x"]})
        self.assertEqual(store.lane("roger")["name"], "Roger")


class DashboardBackendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        warnings.filterwarnings("ignore", category=ResourceWarning)
        cls.old_db = store.DB
        cls.temp = Path(tempfile.mkdtemp(prefix="backend-api-"))
        cls.db = cls.temp / "harness.db"
        cls.logs = cls.temp / "logs"
        cls.logs.mkdir()
        cls.media = cls.temp / "media"
        cls.media.mkdir()
        cls.pidfile = cls.logs / "harness.pid"
        cls.events = cls.logs / "events.jsonl"
        use_db(cls.db)
        store.init()

        # Needs fixture.
        base = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
        fixtures = [
            ("discord:imp1", "important", None, None),
            ("discord:imp2", "important", None, None),
            ("discord:imp3", "important", None, "handled"),
            ("discord:imp4", "important", "ok", None),
            ("discord:cas1", "casual", None, None),
            ("discord:pend1", None, None, None),
        ]
        for index, (mid, priority, reply, skip) in enumerate(fixtures):
            stamp = base + timedelta(minutes=index)
            store.add_message({
                "id": mid,
                "platform": "discord",
                "thread_id": "discord:chan1",
                "thread_name": "Roger",
                "sender": "Roger",
                "sender_id": "u1",
                "text": f"message {mid}",
                "ts": iso(stamp),
                "recent": [],
            })
            if priority:
                store.save_decision(mid, {
                    "priority": priority,
                    "notify": priority == "important",
                    "leave_unread": False,
                    "reason": "fixture",
                    "confidence": 0.9,
                }, "test")
            if reply:
                store.save_reply(mid, "discord:chan1", reply, "sent", "discord:sent1")
            if skip:
                store.save_skip(mid, "discord:chan1", skip)

        # Backfill fixture: one existing handled skip and one missing event.
        store.save_skip("discord:bf1", "discord:chan1", "handled")
        cls.events.write_text(
            "\n".join([
                json.dumps({
                    "time": "2026-12-14T10:00:00+00:00",
                    "event": "reply_skip",
                    "message_id": "discord:bf1",
                    "reason": "stale",
                }),
                json.dumps({
                    "time": "2026-12-14T10:00:01+00:00",
                    "event": "reply_skip",
                    "message_id": "discord:bf2",
                    "reason": "superseded",
                }),
                json.dumps({
                    "time": "2026-12-14T10:05:00+00:00",
                    "event": "startup",
                    "platforms": ["discord"],
                    "send": True,
                }),
                json.dumps({
                    "time": "2026-12-14T10:06:00+00:00",
                    "event": "poll",
                    "source": "discord",
                    "new": 0,
                }),
                json.dumps({
                    "time": "2026-12-14T10:07:00+00:00",
                    "event": "error",
                    "source": "discord",
                    "error": "TargetClosedError: fixture",
                }),
            ]) + "\n"
        )

        # Resume fixture: more than the old 200-thread cap.
        rows = []
        controls = []
        for index in range(205):
            stamp = base + timedelta(seconds=index)
            thread_id = f"fake:t{index:03d}"
            rows.append({
                "id": f"m{index:03d}",
                "thread_id": thread_id,
                "thread_name": f"Thread {index}",
                "author_id": "u1",
                "author": "Friend",
                "text": "hi",
                "ts": iso(stamp),
                "is_me": False,
                "is_ai": False,
                "media": {},
            })
            controls.append((thread_id, 1, "human"))
        store.save_thread_messages(rows)
        with store.conn() as db:
            db.executemany(
                "insert into thread_controls (thread_id, paused, source) values (?,?,?)",
                controls,
            )

        # Media fixture.
        (cls.media / "ok.png").write_bytes(b"\x89PNG\r\n\x1a\nfixture")
        (cls.media / "ok.jpg").write_bytes(b"\xff\xd8\xff\xe0fixture")
        (cls.media / "old.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'><script>1</script></svg>")
        (cls.media / "note.txt").write_text("not an image")

        cls.port = free_port()
        env = os.environ.copy()
        env.update({
            "HARNESS_DB": str(cls.db),
            "HARNESS_LOG_DIR": str(cls.logs),
            "HARNESS_PID": str(cls.pidfile),
            "HARNESS_MEDIA_DIR": str(cls.media),
            "DASHBOARD_HOST": "127.0.0.1",
            "DASHBOARD_PORT": str(cls.port),
            "DASHBOARD_ALLOWED_HOSTS": "allowed.test, other.test:1234",
            "PYTHONUNBUFFERED": "1",
        })
        cls.log_handle = (cls.temp / "dashboard.log").open("w")
        cls.proc = subprocess.Popen(
            [harness_python(), str(ROOT / "dashboard" / "server.py")],
            cwd=str(ROOT), env=env, stdout=cls.log_handle, stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 20
        last = None
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                raise RuntimeError(f"dashboard exited {cls.proc.returncode}")
            try:
                status, _headers, data = request(cls.port, "GET", "/api/status")
                if status == 200 and json_body(data):
                    break
            except OSError as exc:
                last = exc
            time.sleep(0.1)
        else:
            raise RuntimeError(f"dashboard did not start: {last}")

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "proc", None) and cls.proc.poll() is None:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        if getattr(cls, "log_handle", None):
            cls.log_handle.close()
        store.DB = cls.old_db
        shutil.rmtree(cls.temp, ignore_errors=True)

    def write_events(self, rows):
        self.events.write_text("\n".join(json.dumps(row) for row in rows) + "\n")

    def baseline_events(self, error="TargetClosedError: fixture", poll="2026-12-14T10:06:00+00:00"):
        return [
            {
                "time": "2026-12-14T10:05:00+00:00",
                "event": "startup",
                "platforms": ["discord"],
                "send": True,
            },
            {
                "time": poll,
                "event": "poll",
                "source": "discord",
                "new": 0,
            },
            {
                "time": "2026-12-14T10:07:00+00:00",
                "event": "error",
                "source": "discord",
                "error": error,
            },
        ]

    def test_needs_returns_only_open_important_items_in_activity_order(self):
        status, headers, data = request(self.port, "GET", "/api/needs")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-type"), "application/json; charset=utf-8")
        payload = json_body(data)
        self.assertEqual([item["id"] for item in payload["items"]], ["discord:imp2", "discord:imp1"])

        status, _headers, activity_data = request(self.port, "GET", "/api/activity?limit=1000")
        self.assertEqual(status, 200)
        activity_items = json_body(activity_data)["items"]
        activity_keys = set(activity_items[0].keys())
        for item in payload["items"]:
            self.assertEqual(set(item.keys()), activity_keys)
            self.assertEqual(item["priority"], "important")
            self.assertFalse(item.get("reply"))
            self.assertFalse(item.get("skip"))

    def test_needs_skips_replied_and_active_human_threads(self):
        now = datetime.now(timezone.utc)
        item_active = "discord:need-active"
        item_replied = "discord:need-replied"
        thread_active = "discord:thread-active"
        thread_replied = "discord:thread-replied"
        try:
            for mid, thread_id, stamp in (
                (item_active, thread_active, iso(now)),
                (item_replied, thread_replied, iso(now - timedelta(minutes=10))),
            ):
                store.add_message({
                    "id": mid,
                    "platform": "discord",
                    "thread_id": thread_id,
                    "thread_name": "Roger",
                    "sender": "Roger",
                    "sender_id": "u1",
                    "text": f"message {mid}",
                    "ts": stamp,
                    "recent": [],
                })
                store.save_decision(mid, {
                    "priority": "important",
                    "notify": True,
                    "leave_unread": False,
                    "reason": "fixture",
                    "confidence": 0.9,
                }, "test")
            store.save_thread_messages([
                {
                    "id": "human-active",
                    "thread_id": thread_active,
                    "thread_name": "Roger",
                    "author_id": "me",
                    "author": "You",
                    "text": "yo",
                    "ts": iso(now - timedelta(seconds=30)),
                    "is_me": True,
                    "is_ai": False,
                },
                {
                    "id": "human-replied",
                    "thread_id": thread_replied,
                    "thread_name": "Roger",
                    "author_id": "me",
                    "author": "You",
                    "text": "on it",
                    "ts": iso(now - timedelta(minutes=5)),
                    "is_me": True,
                    "is_ai": False,
                },
            ])
            status, _headers, data = request(self.port, "GET", "/api/needs")
            self.assertEqual(status, 200)
            ids = [item["id"] for item in json_body(data)["items"]]
            self.assertNotIn(item_active, ids)
            self.assertNotIn(item_replied, ids)
        finally:
            with store.conn() as db:
                db.execute("delete from messages where id in (?, ?)", (item_active, item_replied))
                db.execute("delete from decisions where message_id in (?, ?)", (item_active, item_replied))
                db.execute(
                    "delete from thread_messages where thread_id in (?, ?)",
                    (thread_active, thread_replied),
                )

    def test_backfill_does_not_overwrite_existing_skip_reason(self):
        with store.conn() as db:
            first = db.execute(
                "select thread_id, reason from reply_skips where message_id = ?",
                ("discord:bf1",),
            ).fetchone()
            second = db.execute(
                "select thread_id, reason from reply_skips where message_id = ?",
                ("discord:bf2",),
            ).fetchone()
        self.assertEqual(dict(first), {"thread_id": "discord:chan1", "reason": "handled"})
        self.assertEqual(dict(second), {"thread_id": "", "reason": "superseded"})

    def test_host_allowlist(self):
        for host in (
            f"localhost:{self.port}",
            f"127.0.0.1:{self.port}",
            f"[::1]:{self.port}",
            f"192.168.1.20:{self.port}",
            f"[fe80::1]:{self.port}",
            "allowed.test",
            f"other.test:1234",
        ):
            status, _headers, _data = request(
                self.port, "GET", "/api/status", headers={"Host": host}
            )
            self.assertEqual(status, 200, host)
        for host in (
            f"evil.example:{self.port}",
            f"localhost.evil.example:{self.port}",
            "evil.example",
            "127.0.0.1:notaport",
        ):
            status, _headers, data = request(
                self.port, "GET", "/api/status", headers={"Host": host}
            )
            self.assertEqual(status, 403, host)
            self.assertEqual(json_body(data).get("error"), "host not allowed")

    def test_post_origin_content_type_and_bad_json(self):
        base_headers = {"Content-Type": "application/json"}
        status, _headers, data = request(
            self.port, "POST", "/api/pause", body={"paused": False}, headers=base_headers
        )
        self.assertEqual(status, 200, data)

        status, _headers, _data = request(
            self.port, "POST", "/api/pause",
            body={"paused": False},
            headers={"Content-Type": "application/json", "Origin": f"http://evil.example:{self.port}"},
        )
        self.assertEqual(status, 403)
        status, _headers, _data = request(
            self.port, "POST", "/api/pause",
            body={"paused": False},
            headers={"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.port}"},
        )
        self.assertEqual(status, 200)

        status, _headers, _data = request(
            self.port, "POST", "/api/pause", body={"paused": False}
        )
        self.assertEqual(status, 415)
        status, _headers, _data = request(
            self.port, "POST", "/api/pause",
            body={"paused": False},
            headers={"Content-Type": "text/plain"},
        )
        self.assertEqual(status, 415)
        status, _headers, _data = request(
            self.port, "POST", "/api/pause",
            body={"paused": False},
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        self.assertEqual(status, 200)

        for raw in ("[]", '"x"', "null", "123", "{"):
            status, _headers, data = request(
                self.port, "POST", "/api/pause", body=raw, headers=base_headers
            )
            self.assertEqual(status, 400, raw)
            self.assertEqual(json_body(data), {"error": "bad json"})

        status, _headers, data = request(
            self.port, "POST", "/api/lane/update",
            body={"lane": "roger", "name": 123},
            headers=base_headers,
        )
        self.assertEqual(status, 400, data)

    def test_media_hardening(self):
        status, headers, data = request(
            self.port, "GET", "/media/ok.png",
            headers={"Host": f"localhost:{self.port}"},
        )
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-type"), "image/png")
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("content-security-policy"), "default-src 'none'; sandbox")
        self.assertEqual(headers.get("content-disposition"), 'inline; filename="ok.png"')
        self.assertTrue(data.startswith(b"\x89PNG"))

        status, headers, _data = request(self.port, "GET", "/media/ok.jpg")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-type"), "image/jpeg")

        for name in ("old.svg", "note.txt", "missing.png"):
            status, _headers, _data = request(self.port, "GET", f"/media/{name}")
            self.assertEqual(status, 404, name)

    def test_threads_resume_clears_all_current_threads(self):
        status, _headers, data = request(
            self.port, "POST", "/api/threads/resume",
            body={"lane": ""}, headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200, data)
        payload = json_body(data)
        self.assertEqual(payload["cleared"], 205)
        self.assertIsInstance(payload["items"], list)
        with store.conn() as db:
            remaining = db.execute(
                "select count(*) from thread_controls where thread_id like 'fake:t%' and paused = 1"
            ).fetchone()[0]
        self.assertEqual(remaining, 0)

    def test_status_heartbeat_fields(self):
        heartbeat = {
            "at": "2026-12-14T11:00:00+00:00",
            "pid": 12345,
            "state": "recovering",
            "last_poll_ok_at": "2026-12-14T10:59:00+00:00",
            "last_error": "TargetClosedError: hb",
            "last_error_at": "2026-12-14T10:59:30+00:00",
            "error_streak": 7,
            "browser_restarts": 2,
            "source_state": "reconnecting",
        }
        self.write_events(self.baseline_events(error="event error older"))
        store.set_state("harness:heartbeat", json.dumps(heartbeat))
        status, _headers, data = request(self.port, "GET", "/api/status")
        self.assertEqual(status, 200)
        payload = json_body(data)
        self.assertEqual(payload["heartbeat"], heartbeat)
        self.assertEqual(payload["last_error"], heartbeat["last_error"])
        self.assertEqual(payload["last_error_at"], heartbeat["last_error_at"])
        self.assertEqual(payload["error_streak"], 7)
        self.assertEqual(payload["browser_restarts"], 2)
        self.assertEqual(payload["source_state"], "reconnecting")
        self.assertEqual(payload["last_poll_ok_at"], heartbeat["last_poll_ok_at"])
        self.assertEqual(payload["last_poll"], "2026-12-14T10:06:00+00:00")
        for key in ("running", "pid", "started_at", "paused", "send", "reply_lanes", "platforms",
                    "last_message", "persona", "hyper", "counts"):
            self.assertIn(key, payload)
        self.assertEqual(payload["platforms"], ["discord"])
        self.assertTrue(payload["send"])

    def test_status_falls_back_to_events_without_heartbeat(self):
        self.write_events(self.baseline_events(error="fallback event error"))
        store.set_state("harness:heartbeat", "")
        status, _headers, data = request(self.port, "GET", "/api/status")
        self.assertEqual(status, 200)
        payload = json_body(data)
        self.assertIsNone(payload["heartbeat"])
        self.assertEqual(payload["last_error"], "fallback event error")
        self.assertEqual(payload["last_error_at"], "2026-12-14T10:07:00+00:00")
        self.assertEqual(payload["last_poll"], "2026-12-14T10:06:00+00:00")
        self.assertEqual(payload["last_poll_ok_at"], "2026-12-14T10:06:00+00:00")

        store.set_state("harness:heartbeat", "not-json")
        status, _headers, data = request(self.port, "GET", "/api/status")
        self.assertEqual(status, 200)
        payload = json_body(data)
        self.assertIsNone(payload["heartbeat"])
        self.assertEqual(payload["last_error"], "fallback event error")

    def test_status_pid_must_be_harness_process(self):
        try:
            self.pidfile.write_text(str(os.getpid()))
            status, _headers, data = request(self.port, "GET", "/api/status")
            self.assertEqual(status, 200)
            payload = json_body(data)
            self.assertFalse(payload["running"])
            self.assertEqual(payload["pid"], os.getpid())
            self.assertFalse(payload["started_at"])

            runner = self.temp / "run.py"
            runner.write_text("import time\ntime.sleep(30)\n")
            proc = subprocess.Popen([harness_python(), str(runner)])
            try:
                self.pidfile.write_text(str(proc.pid))
                deadline = time.time() + 3
                while time.time() < deadline:
                    status, _headers, data = request(self.port, "GET", "/api/status")
                    payload = json_body(data)
                    if payload["running"]:
                        break
                    time.sleep(0.1)
                self.assertTrue(payload["running"], payload)
                self.assertEqual(payload["pid"], proc.pid)
                self.assertIsNotNone(payload["started_at"])
            finally:
                proc.terminate()
                proc.wait(timeout=5)

            self.pidfile.write_text("9999999")
            status, _headers, data = request(self.port, "GET", "/api/status")
            self.assertFalse(json_body(data)["running"])
        finally:
            self.pidfile.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
