#!/usr/bin/env python3
"""Local practice chat for the per-friend voice clone.

You type as the friend. The clone replies as Ahsan using the same lane card,
style card, and six per-friend examples as the baseline. The grading site is
separate and still runs on 8787.
"""

import argparse
import json
import os
import random
import re
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from generate import clean_chat_messages
from link_reader import extract_urls, format_links, read_many
from reel_reader import watch as watch_reel
from opencode_client import OpenCode, load_env
from prompts import chat_prompt, load_card

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
PRACTICE = EVAL / "practice"
DATA = EVAL / "data"

NAMES = {
    "tomatofu": "Tomatofu",
    "roger": "Roger",
    "pivonka": "pivonka",
    "mynameisegg": "MyNameIsEgg",
    "imnotthatsmart": "imnotthatsmart",
}
CLOSERS = {
    "ok", "okay", "kk", "k", "yea", "yeah", "yep", "yup", "sure", "cool",
    "nice", "bet", "alr", "alright", "fr", "lol", "lmao", "dang", "ic",
    "good", "great", "night", "gn", "bye", "cya", "ttyl", "later", "brb",
    "sleep", "gtg", "peace", "done", "word", "true",
}
PHRASES = {
    "i gotta go", "im gonna go", "i'm gonna go", "im going to sleep",
    "i'm going to sleep", "going to sleep", "talk later", "see ya",
    "see you", "that's it", "thats it", "im out", "i'm out", "good night",
}
REQUEST = {
    "can", "could", "would", "will", "when", "where", "what", "why", "how",
    "who", "come", "coming", "pick", "help", "need", "wanna", "want", "free",
    "time", "tomorrow", "today", "tonight", "bring", "send", "call", "meet",
    "pay", "money", "address", "plan", "later?", "u", "you",
}


def is_closer(text):
    raw = (text or "").strip()
    if not raw or "?" in raw:
        return False
    if not re.search(r"[A-Za-z]", raw):
        return True
    clean = re.sub(r"[^a-z0-9' ]+", " ", raw.lower())
    clean = re.sub(r"\s+", " ", clean).strip()
    if clean in CLOSERS or clean in PHRASES:
        return True
    words = clean.split()
    if len(words) <= 2 and all(w in CLOSERS for w in words):
        return True
    if any(w in REQUEST for w in words):
        return False
    return False


TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


def load_friends():
    starters = json.loads((PRACTICE / "starters.json").read_text())
    friends = {}
    for path in sorted(DATA.glob("chat_fewshot_*.json")):
        friend = path.stem.removeprefix("chat_fewshot_")
        profile_path = EVAL / "style/people" / f"{friend}.md"
        burst_path = DATA / f"chat_bursts_{friend}.json"
        friends[friend] = {
            "id": friend,
            "mode": "chat",
            "name": NAMES.get(friend, friend),
            "profile": profile_path.read_text().strip() if profile_path.exists() else "",
            "starters": starters.get(friend, []),
            "examples": json.loads(path.read_text()),
            "bursts": json.loads(burst_path.read_text()) if burst_path.exists() else [],
        }
    if "tamim" not in friends:
        profile_path = EVAL / "style/people/tamim.md"
        friends["tamim"] = {
            "id": "tamim",
            "mode": "reel",
            "name": "Tamim (reels)",
            "profile": profile_path.read_text().strip() if profile_path.exists() else "",
            "starters": starters.get("tamim", []),
            "examples": [],
            "bursts": [],
        }
    return friends


