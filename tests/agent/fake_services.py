"""Fake HTTP services and fixtures for agent tests. No live data or ports."""

from __future__ import annotations

import json
import os
import socket
import stat
import subprocess
import tempfile
import threading
import time
from email import policy as email_policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class BackgroundServer:
    def __init__(self, handler_cls):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

    def stop(self):
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass


def json_reply(handler, payload, status=200):
    body = json.dumps(payload).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def read_json(handler):
    length = int(handler.headers.get("Content-Length") or 0)
    if not length:
        return {}
    try:
        return json.loads(handler.rfile.read(length) or b"{}")
    except ValueError:
        return {}


def parse_multipart(raw, content_type):
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode()
    message = BytesParser(policy=email_policy.default).parsebytes(header + raw)
    fields = {}
    files = {}
    if not message.is_multipart():
        return fields, files
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name:
            continue
        payload = part.get_payload(decode=True) or b""
        filename = part.get_filename()
        if filename is not None:
            files[name] = {
                "filename": filename,
                "content_type": part.get_content_type(),
                "bytes": payload,
            }
        else:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, files


class FakeModel:
    def __init__(self):
        self.requests = []
        self.responses = []
        self.responder = None
        self.lock = threading.Lock()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                body = read_json(self)
                with parent.lock:
                    parent.requests.append(body)
                    if parent.responder is not None:
                        response = parent.responder(body)
                    elif parent.responses:
                        response = parent.responses.pop(0)
                    else:
                        response = {"content": "ok"}
                if callable(response):
                    response = response(body)
                status = int(response.get("_status") or 200)
                if status >= 400:
                    json_reply(self, {"error": {"message": str(response.get("error") or "fake model error")}}, status=status)
                    return
                content = response.get("content", "")
                tool_calls = []
                for index, call in enumerate(response.get("tool_calls") or []):
                    if isinstance(call, dict):
                        name = call["name"]
                        args = call.get("arguments") or call.get("args") or {}
                        call_id = call.get("id") or f"call_{len(parent.requests)}_{index}"
                    else:
                        name, args = call
                        call_id = f"call_{len(parent.requests)}_{index}"
                    tool_calls.append({
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)},
                    })
                message = {"role": "assistant", "content": content or None}
                if tool_calls:
                    message["tool_calls"] = tool_calls
                json_reply(self, {"id": "chatcmpl-fake", "choices": [{"message": message}]})

        self.server = BackgroundServer(Handler)
        self.url = self.server.base + "/v1/chat/completions"

    def queue(self, **response):
        with self.lock:
            self.responses.append(response)

    def set_responder(self, responder):
        with self.lock:
            self.responder = responder

    def stop(self):
        self.server.stop()


