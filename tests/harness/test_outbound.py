#!/usr/bin/env python3
"""Backend tests for the Dispatch outbound queue, consumer, and agent proxy.

Uses only temp databases, log/media dirs, and ports. Never touches live
harness files, processes, or the network.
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
import threading
import time
import unittest
import warnings
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "harness"
sys.path.insert(0, str(HARNESS))

import run  # noqa: E402
import store  # noqa: E402

warnings.filterwarnings("ignore", category=ResourceWarning)

OUTBOUND_KEYS = {
    "id", "idempotency_key", "thread_id", "thread_name", "message",
    "approval_id", "force", "status", "error", "external_id",
    "created_at", "updated_at",
}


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


class OutboundStoreTests(unittest.TestCase):
    def setUp(self):
        self.old_db = store.DB
        self.temp = Path(tempfile.mkdtemp(prefix="outbound-store-"))
        self.db = self.temp / "harness.db"
        use_db(self.db)
        store.init()

    def tearDown(self):
        store.DB = self.old_db
        shutil.rmtree(self.temp, ignore_errors=True)

    def test_schema_columns_match_contract(self):
        with store.conn() as db:
            columns = [row[1] for row in db.execute("pragma table_info(outbound_messages)")]
        self.assertEqual(columns, [
            "id", "idempotency_key", "thread_id", "thread_name", "message",
            "approval_id", "force", "status", "error", "external_id",
            "created_at", "updated_at",
        ])

    def test_enqueue_is_idempotent_and_listing_is_newest_first(self):
        first = store.enqueue_outbound(
            "fake:friend5", "hello", "approval-1", force=True,
            idempotency_key="key-1", thread_name="Friend5",
        )
        self.assertEqual(set(first), OUTBOUND_KEYS)
        self.assertEqual(first["status"], "queued")
        self.assertTrue(first["force"])
        self.assertEqual(first["thread_name"], "Friend5")
        self.assertTrue(first["created_at"].endswith("Z"))
        repeat = store.enqueue_outbound(
            "fake:other", "different", "approval-2",
            idempotency_key="key-1", thread_name="Other",
        )
        self.assertEqual(repeat["id"], first["id"])
        self.assertEqual(repeat["message"], "hello")
        self.assertEqual(len(store.list_outbound(20)), 1)
        self.assertEqual(store.count_queued_outbound(), 1)

        second = store.enqueue_outbound(
            "fake:friend3", "second", "approval-2", idempotency_key="key-2",
            thread_name="Friend3",
        )
        third = store.enqueue_outbound(
            "fake:friend5", "third", "approval-3", thread_name="Friend5",
        )
        self.assertTrue(third["idempotency_key"])
        self.assertEqual(store.get_outbound(first["id"])["id"], first["id"])
        self.assertEqual(store.get_outbound_by_key("key-2")["id"], second["id"])
        listed = store.list_outbound(20)
        self.assertEqual([item["id"] for item in listed], [third["id"], second["id"], first["id"]])
        self.assertEqual(len(store.list_outbound(1)), 1)
        pending = store.pending_outbound(10)
        self.assertEqual([item["id"] for item in pending],
                         [first["id"], second["id"], third["id"]])

    def test_validation(self):
        for args in (
            ("", "hello", "approval"),
            ("fake:friend5", "", "approval"),
            ("fake:friend5", "   ", "approval"),
            ("fake:friend5", "x" * 2001, "approval"),
            (123, "hello", "approval"),
            ("fake:friend5", 123, "approval"),
            ("fake:friend5", "hello", 123),
        ):
            with self.assertRaises(ValueError, msg=repr(args)):
                store.enqueue_outbound(*args)
        with self.assertRaises(ValueError):
            store.list_outbound(0)
        with self.assertRaises(ValueError):
            store.list_outbound("nope")

    def test_status_transitions_and_recover_sending(self):
        first = store.enqueue_outbound("fake:a", "one", "approval", idempotency_key="a")
        second = store.enqueue_outbound("fake:b", "two", "approval", idempotency_key="b")
        third = store.enqueue_outbound("fake:c", "three", "approval", idempotency_key="c")
        self.assertTrue(store.set_outbound_sending(first["id"]))
        self.assertFalse(store.set_outbound_sending(first["id"]))
        self.assertEqual(store.get_outbound(first["id"])["status"], "sending")
        self.assertTrue(store.set_outbound_sent(first["id"], "ext-1"))
        sent = store.get_outbound(first["id"])
        self.assertEqual(sent["status"], "sent")
        self.assertEqual(sent["external_id"], "ext-1")
        self.assertEqual(sent["error"], "")

        self.assertTrue(store.set_outbound_sending(second["id"]))
        self.assertEqual(store.recover_outbound_sending(), 1)
        recovered = store.get_outbound(second["id"])
        self.assertEqual(recovered["status"], "error")
        self.assertEqual(recovered["error"], "uncertain: interrupted while sending")
        self.assertEqual(store.recover_outbound_sending(), 0)
        self.assertTrue(store.set_outbound_error(third["id"], "boom"))
        failed = store.get_outbound(third["id"])
        self.assertEqual(failed["status"], "error")
        self.assertEqual(failed["error"], "boom")
        self.assertEqual(store.count_queued_outbound(), 0)

    def test_thread_name_and_group_helpers(self):
        store.add_message({
            "id": "discord:g1", "platform": "discord", "thread_id": "discord:group1",
            "thread_name": "Friend5, Friend3", "sender": "Friend5", "sender_id": "u1",
            "text": "hi", "ts": "2026-12-14T10:00:00+00:00", "is_group": True,
            "recent": [],
        })
        self.assertTrue(store.thread_is_group("discord:group1"))
        self.assertTrue(store.thread_is_group("fake:x", "Alice, Bob"))
        self.assertFalse(store.thread_is_group("fake:x", "Friend5"))
        store.save_thread_messages([{
            "id": "tm1", "thread_id": "fake:nameonly", "thread_name": "Friend3",
            "author": "Friend3", "text": "yo", "ts": "2026-12-14T10:00:00+00:00",
            "is_me": False, "is_ai": False, "media": {},
        }])
        self.assertEqual(store.thread_name_for("fake:nameonly"), "Friend3")
        self.assertEqual(store.thread_name_for("discord:group1"), "Friend5, Friend3")


class AgentMock:
    def __init__(self):
        self.records = []
        self.lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                return None

            def send_json(self, payload, code=200, content_type="application/json"):
                body = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def handle_any(self, method):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                with outer.lock:
                    outer.records.append({
                        "method": method,
                        "path": self.path,
                        "headers": {k.lower(): v for k, v in self.headers.items()},
                        "body": raw.decode("utf-8", errors="replace"),
                    })
                if self.path.startswith("/api/agent/unauthorized"):
                    self.send_json({"error": "missing token"}, 401)
                    return
                if self.path.startswith("/api/agent/fail"):
                    self.send_json({"error": "bad thing"}, 400)
                    return
                self.send_json({
                    "ok": True,
                    "method": method,
                    "path": self.path,
                    "body": raw.decode("utf-8", errors="replace"),
                })

            def do_GET(self):
                self.handle_any("GET")

            def do_POST(self):
                self.handle_any("POST")

            def do_PUT(self):
                self.handle_any("PUT")

            def do_PATCH(self):
                self.handle_any("PATCH")

            def do_DELETE(self):
                self.handle_any("DELETE")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def clear(self):
        with self.lock:
            self.records.clear()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class DashboardOutboundProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old_db = store.DB
        cls.temp = Path(tempfile.mkdtemp(prefix="outbound-api-"))
        cls.db = cls.temp / "harness.db"
        cls.logs = cls.temp / "logs"
        cls.logs.mkdir()
        cls.media = cls.temp / "media"
        cls.media.mkdir()
        use_db(cls.db)
        store.init()
        store.add_message({
            "id": "discord:m1", "platform": "discord", "thread_id": "discord:chan1",
            "thread_name": "Friend5", "sender": "Friend5", "sender_id": "u1",
            "text": "hello", "ts": "2026-12-14T10:00:00+00:00", "recent": [],
        })
        store.save_thread_messages([{
            "id": "tm1", "thread_id": "fake:friend3", "thread_name": "Friend3",
            "author": "Friend3", "text": "yo", "ts": "2026-12-14T10:00:00+00:00",
            "is_me": False, "is_ai": False, "media": {},
        }])
        cls.agent_db = cls.temp / "agent.db"
        agent_conn = sqlite3.connect(cls.agent_db)
        try:
            agent_conn.execute(
                "create table approvals (id text primary key, status text not null, tool text not null, args text not null)"
            )
            for ident, status, tool, thread_id, text in (
                ("appr-1", "approved", "dispatch_send_dm", "discord:chan1", "hello approved"),
                ("appr-2", "approved", "dispatch_send_dm", "fake:friend3", "second"),
                ("appr-3", "approved", "dispatch_send_dm", "fake:friend3", "third"),
                ("appr-pending", "pending", "dispatch_send_dm", "discord:chan1", "pending message"),
                ("appr-wrong-tool", "approved", "coding_merge", "discord:chan1", "wrong tool"),
            ):
                args = json.dumps({"thread_id": thread_id, "text": text}, separators=(",", ":"))
                agent_conn.execute(
                    "insert into approvals (id, status, tool, args) values (?,?,?,?)",
                    (ident, status, tool, args),
                )
            agent_conn.commit()
        finally:
            agent_conn.close()
        cls.agent = AgentMock()
        cls.port = free_port()
        cls.proc, cls.log_handle = cls.start_dashboard(cls.port, f"http://127.0.0.1:{cls.agent.port}")

    @classmethod
    def start_dashboard(cls, port, agent_url):
        env = os.environ.copy()
        env.update({
            "HARNESS_DB": str(cls.db),
            "HARNESS_LOG_DIR": str(cls.logs),
            "HARNESS_PID": str(cls.logs / "harness.pid"),
            "HARNESS_MEDIA_DIR": str(cls.media),
            "DASHBOARD_HOST": "127.0.0.1",
            "DASHBOARD_PORT": str(port),
            "AGENT_URL": agent_url,
            "AGENT_TIMEOUT": "5",
            "PYTHONUNBUFFERED": "1",
        })
        agent_db = getattr(cls, "agent_db", None)
        if agent_db:
            env["DISPATCH_AGENT_DB"] = str(agent_db)
        else:
            env.pop("DISPATCH_AGENT_DB", None)
        log_handle = (cls.temp / f"dashboard-{port}.log").open("w")
        proc = subprocess.Popen(
            [harness_python(), str(ROOT / "dashboard" / "server.py")],
            cwd=str(ROOT), env=env, stdout=log_handle, stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 20
        last = None
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"dashboard exited {proc.returncode}")
            try:
                status, _headers, data = request(port, "GET", "/api/status")
                if status == 200 and json_body(data):
                    break
            except OSError as exc:
                last = exc
            time.sleep(0.1)
        else:
            raise RuntimeError(f"dashboard did not start: {last}")
        return proc, log_handle

    @classmethod
    def tearDownClass(cls):
        for proc in getattr(cls, "extra_procs", []):
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    proc.kill()
        if cls.proc.poll() is None:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                cls.proc.kill()
        cls.log_handle.close()
        cls.agent.stop()
        store.DB = cls.old_db
        shutil.rmtree(cls.temp, ignore_errors=True)

    def test_outbound_post_get_idempotency_and_validation(self):
        headers = {"Content-Type": "application/json"}
        status, _headers, data = request(
            self.port, "POST", "/api/outbound",
            body={
                "thread_id": "discord:chan1",
                "message": "hello approved",
                "approval_id": "appr-1",
                "idempotency_key": "idem-1",
            },
            headers=headers,
        )
        self.assertEqual(status, 200, data)
        item = json_body(data)["item"]
        self.assertEqual(set(item), OUTBOUND_KEYS)
        self.assertEqual(item["thread_name"], "Friend5")
        self.assertEqual(item["force"], False)
        self.assertEqual(item["status"], "queued")
        self.assertEqual(item["message"], "hello approved")
        poll_state = store.get_state("dashboard:poll")
        self.assertTrue(poll_state)
        self.assertLess(abs(time.time() - datetime.fromisoformat(poll_state).timestamp()), 10)

        status, _headers, data = request(
            self.port, "POST", "/api/outbound",
            body={
                "thread_id": "discord:chan1",
                "message": "different payload",
                "approval_id": "appr-2",
                "force": True,
                "idempotency_key": "idem-1",
            },
            headers=headers,
        )
        self.assertEqual(status, 200)
        repeat = json_body(data)["item"]
        self.assertEqual(repeat["id"], item["id"])
        self.assertEqual(repeat["message"], "hello approved")
        self.assertEqual(repeat["approval_id"], "appr-1")

        status, _headers, data = request(
            self.port, "POST", "/api/outbound",
            body={
                "thread_id": "fake:friend3",
                "message": "second",
                "approval_id": "appr-2",
            },
            headers=headers,
        )
        second = json_body(data)["item"]
        self.assertEqual(status, 200)
        self.assertEqual(second["thread_name"], "Friend3")
        self.assertTrue(second["idempotency_key"])

        status, _headers, data = request(
            self.port, "POST", "/api/outbound",
            body={
                "thread_id": "fake:friend3",
                "thread_name": "Custom Name",
                "message": "third",
                "approval_id": "appr-3",
                "force": True,
            },
            headers=headers,
        )
        third = json_body(data)["item"]
        self.assertEqual(status, 200)
        self.assertEqual(third["thread_name"], "Friend3")
        self.assertTrue(third["force"])

        status, _headers, data = request(self.port, "GET", "/api/outbound?limit=50")
        self.assertEqual(status, 200)
        listed = json_body(data)["items"]
        self.assertEqual([row["id"] for row in listed],
                         [third["id"], second["id"], item["id"]])
        for row in listed:
            self.assertEqual(set(row), OUTBOUND_KEYS)
        status, _headers, data = request(self.port, "GET", "/api/outbound?limit=1")
        self.assertEqual(len(json_body(data)["items"]), 1)
        self.assertEqual(json_body(data)["items"][0]["id"], third["id"])
        status, _headers, _data = request(self.port, "GET", "/api/outbound?limit=abc")
        self.assertEqual(status, 400)

        before_count = len(store.list_outbound(200))
        bad_bodies = [
            {"message": "x", "approval_id": "a"},
            {"thread_id": "fake:x", "approval_id": "a"},
            {"thread_id": "fake:x", "message": "x"},
            {"thread_id": "fake:x", "message": "x" * 2001, "approval_id": "a"},
            {"thread_id": "fake:x", "message": "x", "approval_id": "a", "force": "yes"},
            {"thread_id": "fake:x", "message": "x", "approval_id": "a", "idempotency_key": 4},
            {"thread_id": "fake:x", "message": "x", "approval_id": "a", "thread_name": 4},
            {"thread_id": 4, "message": "x", "approval_id": "a"},
            {"thread_id": "fake:x", "message": 4, "approval_id": "a"},
            {"thread_id": "fake:x", "message": "x", "approval_id": 4},
        ]
        for bad in bad_bodies:
            status, _headers, _data = request(
                self.port, "POST", "/api/outbound", body=bad, headers=headers
            )
            self.assertEqual(status, 400, bad)
        self.assertEqual(len(store.list_outbound(200)), before_count)

        # Unknown threads and invalid/spoofed approvals are rejected before enqueue.
        rejected = [
            ({"thread_id": "fake:unknown", "message": "hi", "approval_id": "appr-1"}, 400),
            ({"thread_id": "discord:chan1", "message": "hello approved", "approval_id": "appr-missing"}, 403),
            ({"thread_id": "discord:chan1", "message": "pending message", "approval_id": "appr-pending"}, 403),
            ({"thread_id": "discord:chan1", "message": "wrong tool", "approval_id": "appr-wrong-tool"}, 403),
            ({"thread_id": "discord:chan1", "message": "tampered text", "approval_id": "appr-1"}, 403),
        ]
        for body, expected in rejected:
            status, _headers, data = request(
                self.port, "POST", "/api/outbound", body=body, headers=headers
            )
            self.assertEqual(status, expected, (body, data))
        self.assertEqual(len(store.list_outbound(200)), before_count)

    def test_poll_endpoint_requests_and_waits_for_fresh_poll(self):
        headers = {"Content-Type": "application/json"}
        status, _headers, data = request(
            self.port, "POST", "/api/poll", body={"wait": False}, headers=headers
        )
        self.assertEqual(status, 200, data)
        payload = json_body(data)
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["polled"])
        self.assertTrue(store.get_state("dashboard:poll"))
        store.set_state("dashboard:poll", "")

        # Simulate a live harness: pidfile points to a run.py process and the
        # heartbeat updates with a fresh poll timestamp while the request waits.
        pidfile = self.logs / "harness.pid"
        dummy = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(8)", str(ROOT / "harness" / "run.py")]
        )
        pidfile.write_text(str(dummy.pid))

        def mark_polled():
            time.sleep(0.35)
            stamp = datetime.now(timezone.utc).isoformat()
            store.set_state("harness:heartbeat", json.dumps({
                "pid": dummy.pid, "at": stamp, "state": "polling",
                "source": "discord", "last_poll_ok_at": stamp,
                "last_error": "", "error_streak": 0,
            }))

        thread = threading.Thread(target=mark_polled, daemon=True)
        thread.start()
        try:
            started = time.time()
            status, _headers, data = request(
                self.port, "POST", "/api/poll",
                body={"wait": True, "timeout": 5}, headers=headers,
            )
            elapsed = time.time() - started
        finally:
            thread.join(timeout=2)
            dummy.terminate()
            try:
                dummy.wait(timeout=3)
            except subprocess.TimeoutExpired:
                dummy.kill()
            try:
                pidfile.unlink()
            except OSError:
                pass
            store.set_state("harness:heartbeat", "")
        self.assertEqual(status, 200, data)
        payload = json_body(data)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["polled"], payload)
        self.assertTrue(payload["running"])
        self.assertFalse(payload["paused"])
        self.assertLess(elapsed, 4.5)

    def test_agent_proxy_methods_headers_and_errors(self):
        self.agent.clear()
        status, headers, data = request(
            self.port, "GET", "/api/agent/status?x=1&y=two",
            headers={
                "Authorization": "Bearer secret-token",
                "X-Dispatch-Agent-Token": "extra-token",
            },
        )
        self.assertEqual(status, 200, data)
        self.assertEqual(headers.get("content-type"), "application/json; charset=utf-8")
        self.assertEqual(headers.get("cache-control"), "no-store")
        body = json_body(data)
        self.assertEqual(body["method"], "GET")
        self.assertEqual(body["path"], "/api/agent/status?x=1&y=two")
        record = self.agent.records[-1]
        self.assertEqual(record["method"], "GET")
        self.assertEqual(record["path"], "/api/agent/status?x=1&y=two")
        self.assertEqual(record["headers"].get("authorization"), "Bearer secret-token")
        self.assertEqual(record["headers"].get("x-dispatch-agent-token"), "extra-token")
        self.assertEqual(record["body"], "")

        status, _headers, data = request(
            self.port, "POST", "/api/agent/message?conversation_id=webchat:main",
            body={"text": "hello", "channel": "webchat"},
            headers={"Content-Type": "application/json; charset=utf-8",
                     "Authorization": "Bearer secret-token"},
        )
        self.assertEqual(status, 200, data)
        record = self.agent.records[-1]
        self.assertEqual(record["method"], "POST")
        self.assertEqual(record["path"], "/api/agent/message?conversation_id=webchat:main")
        self.assertEqual(json.loads(record["body"]), {"text": "hello", "channel": "webchat"})
        self.assertEqual(record["headers"].get("authorization"), "Bearer secret-token")

        for method, path, payload in (
            ("PUT", "/api/agent/memory", {"content": "x"}),
            ("PATCH", "/api/agent/memory/2", {"content": "y"}),
            ("DELETE", "/api/agent/memory/2", None),
        ):
            headers_in = {"Content-Type": "application/json"}
            status, _headers, data = request(
                self.port, method, path, body=payload, headers=headers_in
            )
            self.assertEqual(status, 200, (method, data))
            record = self.agent.records[-1]
            self.assertEqual(record["method"], method)
            self.assertEqual(record["path"], path)
            if payload is not None:
                self.assertEqual(json.loads(record["body"]), payload)
            else:
                self.assertEqual(record["body"], "")

        # No client Authorization means no injected token.
        status, _headers, _data = request(self.port, "GET", "/api/agent/status")
        self.assertEqual(status, 200)
        record = self.agent.records[-1]
        self.assertNotIn("authorization", record["headers"])
        self.assertNotIn("x-dispatch-agent-token", record["headers"])

        status, headers, data = request(self.port, "GET", "/api/agent/unauthorized")
        self.assertEqual(status, 401)
        self.assertEqual(headers.get("content-type"), "application/json; charset=utf-8")
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertEqual(json_body(data), {"error": "missing token"})

        status, headers, data = request(self.port, "GET", "/api/agent/fail")
        self.assertEqual(status, 400)
        self.assertEqual(json_body(data), {"error": "bad thing"})

        self.agent.clear()
        status, _headers, _data = request(
            self.port, "POST", "/api/agent/message",
            body={"text": "x"},
            headers={"Content-Type": "application/json",
                     "Origin": f"http://evil.example:{self.port}"},
        )
        self.assertEqual(status, 403)
        status, _headers, _data = request(
            self.port, "POST", "/api/agent/message", body={"text": "x"}
        )
        self.assertEqual(status, 415)
        status, _headers, _data = request(
            self.port, "POST", "/api/agent/message",
            body=[],
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 400)
        status, _headers, _data = request(
            self.port, "GET", "/api/agent/status",
            headers={"Host": f"evil.example:{self.port}"},
        )
        self.assertEqual(status, 403)
        self.assertEqual(self.agent.records, [])

    def test_agent_proxy_unreachable_returns_502(self):
        dead_port = free_port()
        dash_port = free_port()
        proc, handle = self.start_dashboard(dash_port, f"http://127.0.0.1:{dead_port}")
        self.__class__.extra_procs = getattr(self.__class__, "extra_procs", [])
        self.__class__.extra_procs.append(proc)
        try:
            status, headers, data = request(dash_port, "GET", "/api/agent/status")
            self.assertEqual(status, 502)
            self.assertEqual(json_body(data), {"error": "agent daemon unreachable"})
            self.assertEqual(headers.get("content-type"), "application/json; charset=utf-8")
            self.assertEqual(headers.get("cache-control"), "no-store")
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    proc.kill()
            handle.close()


class OutboundConsumerTests(unittest.TestCase):
    class Source:
        name = "fake"

        def __init__(self, result=None, error=None):
            self.sent = []
            self.result = result
            self.error = error

        def send(self, thread_id, text, reply_to=None):
            self.sent.append((thread_id, text))
            if self.error is not None:
                raise self.error
            if self.result is not None:
                return dict(self.result)
            return {"ok": True, "id": f"ext-{len(self.sent)}"}

    def setUp(self):
        self.old_db = store.DB
        self.old_env = {
            key: os.environ.get(key)
            for key in (
                "HARNESS_OUTBOUND_QUEUE",
                "HARNESS_LOG_DIR", "HARNESS_LOG_LEVEL", "DISPATCH_AGENT_DB",
            )
        }
        self.temp = Path(tempfile.mkdtemp(prefix="outbound-run-"))
        self.db = self.temp / "harness.db"
        self.logs = self.temp / "logs"
        os.environ["HARNESS_LOG_DIR"] = str(self.logs)
        os.environ["HARNESS_LOG_LEVEL"] = "ERROR"
        os.environ["HARNESS_OUTBOUND_QUEUE"] = "1"
        self.agent_db = self.temp / "agent.db"
        os.environ["DISPATCH_AGENT_DB"] = str(self.agent_db)
        with sqlite3.connect(self.agent_db) as agent_conn:
            agent_conn.execute(
                "create table if not exists approvals (id text primary key, status text not null, tool text not null, args text not null)"
            )
        use_db(self.db)
        store.init()
        store.set_state("control:paused", "0")
        for thread_id, name in (
            ("fake:friend5", "Friend5"),
            ("fake:friend3", "Friend3"),
            ("fake:friend2", "friend2"),
            ("fake:friend4", "Friend4"),
            ("fake:suyog", "Suyog"),
            ("fake:kaida", "Kaida"),
            ("fake:paused", "Friend5"),
        ):
            store.save_thread_messages([{
                "id": f"seed:{thread_id}", "thread_id": thread_id, "thread_name": name,
                "author": name, "text": "seed", "ts": "2026-12-14T09:00:00+00:00",
                "is_me": False, "is_ai": False, "media": {},
            }])

    def tearDown(self):
        for key, value in self.old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        store.DB = self.old_db
        shutil.rmtree(self.temp, ignore_errors=True)

    def enqueue(self, thread_id, message, name, approval="appr", force=False, key=None, seed_approval=True):
        if approval == "appr":
            approval = f"appr-{time.time_ns()}"
        if approval and seed_approval:
            path = Path(os.environ["DISPATCH_AGENT_DB"])
            args = json.dumps({"thread_id": thread_id, "text": message}, separators=(",", ":"))
            with sqlite3.connect(path) as agent_conn:
                agent_conn.execute(
                    "create table if not exists approvals (id text primary key, status text not null, tool text not null, args text not null)"
                )
                agent_conn.execute(
                    "insert or replace into approvals (id, status, tool, args) values (?,?,?,?)",
                    (approval, "approved", "dispatch_send_dm", args),
                )
        return store.enqueue_outbound(
            thread_id, message, approval, force=force,
            idempotency_key=key or f"key-{message}-{time.time_ns()}",
            thread_name=name,
        )

    def events(self):
        path = self.logs / "events.jsonl"
        if not path.exists():
            return []
        rows = []
        for line in path.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
        return rows

    def test_disabled_dry_run_and_global_pause_leave_queued(self):
        item = self.enqueue("fake:friend5", "hello", "Friend5")
        source = self.Source()
        for value in ("0", "false", "no", "FALSE", None):
            if value is None:
                os.environ.pop("HARNESS_OUTBOUND_QUEUE", None)
            else:
                os.environ["HARNESS_OUTBOUND_QUEUE"] = value
            self.assertEqual(run.send_outbound([source], True), 0)
            self.assertEqual(store.get_outbound(item["id"])["status"], "queued")
        os.environ["HARNESS_OUTBOUND_QUEUE"] = "1"
        self.assertEqual(run.send_outbound([source], False), 0)
        self.assertEqual(store.get_outbound(item["id"])["status"], "queued")
        store.set_state("control:paused", "1")
        self.assertEqual(run.send_outbound([source], True), 0)
        self.assertEqual(store.get_outbound(item["id"])["status"], "queued")
        store.set_state("control:paused", "0")
        self.assertEqual(source.sent, [])

    def test_sensitive_lanes_require_valid_approval(self):
        source = self.Source()
        for thread_id, name in (
            ("fake:friend2", "friend2"),
            ("fake:friend4", "Friend4"),
            ("fake:suyog", "Suyog"),
            # A spoofed thread_name in the queue row must still resolve to the
            # canonical thread identity from the store.
            ("fake:friend2", "Friend5"),
            ("fake:friend4", "Friend5"),
        ):
            item = self.enqueue(thread_id, f"approved {name} {thread_id}", name)
            self.assertEqual(run.send_outbound([source], True), 1)
            row = store.get_outbound(item["id"])
            self.assertEqual(row["status"], "sent", row)
            self.assertEqual(source.sent[-1][0], thread_id)
        self.assertEqual(len(source.sent), 5)

        item = self.enqueue("fake:friend2", "no approval", "friend2", approval="", seed_approval=False)
        self.assertEqual(run.send_outbound([source], True), 0)
        row = store.get_outbound(item["id"])
        self.assertEqual(row["status"], "error")
        self.assertIn("approval", row["error"])
        self.assertEqual(len(source.sent), 5)

    def test_group_thread_and_paused_force_guards(self):
        store.add_message({
            "id": "discord:grp", "platform": "discord", "thread_id": "discord:group1",
            "thread_name": "Friend5, Friend3", "sender": "Friend5", "sender_id": "u1",
            "text": "hi", "ts": "2026-12-14T10:00:00+00:00", "is_group": True,
            "recent": [],
        })
        source = self.Source()
        group = self.enqueue("discord:group1", "group msg", "Friend5, Friend3")
        self.assertEqual(run.send_outbound([source], True), 0)
        self.assertEqual(store.get_outbound(group["id"])["error"], "group thread")

        store.set_thread_paused("fake:paused", True)
        denied = self.enqueue("fake:paused", "paused no force", "Friend5")
        self.assertEqual(run.send_outbound([source], True), 0)
        self.assertEqual(store.get_outbound(denied["id"])["error"], "thread paused")

        empty_approval = self.enqueue(
            "fake:paused", "paused empty approval", "Friend5", approval="", force=True
        )
        self.assertEqual(run.send_outbound([source], True), 0)
        self.assertEqual(store.get_outbound(empty_approval["id"])["error"], "thread paused")

        forced = self.enqueue(
            "fake:paused", "paused forced", "Friend5", approval="force-approval", force=True
        )
        self.assertEqual(run.send_outbound([source], True), 1)
        self.assertEqual(store.get_outbound(forced["id"])["status"], "sent")
        self.assertEqual(source.sent, [("fake:paused", "paused forced")])

    def test_missing_source(self):
        source = self.Source()
        source.name = "discord"
        item = self.enqueue("fake:friend5", "no source", "Friend5")
        self.assertEqual(run.send_outbound([source], True), 0)
        row = store.get_outbound(item["id"])
        self.assertEqual(row["status"], "error")
        self.assertEqual(row["error"], "no source")
        self.assertEqual(source.sent, [])

    def test_success_side_effects_idempotency_and_one_send_per_call(self):
        source = self.Source()
        first = self.enqueue(
            "fake:friend5", "hello outbound", "Friend5", approval="appr-1", key="idem-key"
        )
        duplicate = store.enqueue_outbound(
            "fake:friend5", "duplicate", "Friend5", "appr-2", idempotency_key="idem-key"
        )
        self.assertEqual(duplicate["id"], first["id"])
        self.assertEqual(run.send_outbound([source], True), 1)
        row = store.get_outbound(first["id"])
        self.assertEqual(row["status"], "sent")
        self.assertEqual(row["external_id"], "ext-1")
        self.assertEqual(source.sent, [("fake:friend5", "hello outbound")])
        with store.conn() as db:
            reply = db.execute(
                "select * from replies where incoming_id = ?",
                (f"outbound:{first['id']}",),
            ).fetchone()
            sent_message = db.execute(
                "select * from thread_messages where id = ?", ("ext-1",)
            ).fetchone()
        self.assertEqual(reply["status"], "sent")
        self.assertEqual(reply["sent_id"], "ext-1")
        self.assertEqual(reply["text"], "hello outbound")
        self.assertEqual(sent_message["text"], "hello outbound")
        self.assertEqual(sent_message["is_ai"], 1)
        events = self.events()
        sent_events = [event for event in events if event.get("event") == "outbound_sent"]
        self.assertEqual(len(sent_events), 1)
        self.assertEqual(sent_events[0]["id"], first["id"])
        self.assertEqual(sent_events[0]["external_id"], "ext-1")
        self.assertEqual(sent_events[0]["approval_id"], "appr-1")

        second = self.enqueue("fake:friend3", "second", "Friend3")
        third = self.enqueue("fake:friend5", "third", "Friend5")
        self.assertEqual(run.send_outbound([source], True), 1)
        self.assertEqual(store.get_outbound(second["id"])["status"], "sent")
        self.assertEqual(store.get_outbound(third["id"])["status"], "queued")
        self.assertEqual(len(source.sent), 2)
        self.assertEqual(run.send_outbound([source], True), 1)
        self.assertEqual(store.get_outbound(third["id"])["status"], "sent")
        self.assertEqual(len(source.sent), 3)

    def test_send_failure_and_exception_mark_error(self):
        failed = self.enqueue("fake:friend5", "will fail", "Friend5")
        source = self.Source(result={"ok": False, "error": "boom"})
        self.assertEqual(run.send_outbound([source], True), 0)
        row = store.get_outbound(failed["id"])
        self.assertEqual(row["status"], "error")
        self.assertEqual(row["error"], "boom")
        self.assertEqual(row["external_id"], "")
        failed_events = [
            event for event in self.events() if event.get("event") == "outbound_failed"
        ]
        self.assertTrue(any(event["id"] == failed["id"] and event["error"] == "boom"
                            for event in failed_events))

        crashed = self.enqueue("fake:friend5", "will raise", "Friend5")
        crashing = self.Source(error=RuntimeError("kaboom"))
        self.assertEqual(run.send_outbound([crashing], True), 0)
        row = store.get_outbound(crashed["id"])
        self.assertEqual(row["status"], "error")
        self.assertEqual(row["error"], "kaboom")

    def test_approval_verification_against_agent_db_and_spoofed_thread(self):
        agent_db = self.temp / "agent.db"
        conn = sqlite3.connect(agent_db)
        try:
            conn.execute(
                "create table if not exists approvals (id text primary key, status text not null, tool text not null, args text not null)"
            )
            rows = [
                ("good", "approved", "dispatch_send_dm", "fake:friend5", "hello verified"),
                ("pending", "pending", "dispatch_send_dm", "fake:friend5", "hello pending"),
                ("wrong-tool", "approved", "coding_merge", "fake:friend5", "hello wrong tool"),
                ("other-thread", "approved", "dispatch_send_dm", "fake:friend3", "hello verified"),
            ]
            for ident, status, tool, thread_id, text in rows:
                args = json.dumps({"thread_id": thread_id, "text": text}, separators=(",", ":"))
                conn.execute(
                    "insert into approvals (id, status, tool, args) values (?,?,?,?)",
                    (ident, status, tool, args),
                )
            conn.commit()
        finally:
            conn.close()
        os.environ["DISPATCH_AGENT_DB"] = str(agent_db)
        source = self.Source()
        good = self.enqueue("fake:friend5", "hello verified", "Friend5", approval="good")
        self.assertEqual(run.send_outbound([source], True), 1)
        self.assertEqual(store.get_outbound(good["id"])["status"], "sent")

        cases = [
            ("fake:friend5", "tampered message", "good", "approval message mismatch"),
            ("fake:friend5", "hello pending", "pending", "approval pending"),
            ("fake:friend5", "hello wrong tool", "wrong-tool", "approval is for another tool"),
            ("fake:friend5", "hello verified", "other-thread", "approval thread mismatch"),
            ("fake:friend5", "hello verified", "missing", "approval not found"),
        ]
        for thread_id, message, approval_id, expected in cases:
            item = self.enqueue(thread_id, message, "Friend5", approval=approval_id, seed_approval=False)
            self.assertEqual(run.send_outbound([source], True), 0)
            row = store.get_outbound(item["id"])
            self.assertEqual(row["status"], "error", row)
            self.assertIn(expected, row["error"])
        self.assertEqual(len(source.sent), 1)

        # A spoofed queue row label still resolves to the canonical thread and
        # sends only with an approval matching that canonical thread and text.
        conn = sqlite3.connect(agent_db)
        try:
            conn.execute(
                "insert into approvals (id, status, tool, args) values (?,?,?,?)",
                ("approved-friend2", "approved", "dispatch_send_dm",
                 json.dumps({"thread_id": "fake:friend2", "text": "spoofed"}, separators=(",", ":"))),
            )
            conn.commit()
        finally:
            conn.close()
        spoof = self.enqueue("fake:friend2", "spoofed", "Friend5", approval="approved-friend2")
        self.assertEqual(run.send_outbound([source], True), 1)
        self.assertEqual(store.get_outbound(spoof["id"])["status"], "sent")
        self.assertEqual(source.sent[-1], ("fake:friend2", "spoofed"))
        self.assertEqual(len(source.sent), 2)

    def test_recover_sending_startup_helper(self):
        item = self.enqueue("fake:friend5", "in flight", "Friend5")
        self.assertTrue(store.set_outbound_sending(item["id"]))
        self.assertEqual(store.recover_outbound_sending(), 1)
        row = store.get_outbound(item["id"])
        self.assertEqual(row["status"], "error")
        self.assertEqual(row["error"], "uncertain: interrupted while sending")
        self.assertEqual(store.recover_outbound_sending(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
