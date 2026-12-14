#!/usr/bin/env python3
"""Deterministic OpenAI-compatible model for process-level harness tests.

Supports /v1/chat/completions and returns the same response shape as the real
endpoint. The harness's triage.py points at this server when HARNESS_MODEL_URL
is set.

Response markers:
  triage       -> {"priority": "important|casual|ignore", ...}
  reply        -> "lol yeah", "yeah probably", "hyper:ok", "goalctx:<goal>",
                  or "voice:<persona>"
  proactive    -> JSON with a short opener and a plan that names the goal
  persona      -> JSON voice card
  lane analyze -> JSON profile
"""

import argparse
import json
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOCK = threading.RLock()
REQUESTS = []

IMPORTANT = (
    "important", "come over", "come thru", "come through", "pick me up",
    "pick up", "call me", "deadline", "due tonight", "due tomorrow",
    "emergency", "hospital", "bring me", "waiting outside", "need help",
)


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def flatten(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text":
                    parts.append(str(item.get("text") or ""))
                elif item.get("type") == "image_url":
                    parts.append("[image]")
        return "\n".join(parts)
    return str(content or "")


def field(text, label):
    match = re.search(rf"^{re.escape(label)}:\s*(.+)$", text or "", re.M)
    return match.group(1).strip() if match else ""


def slug(text, words=2):
    parts = re.findall(r"[a-z0-9]+", (text or "").lower())
    return "_".join(parts[:words]) or "goal"


def reply_text(system, user):
    lower = (user or "").lower()
    if "they have not replied for a while" in lower:
        return "hyper:followup"
    if "fast back-and-forth" in lower or "one short message that answers" in lower:
        return "hyper:ok"
    voice = re.search(r"You are writing as\s+(.+?), not as Ahsan", user or "")
    if voice:
        return f"voice:{slug(voice.group(1), 2)}"
    goal = re.search(r"^Conversation goal:\s*(.+)$", user or "", re.M)
    if goal:
        return f"goalctx:{slug(goal.group(1), 2)}"
    conversation = (user or "").split("Conversation:", 1)[-1]
    lines = [line for line in conversation.splitlines() if line.startswith("them:")]
    if lines and "?" in lines[-1]:
        return "yeah probably"
    return "lol yeah"


def triage_response(user):
    message = field(user, "Message")
    lower = message.lower()
    if "[ignore]" in lower or lower.strip() in ("spam", "bot"):
        priority = "ignore"
        reason = "explicit ignore marker"
    elif "[important]" in lower or any(word in lower for word in IMPORTANT):
        priority = "important"
        reason = "request or time-sensitive detail"
    else:
        priority = "casual"
        reason = "no request or time signal"
    return {
        "priority": priority,
        "notify": priority == "important",
        "leave_unread": priority == "important",
        "reason": reason,
        "confidence": 0.9,
    }


def proactive_response(user):
    goal = re.search(r"The goal for the whole conversation is:\s*(.+)$", user or "", re.M)
    goal = goal.group(1).strip() if goal else "talk"
    return {
        "plan": f"Ping them, then steer toward: {goal}",
        "steps": [
            "Send a short ping.",
            f"Steer the conversation toward: {goal}",
            "Stop once they answer.",
        ],
        "message": "u around",
    }


def persona_response(user):
    name = "this person"
    match = re.search(r"voice card for a text-message clone of ([^,\n]+)", user or "")
    if match:
        name = match.group(1).strip()
    return {
        "card": (
            f"You are {name}. Keep messages short, lowercase, and dry. "
            "One thought per message, no explanations, no assistant tone."
        ),
        "traits": ["dry", "terse", "lowercase"],
        "interests": ["school", "games"],
        "keywords": ["yo", "tuff", "fr"],
        "tone": "short and flat",
        "avoid": "essays, exclamation marks, invented facts",
        "questions": [
            f"When would {name} text first?",
            f"What should the clone never bring up with {name}?",
        ],
    }


def lane_response(user):
    name = field(user, "Person")
    if not name:
        match = re.search(r"^Person:\s*(.+)$", user or "", re.M)
        name = match.group(1).strip() if match else "this person"
    return {
        "traits": ["casual", "direct"],
        "interests": ["school", "projects"],
        "keywords": ["yo", "tuff"],
        "tone": "short, dry",
        "avoid": "formal explanations",
        "questions": [
            f"What do you usually talk about with {name}?",
            f"What should the clone avoid with {name}?",
        ],
    }


def answer(system, user):
    if "You triage direct messages" in (system or "") or "Return the JSON object." in (user or ""):
        kind = "triage"
        value = triage_response(user)
        content = json.dumps(value)
    elif "opening ping" in (user or "").lower() or "FAIL CONDITIONS for message" in (user or ""):
        kind = "proactive"
        content = json.dumps(proactive_response(user))
    elif "Build a voice card" in (user or ""):
        kind = "persona"
        content = json.dumps(persona_response(user))
    elif "Build a profile for Ahsan's text clone" in (user or ""):
        kind = "lane"
        content = json.dumps(lane_response(user))
    else:
        kind = "reply"
        content = reply_text(system, user)
    return kind, content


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
        length = min(int(self.headers.get("Content-Length") or 0), 2_000_000)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            value = json.loads(raw or b"{}")
        except ValueError as exc:
            raise ValueError("bad json") from exc
        if not isinstance(value, dict):
            raise ValueError("json object required")
        return value

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self.send_json({"ok": True, "service": "fake-model"})
            return
        if path == "/control/requests":
            with LOCK:
                self.send_json({"ok": True, "items": list(REQUESTS)})
            return
        if path == "/control/state":
            with LOCK:
                self.send_json({
                    "ok": True,
                    "requests": len(REQUESTS),
                    "items": list(REQUESTS),
                })
            return
        self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path in ("/control/reset",):
            with LOCK:
                REQUESTS.clear()
            self.send_json({"ok": True})
            return
        if path not in ("/v1/chat/completions", "/chat/completions"):
            self.send_json({"error": "not found"}, 404)
            return
        try:
            body = self.read_json()
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
            return
        messages = body.get("messages") or []
        system = ""
        user = ""
        for message in messages:
            role = message.get("role")
            content = flatten(message.get("content"))
            if role == "system" and not system:
                system = content
            elif role == "user":
                user = content
        kind, content = answer(system, user)
        with LOCK:
            REQUESTS.append({
                "time": now_iso(),
                "kind": kind,
                "system": system[:500],
                "prompt": user[:4000],
                "response": content[:1000],
            })
        payload = {
            "id": f"chatcmpl-fake-{len(REQUESTS)}",
            "object": "chat.completion",
            "created": int(datetime.now(timezone.utc).timestamp()),
            "model": body.get("model") or "fake-model",
            "choices": [{
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }],
            "usage": {
                "prompt_tokens": len((system + user).split()),
                "completion_tokens": len(content.split()),
                "total_tokens": len((system + user).split()) + len(content.split()),
            },
        }
        self.send_json(payload)

    def log_message(self, fmt, *args):
        return None


def main():
    parser = argparse.ArgumentParser(description="Deterministic fake model for harness tests")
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
        "service": "fake-model",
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