class FakeTemuBot:
    def __init__(self, threads=None):
        self.threads = threads if threads is not None else [
            {
                "thread_id": "discord:roger",
                "name": "Roger",
                "lane": "roger",
                "paused": True,
                "ai": False,
                "hyper": False,
                "current": True,
                "last_text": "yo",
                "last_ts": "2026-12-14T20:00:00+00:00",
                "last_author": "Roger",
            },
            {
                "thread_id": "discord:pivonka",
                "name": "pivonka",
                "lane": "pivonka",
                "paused": True,
                "ai": False,
                "hyper": False,
                "current": True,
                "last_text": "wild",
                "last_ts": "2026-12-14T19:00:00+00:00",
                "last_author": "pivonka",
            },
        ]
        self.outbound = {}
        self.outbound_order = []
        self.needs = []
        self.posts = []
        self.presence = {
            "ok": True,
            "status": "ok",
            "source": "fake",
            "error": "",
            "updated_at": "2026-12-14T20:05:00+00:00",
            "collected_at": "2026-12-14T20:05:00+00:00",
            "stale": False,
            "counts": {"online": 1, "idle": 0, "dnd": 0, "offline": 1},
            "items": [
                {
                    "id": "1001",
                    "name": "Roger",
                    "username": "roger",
                    "global_name": "Roger",
                    "nickname": "",
                    "status": "online",
                    "activities": ["VS Code"],
                    "client_status": {"desktop": "online"},
                    "updated_at": "2026-12-14T20:04:00+00:00",
                    "thread_id": "discord:roger",
                    "stale": False,
                },
                {
                    "id": "1002",
                    "name": "pivonka",
                    "username": "pivonka",
                    "global_name": "pivonka",
                    "nickname": "",
                    "status": "offline",
                    "activities": [],
                    "client_status": {},
                    "updated_at": "2026-12-14T20:04:00+00:00",
                    "thread_id": "discord:pivonka",
                    "stale": False,
                },
            ],
        }
        self.lock = threading.Lock()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                path = urlparse(self.path).path
                if path == "/api/status":
                    json_reply(self, {"running": True, "paused": False, "reply_lanes": ["roger"]})
                elif path == "/api/threads":
                    json_reply(self, {"items": parent.threads})
                elif path == "/api/presence":
                    json_reply(self, parent.presence)
                elif path.startswith("/api/thread/"):
                    json_reply(self, {
                        "thread_id": path.rsplit("/", 1)[-1], "name": "Roger", "paused": True, "ai": False,
                        "messages": [{
                            "who": "them", "author": "Roger", "text": "yo", "ts": "2026-12-14T20:00:00+00:00",
                            "media": {"attachments": [{
                                "kind": "image", "type": "image/png", "name": "shot.png",
                                "local": "/media/shot.png", "url": "https://cdn.example/shot.png",
                            }], "embeds": []},
                            "has_media": True,
                        }],
                    })
                elif path == "/media/shot.png":
                    body = b"\x89PNG\r\n\x1a\n" + b"fake-discord-media" * 4
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/api/needs":
                    with parent.lock:
                        json_reply(self, {"items": list(parent.needs)})
                elif path == "/api/lanes":
                    json_reply(self, {"items": []})
                elif path == "/api/standing":
                    json_reply(self, {"items": []})
                elif path == "/api/advice":
                    json_reply(self, {"items": []})
                elif path == "/api/log":
                    json_reply(self, {"lines": []})
                elif path == "/api/outbound":
                    json_reply(self, {"items": [parent.outbound[k] for k in reversed(parent.outbound_order)]})
                else:
                    json_reply(self, {"error": "not found"}, 404)

            def do_POST(self):
                path = urlparse(self.path).path
                body = read_json(self)
                with parent.lock:
                    parent.posts.append({"path": path, "body": body})
                if path == "/api/poll":
                    now = "2026-12-14T20:00:01+00:00"
                    json_reply(self, {
                        "ok": True,
                        "requested_at": now,
                        "polled": True,
                        "waited": bool(body.get("wait", True)),
                        "running": True,
                        "paused": False,
                        "last_poll_ok_at": now,
                    })
                    return
                if path == "/api/outbound":
                    key = body.get("idempotency_key") or f"auto-{len(parent.outbound_order)}"
                    existing = parent.outbound.get(key)
                    if existing:
                        json_reply(self, {"item": existing})
                        return
                    item = {
                        "id": len(parent.outbound_order) + 1,
                        "idempotency_key": key,
                        "thread_id": body.get("thread_id"),
                        "thread_name": body.get("thread_name") or "",
                        "message": body.get("message"),
                        "approval_id": body.get("approval_id"),
                        "force": bool(body.get("force")),
                        "status": "queued",
                        "error": "",
                        "external_id": "",
                        "created_at": "2026-12-14T20:00:00+00:00",
                        "updated_at": "2026-12-14T20:00:00+00:00",
                    }
                    parent.outbound[key] = item
                    parent.outbound_order.append(key)
                    json_reply(self, {"item": item})
                    return
                json_reply(self, {"ok": True})

        self.server = BackgroundServer(Handler)
        self.url = self.server.base

    def stop(self):
        self.server.stop()