class Handler(BaseHTTPRequestHandler):
    friends = None
    chat_card = None
    client = None
    session = None
    lock = threading.Lock()

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}")

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_static(self, path):
        file = (PRACTICE / path).resolve()
        if not str(file).startswith(str(PRACTICE.resolve())) or not file.is_file():
            self.send_json({"error": "not found"}, 404)
            return
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(file.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self.send_static("index.html")
            return
        if path == "/api/friends":
            self.send_json({
                "friends": [{
                    "id": f["id"],
                    "mode": f.get("mode", "chat"),
                    "name": f["name"],
                    "profile": f["profile"],
                    "starters": f["starters"],
                } for f in self.friends.values()]
            })
            return
        if path == "/api/health":
            self.send_json({
                "ok": True,
                "model": self.client.model,
                "friends": len(self.friends),
            })
            return
        if path == "/api/seed":
            query = urlparse(self.path).query
            friend = ""
            for part in query.split("&"):
                if part.startswith("friend="):
                    friend = part.split("=", 1)[1]
            if friend not in self.friends:
                self.send_json({"error": "unknown friend"}, 400)
                return
            rows = []
            for line in (DATA / "chat_test.jsonl").open():
                row = json.loads(line)
                if row["conversation"] == friend:
                    rows.append(row)
            if not rows:
                self.send_json({"error": "no seed rows"}, 404)
                return
            row = random.choice(rows)
            self.send_json({
                "id": row["id"],
                "context": row["context"],
                "real": row["reply"],
            })
            return
        self.send_static(path.lstrip("/"))

    def handle_reel(self, friend, messages):
        profile = self.friends[friend]
        reel_text = messages[-1]["text"] if messages else ""
        recent = "\n".join(f"{m['role']}: {m['text']}" for m in messages[-6:])
        urls = extract_urls([reel_text], limit=1)
        links = read_many(urls, limit=1)
        link_block = format_links(links)
        reel_summary = ""
        if urls:
            watched = watch_reel(urls[0])
            if watched.get("ok"):
                reel_summary = watched["summary"]
        public_links = [
            {key: link.get(key, "") for key in ("url", "ok", "title", "site", "error")}
            for link in links
        ]
        prompt = (
            "You are texting Tamim. He shared this reel:\n"
            f"{reel_text}\n\n"
            f"{profile['profile']}\n\n"
            f"Recent conversation:\n{recent}\n"
            f"{link_block}\n\n"
            f"What happens in the reel: {reel_summary}\n\n"
            "Write only Ahsan's reply. One short message, 1-4 words, dry, no emoji, no explanation. "
            "If you send more than one, put each on its own line, up to 3. Do not summarize the reel."
        )
        started = time.time()
        with self.lock:
            try:
                result = self.client.generate(self.session, prompt)
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": str(exc)}, 502)
                return
        replies = clean_chat_messages(result["text"], 3)
        if not replies or replies[0].strip().lower() in ("[no reply]", "no reply"):
            self.send_json({
                "no_reply": True, "replies": [], "reply": "", "links": [],
                "tokens": result["tokens"], "elapsed_ms": round((time.time() - started) * 1000),
            })
            return
        self.send_json({
            "no_reply": False,
            "replies": replies,
            "reply": replies[0],
            "links": public_links,
            "reel_summary": reel_summary,
            "tokens": result["tokens"],
            "elapsed_ms": round((time.time() - started) * 1000),
        })

    def do_POST(self):
        path = urlparse(self.path).path
        if path != "/api/chat":
            self.send_json({"error": "not found"}, 404)
            return
        try:
            body = self.read_body()
        except ValueError:
            self.send_json({"error": "invalid json"}, 400)
            return

        friend = body.get("friend")
        if friend not in self.friends:
            self.send_json({"error": "unknown friend"}, 400)
            return
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            self.send_json({"error": "messages must be a non-empty list"}, 400)
            return
        clean = []
        for message in messages[-12:]:
            if not isinstance(message, dict):
                continue
            role = message.get("role")
            text = str(message.get("text") or "").strip()
            if role not in ("them", "me") or not text:
                continue
            clean.append({"role": role, "text": text[:2000]})
        if not clean:
            self.send_json({"error": "no valid messages"}, 400)
            return

        if clean[-1]["role"] == "them" and is_closer(clean[-1]["text"]):
            self.send_json({
                "no_reply": True, "reason": "they closed it", "replies": [],
                "reply": "", "links": [], "tokens": {}, "elapsed_ms": 0,
            })
            return

        profile = self.friends[friend]
        if profile.get("mode") == "reel":
            self.handle_reel(friend, clean)
            return
        row = {"conversation": friend, "context": clean}
        urls = extract_urls([message["text"] for message in clean], limit=3)
        links = read_many(urls, limit=3)
        prompt, _ = chat_prompt(
            row, "fewshot", self.chat_card, profile["examples"], profile["profile"],
            link_block=format_links(links), burst_examples=profile.get("bursts", []),
            can_end=True,
        )
        started = time.time()
        with self.lock:
            try:
                result = self.client.generate(self.session, prompt)
            except Exception as exc:  # noqa: BLE001
                self.send_json({"error": str(exc)}, 502)
                return
        replies = clean_chat_messages(result["text"], 3)
        if replies and replies[0].strip().lower() in ("[end]", "end", "[no reply]", "no reply"):
            self.send_json({
                "no_reply": True, "reason": "ended", "replies": [], "reply": "",
                "links": [
                    {key: link.get(key, "") for key in ("url", "ok", "title", "site", "error")}
                    for link in links
                ],
                "tokens": result["tokens"],
                "elapsed_ms": round((time.time() - started) * 1000),
            })
            return
        response = {
            "reply": replies[0] if replies else "",
            "replies": replies,
            "links": [
                {key: link.get(key, "") for key in ("url", "ok", "title", "site", "error")}
                for link in links
            ],
            "tokens": result["tokens"],
            "elapsed_ms": round((time.time() - started) * 1000),
        }
        if body.get("debug"):
            response["prompt"] = prompt
        self.send_json(response)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8788)
    args = ap.parse_args()

    load_env()
    Handler.friends = load_friends()
    Handler.chat_card = load_card("chat")
    Handler.client = OpenCode()
    warmup = Handler.client.warmup()
    Handler.session = Handler.client.create_session("practice")

    print(f"model   {Handler.client.model}")
    print(f"friends {', '.join(Handler.friends)}")
    print(f"warmup  {warmup.get('text')!r}")
    print(f"open    http://127.0.0.1:{args.port}")

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        if Handler.session:
            Handler.client.archive(Handler.session)


if __name__ == "__main__":
    main()
