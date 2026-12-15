#!/usr/bin/env python3
"""Local fake DM service for process-level harness tests.

No Discord, no network, no auth. Threads and messages live in memory and are
driven by deterministic control endpoints. The fake harness source polls /poll
with a numeric cursor.

Endpoints:
  POST /control/reset
  POST /control/thread      {"id": "friend5", "name": "Friend5"}
  POST /control/incoming    {"thread_id": "friend5", "text": "yo"}
  POST /control/outgoing    {"thread_id": "friend5", "text": "hi", "ai": true}
  POST /control/presence    {"thread_id": "friend5", "status": "online", "activities": ["VS Code"]}
  GET  /control/presence
  GET  /control/outbox?thread_id=friend5
  GET  /control/state
  GET  /poll?cursor=0
  GET  /health
"""

import argparse
import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

LOCK = threading.RLock()
THREADS = {}
MESSAGES = []
PRESENCES = {}
NEXT_SEQ = 1
ME = {"id": "me", "name": "You"}
PRESENCE_STATUSES = ("online", "idle", "dnd", "offline")


def now_iso(value=None):
    if value:
        return str(value)
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def normalize_thread(value):
    text = str(value or "").strip()
    return text.split(":", 1)[1] if text.startswith("fake:") else text


def public_thread(thread):
    return {
        "id": thread["id"],
        "name": thread["name"],
        "created_at": thread["created_at"],
        "message_count": sum(1 for item in MESSAGES if item["thread_id"] == thread["id"]),
    }


def thread_for(thread_id, name=None):
    thread_id = normalize_thread(thread_id)
    if not thread_id:
        raise ValueError("thread_id required")
    thread = THREADS.get(thread_id)
    if not thread:
        thread = {
            "id": thread_id,
            "name": (name or thread_id)[:120],
            "created_at": now_iso(),
        }
        THREADS[thread_id] = thread
    elif name:
        thread["name"] = str(name)[:120]
    return thread


def find_message(message_id):
    if not message_id:
        return None
    for item in MESSAGES:
        if item["id"] == message_id:
            return item
    return None


def append_message(thread_id, text, author, author_id, is_me=False, ai=False,
                   ts=None, reply_to=""):
    global NEXT_SEQ
    thread = thread_for(thread_id)
    seq = NEXT_SEQ
    NEXT_SEQ += 1
    message_id = f"m{seq}"
    parent = find_message(str(reply_to or ""))
    item = {
        "seq": seq,
        "id": message_id,
        "thread_id": thread["id"],
        "thread_name": thread["name"],
        "author_id": str(author_id or ("me" if is_me else f"u:{thread['id']}"))[:80],
        "author": str(author or ("You" if is_me else thread["name"]))[:120],
        "text": str(text or "")[:4000],
        "ts": now_iso(ts),
        "is_me": bool(is_me),
        "ai": bool(ai),
        "reply_to_id": parent["id"] if parent else "",
        "reply_to_author_id": parent["author_id"] if parent else "",
        "reply_to_author": parent["author"] if parent else "",
        "reply_to_text": (parent["text"] if parent else "")[:300],
        "attachments": [],
        "embeds": [],
    }
    MESSAGES.append(item)
    return item


def outbox(thread_id=None):
    thread_id = normalize_thread(thread_id)
    return [
        item for item in MESSAGES
        if item["is_me"] and (not thread_id or item["thread_id"] == thread_id)
    ]


def presence_item(body):
    thread_slug = normalize_thread(body.get("thread_id") or body.get("thread") or "")
    thread_id = f"fake:{thread_slug}" if thread_slug else str(body.get("thread_id") or "")
    pid = str(
        body.get("id")
        or body.get("user_id")
        or (f"u:{thread_slug}" if thread_slug else "")
        or body.get("name")
        or "unknown"
    )
    status = str(body.get("status") or "online").strip().lower()
    if status not in PRESENCE_STATUSES:
        status = "offline"
    name = str(body.get("name") or body.get("global_name") or body.get("username") or pid)[:120]
    activities = body.get("activities") or []
    if not isinstance(activities, list):
        activities = []
    activities = [str(item)[:100] for item in activities[:4] if item]
    client_status = body.get("client_status")
    if not isinstance(client_status, dict):
        client_status = {"desktop": status} if status != "offline" else {}
    return {
        "id": pid,
        "thread_id": thread_id,
        "username": str(body.get("username") or (thread_slug or pid))[:80],
        "global_name": str(body.get("global_name") or name)[:120],
        "name": name,
        "nickname": str(body.get("nickname") or "")[:120],
        "status": status,
        "activities": activities if status != "offline" else [],
        "client_status": client_status if status != "offline" else {},
        "updated_at": now_iso(body.get("updated_at")),
    }