class FakeTelegram:
    def __init__(self, token="test-token"):
        self.token = token
        self.updates = []
        self.sent = []
        self.photos = []
        self.edits = []
        self.callbacks = []
        self.files = {}
        self.next_update = 100
        self.lock = threading.Lock()
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                parsed = urlparse(self.path)
                if parsed.path == f"/bot{parent.token}/getUpdates":
                    query = parse_qs(parsed.query)
                    offset = int((query.get("offset") or ["0"])[0] or 0)
                    with parent.lock:
                        result = [u for u in parent.updates if int(u["update_id"]) >= offset]
                    json_reply(self, {"ok": True, "result": result})
                    return
                prefix = f"/file/bot{parent.token}/"
                if parsed.path.startswith(prefix):
                    rel = parsed.path[len(prefix):]
                    with parent.lock:
                        entry = next((item for item in parent.files.values() if item["path"] == rel), None)
                    if entry:
                        body = entry["bytes"]
                        self.send_response(200)
                        self.send_header("Content-Type", "image/jpeg")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                json_reply(self, {"ok": False, "description": "not found"}, 404)

            def do_POST(self):
                parsed = urlparse(self.path)
                if parsed.path == f"/bot{parent.token}/sendPhoto":
                    length = int(self.headers.get("Content-Length") or 0)
                    raw = self.rfile.read(length) if length else b""
                    fields, files = parse_multipart(raw, self.headers.get("Content-Type") or "")
                    photo = files.get("photo") or {}
                    with parent.lock:
                        parent.photos.append({
                            "chat_id": fields.get("chat_id", ""),
                            "caption": fields.get("caption", ""),
                            "filename": photo.get("filename", ""),
                            "content_type": photo.get("content_type", ""),
                            "bytes": photo.get("bytes", b""),
                        })
                        mid = len(parent.sent) + len(parent.photos) + 100
                    json_reply(self, {"ok": True, "result": {"message_id": mid}})
                    return
                body = read_json(self)
                if parsed.path == f"/bot{parent.token}/sendMessage":
                    with parent.lock:
                        parent.sent.append(body)
                        mid = len(parent.sent)
                    json_reply(self, {"ok": True, "result": {"message_id": mid}})
                    return
                if parsed.path == f"/bot{parent.token}/editMessageText":
                    with parent.lock:
                        parent.edits.append(body)
                    json_reply(self, {"ok": True, "result": True})
                    return
                if parsed.path == f"/bot{parent.token}/answerCallbackQuery":
                    with parent.lock:
                        parent.callbacks.append(body)
                    json_reply(self, {"ok": True, "result": True})
                    return
                if parsed.path == f"/bot{parent.token}/getFile":
                    file_id = str(body.get("file_id") or "")
                    with parent.lock:
                        entry = parent.files.get(file_id)
                    if not entry:
                        json_reply(self, {"ok": False, "description": "file not found"}, 400)
                        return
                    json_reply(self, {"ok": True, "result": {
                        "file_id": file_id,
                        "file_path": entry["path"],
                        "file_size": len(entry["bytes"]),
                    }})
                    return
                json_reply(self, {"ok": False, "description": "not found"}, 404)

        self.server = BackgroundServer(Handler)
        self.base = self.server.base

    def push_message(self, text, chat_id=555, user_id=42, username=None):
        update_id = self.next_update
        self.next_update += 1
        sender = {"id": user_id}
        if username:
            sender["username"] = username
        with self.lock:
            self.updates.append({
                "update_id": update_id,
                "message": {
                    "message_id": update_id,
                    "chat": {"id": chat_id},
                    "from": sender,
                    "text": text,
                },
            })
        return update_id

    def push_photo(self, data, caption="", chat_id=555, user_id=42, username=None, file_id=None):
        update_id = self.next_update
        self.next_update += 1
        file_id = file_id or f"photo-{update_id}"
        with self.lock:
            self.files[file_id] = {
                "path": f"photos/{file_id}.jpg",
                "bytes": bytes(data),
            }
        sender = {"id": user_id}
        if username:
            sender["username"] = username
        message = {
            "message_id": update_id,
            "chat": {"id": chat_id},
            "from": sender,
            "photo": [
                {"file_id": file_id, "file_unique_id": file_id, "width": 2, "height": 2, "file_size": len(data)},
            ],
        }
        if caption:
            message["caption"] = caption
        with self.lock:
            self.updates.append({
                "update_id": update_id,
                "message": message,
            })
        return update_id

    def push_callback(self, data, user_id=42, username=None, chat_id=555, message_id=1):
        update_id = self.next_update
        self.next_update += 1
        sender = {"id": user_id}
        if username:
            sender["username"] = username
        with self.lock:
            self.updates.append({
                "update_id": update_id,
                "callback_query": {
                    "id": f"cb-{update_id}",
                    "from": sender,
                    "message": {"message_id": message_id, "chat": {"id": chat_id}},
                    "data": data,
                },
            })
        return update_id

    def wait_sent(self, count=1, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                if len(self.sent) >= count:
                    return list(self.sent)
            time.sleep(0.1)
        with self.lock:
            return list(self.sent)

    def wait_edit(self, count=1, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                if len(self.edits) >= count:
                    return list(self.edits)
            time.sleep(0.1)
        with self.lock:
            return list(self.edits)

    def wait_photo(self, count=1, timeout=10):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                if len(self.photos) >= count:
                    return list(self.photos)
            time.sleep(0.1)
        with self.lock:
            return list(self.photos)

    def stop(self):
        self.server.stop()


class FakeWeb:
    """Tiny search RSS and page server for web tool tests."""

    def __init__(self):
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                host = self.headers.get("Host") or "127.0.0.1"
                base = f"http://{host}"
                if parsed.path == "/search":
                    term = (query.get("q") or [""])[0]
                    body = (
                        '<?xml version="1.0" encoding="utf-8"?>'
                        '<rss version="2.0"><channel><title>Fake Search</title>'
                        f'<item><title>Pocket Lab result for {term}</title>'
                        f'<link>{base}/page</link>'
                        '<description>Pocket Lab is a tiny desk robot.</description></item>'
                        f'<item><title>Second result</title><link>{base}/page2</link>'
                        '<description>Another snippet.</description></item>'
                        '</channel></rss>'
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/rss+xml")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parsed.path == "/page":
                    body = (
                        "<html><head><title>Pocket Lab Page</title><style>.x{}</style></head>"
                        "<body><main><h1>Pocket Lab</h1><p>Focus timer details and break nudges.</p></main>"
                        "<script>ignore me</script></body></html>"
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parsed.path == "/clickpage":
                    body = (
                        "<html><head><title>Click Page</title></head><body><main>"
                        "<h1>Click Page</h1><input id=\"name\" placeholder=\"name\">"
                        "<button id=\"go\" onclick=\"document.getElementById('out').textContent='clicked-ok done'\">Go</button>"
                        "<p id=\"out\">waiting</p></main></body></html>"
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                json_reply(self, {"error": "not found"}, 404)

        self.server = BackgroundServer(Handler)
        self.base = self.server.base

    def stop(self):
        self.server.stop()


def make_fixture_repo(root=None):
    root = Path(root or tempfile.mkdtemp(prefix="dispatch-repo-"))
    repo = root / "sample-project"
    repo.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "test@local"], cwd=repo, check=True)
    (repo / "README.md").write_text("# sample\n\nold readme\n")
    subprocess.run(["git", "add", "README.md"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True)
    return repo


def make_fake_worker(path, mode="edit_readme"):
    path = Path(path)
    if mode == "edit_readme":
        body = """#!/usr/bin/env python3
import os
from pathlib import Path
Path("README.md").write_text("# sample\\n\\nnew readme from dispatch\\n")
print('{"event":"done","text":"updated README"}')
"""
    elif mode == "bad_path":
        body = """#!/usr/bin/env python3
from pathlib import Path
Path("outside.txt").write_text("oops\\n")
print("wrote outside allowed path")
"""
    elif mode == "self_commit_bad":
        body = """#!/usr/bin/env python3
import subprocess
from pathlib import Path
Path("outside.txt").write_text("oops\\n")
subprocess.run(["git", "add", "-A"], check=True)
subprocess.run(["git", "-c", "user.name=Worker", "-c", "user.email=worker@local",
                "commit", "-q", "-m", "sneaky"], check=True)
print("committed outside file")
"""
    elif mode == "rename_bad":
        body = """#!/usr/bin/env python3
import subprocess
subprocess.run(["git", "mv", "-f", "secret.txt", "README.md"], check=True)
print("renamed secret over readme")
"""
    elif mode == "scope_retry":
        body = """#!/usr/bin/env python3
import json, sys
from pathlib import Path
args = sys.argv[1:]
with Path(__file__).with_suffix(".log").open("a") as fh:
    fh.write(json.dumps(args) + "\\n")
state = Path(__file__).with_suffix(".count")
count = int(state.read_text()) + 1 if state.exists() else 1
state.write_text(str(count))
session = args[args.index("--session") + 1] if "--session" in args else "ses_scope_retry_1"
print(json.dumps({"type": "text", "sessionID": session, "text": "working"}), flush=True)
if count == 1:
    Path("outside.txt").write_text("oops\\n")
    print(json.dumps({"type": "text", "sessionID": session, "text": "wrote outside by mistake"}), flush=True)
else:
    Path("README.md").write_text("# sample\\n\\nfixed inside scope\\n")
    print(json.dumps({"type": "text", "sessionID": session, "text": "fixed readme inside scope"}), flush=True)
"""
    elif mode == "two_turn_readme":
        body = """#!/usr/bin/env python3
import json, sys
from pathlib import Path
args = sys.argv[1:]
with Path(__file__).with_suffix(".log").open("a") as fh:
    fh.write(json.dumps(args) + "\\n")
state = Path(__file__).with_suffix(".count")
count = int(state.read_text()) + 1 if state.exists() else 1
state.write_text(str(count))
session = args[args.index("--session") + 1] if "--session" in args else "ses_two_turn_1"
if count == 1:
    Path("README.md").write_text("# sample\\n\\nfirst draft\\n")
    print(json.dumps({"type": "text", "sessionID": session, "text": "first pass done"}), flush=True)
else:
    Path("README.md").write_text("# sample\\n\\nfinal readme after followup\\n")
    print(json.dumps({"type": "text", "sessionID": session, "text": "finished after follow-up"}), flush=True)
"""
    elif mode == "live_interrupt":
        body = """#!/usr/bin/env python3
import json, sys, time
from pathlib import Path
args = sys.argv[1:]
with Path(__file__).with_suffix(".log").open("a") as fh:
    fh.write(json.dumps(args) + "\\n")
state = Path(__file__).with_suffix(".count")
count = int(state.read_text()) + 1 if state.exists() else 1
state.write_text(str(count))
session = args[args.index("--session") + 1] if "--session" in args else "ses_live_interrupt_1"
print(json.dumps({"type": "text", "sessionID": session, "text": "starting work"}), flush=True)
if count == 1:
    Path("README.md").write_text("# sample\\n\\npartial edit\\n")
    print(json.dumps({"type": "text", "sessionID": session, "text": "rewriting the whole readme and unrelated stuff"}), flush=True)
    time.sleep(30)
else:
    Path("README.md").write_text("# sample\\n\\nfixed after redirect\\n")
    print(json.dumps({"type": "text", "sessionID": session, "text": "fixed the readme after redirect"}), flush=True)
"""
    elif mode == "sleep":
        body = """#!/usr/bin/env python3
import time
time.sleep(60)
"""
    else:
        body = "#!/usr/bin/env python3\nprint('ok')\n"
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path