def presence_list():
    items = sorted(
        PRESENCES.values(),
        key=lambda item: ({"online": 0, "idle": 1, "dnd": 2, "offline": 3}.get(item["status"], 9), item["name"]),
    )
    updated = max((item.get("updated_at") or "" for item in items), default="") or now_iso()
    return {
        "ok": True,
        "status": "ok",
        "source": "fake",
        "error": "",
        "updated_at": updated,
        "presences": [dict(item) for item in items],
    }


def state():
    return {
        "threads": [public_thread(thread) for thread in THREADS.values()],
        "messages": list(MESSAGES),
        "outbox": outbox(),
        "presence": [dict(item) for item in PRESENCES.values()],
        "head": NEXT_SEQ - 1,
        "me": ME,
    }


def poll(cursor):
    threads = []
    for thread in THREADS.values():
        rows = [item for item in MESSAGES if item["thread_id"] == thread["id"]]
        threads.append({
            "id": thread["id"],
            "name": thread["name"],
            "group": False,
            "messages": rows,
        })
    return {
        "ok": True,
        "cursor": cursor,
        "head": NEXT_SEQ - 1,
        "me": ME["id"],
        "threads": threads,
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send_json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = min(int(self.headers.get("Content-Length") or 0), 1_000_000)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            value = json.loads(raw or b"{}")
        except ValueError as exc:
            raise ValueError("bad json") from exc
        if not isinstance(value, dict):
            raise ValueError("json object required")
        return value

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        if parsed.path == "/health":
            self.send_json({"ok": True, "service": "fake-dm", "head": NEXT_SEQ - 1})
            return
        if parsed.path in ("/poll", "/api/poll"):
            try:
                cursor = int((query.get("cursor") or ["0"])[0])
            except ValueError:
                cursor = 0
            with LOCK:
                self.send_json(poll(max(0, cursor)))
            return
        if parsed.path == "/control/outbox":
            with LOCK:
                items = outbox((query.get("thread_id") or [""])[0])
                self.send_json({"ok": True, "items": items, "count": len(items)})
            return
        if parsed.path == "/control/state":
            with LOCK:
                self.send_json(state())
            return
        if parsed.path == "/control/presence":
            with LOCK:
                self.send_json(presence_list())
            return
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        try:
            body = self.read_json()
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        try:
            if parsed.path == "/control/reset":
                global NEXT_SEQ
                with LOCK:
                    THREADS.clear()
                    MESSAGES.clear()
                    PRESENCES.clear()
                    NEXT_SEQ = 1
                self.send_json({"ok": True})
                return
            if parsed.path == "/control/presence":
                with LOCK:
                    raw = body.get("presences")
                    if isinstance(raw, list):
                        PRESENCES.clear()
                        for index, entry in enumerate(raw):
                            if not isinstance(entry, dict):
                                continue
                            item = presence_item(entry)
                            PRESENCES[item["id"] or f"item:{index}"] = item
                    else:
                        item = presence_item(body)
                        PRESENCES[item["id"]] = item
                    self.send_json(presence_list())
                return
            if parsed.path == "/control/thread":
                with LOCK:
                    thread = thread_for(body.get("id") or body.get("thread_id"),
                                        body.get("name"))
                    self.send_json({"ok": True, "thread": public_thread(thread)})
                return
            if parsed.path == "/control/incoming":
                with LOCK:
                    item = append_message(
                        body.get("thread_id") or body.get("thread"),
                        body.get("text") or "",
                        body.get("author") or "",
                        body.get("author_id") or "",
                        is_me=False,
                        ai=False,
                        ts=body.get("ts"),
                        reply_to=body.get("reply_to") or "",
                    )
                    self.send_json({"ok": True, "message": item, "id": item["id"]})
                return
            if parsed.path == "/control/outgoing":
                with LOCK:
                    item = append_message(
                        body.get("thread_id") or body.get("thread"),
                        body.get("text") or "",
                        body.get("author") or "You",
                        "me",
                        is_me=True,
                        ai=bool(body.get("ai", True)),
                        ts=body.get("ts"),
                        reply_to=body.get("reply_to") or "",
                    )
                    self.send_json({"ok": True, "message": item, "id": item["id"]})
                return
            self.send_json({"error": "not found"}, 404)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)

    def log_message(self, fmt, *args):
        return None


def main():
    parser = argparse.ArgumentParser(description="Fake DM service for harness tests")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--port-file", default="")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    server.daemon_threads = True
    actual = server.server_address[1]
    if args.port_file:
        Path(args.port_file).write_text(str(actual))
    print(json.dumps({
        "service": "fake-dm",
        "host": args.host,
        "port": actual,
        "url": f"http://{args.host}:{actual}",
    }), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
