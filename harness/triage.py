#!/usr/bin/env python3
"""Message triage: important, casual, or ignore.

Calls the OpenCode Go model API directly. No OpenCode agent, no tools, no
browser. The API key comes from OPENCODE_API_KEY, with a local credential-store
fallback for this machine.
"""

import contextlib
import json
import logging
import os
import re
import sqlite3
import uuid
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://opencode.ai/inference/go/openai/v1/chat/completions"
MODEL = "deepseek-v4.1-flash"
UA = "ahsan-harness/1.0"
log = logging.getLogger("harness.triage")


def model_name():
    return (os.environ.get("HARNESS_MODEL") or MODEL).strip() or MODEL


def api_url():
    """HARNESS_MODEL_URL may be a full endpoint or a base URL for tests."""
    raw = (os.environ.get("HARNESS_MODEL_URL") or API).strip()
    trimmed = raw.rstrip("/")
    if trimmed.endswith("/chat/completions"):
        return trimmed
    if trimmed.endswith("/v1"):
        return trimmed + "/chat/completions"
    return trimmed + "/v1/chat/completions"


def uses_local_model():
    return bool(os.environ.get("HARNESS_MODEL_URL"))

SYSTEM = """You triage direct messages for Ahsan. Decide whether a new message
needs him now or is just mid-conversation. Output one JSON object and nothing
else.

Important: someone asks him to do something, come over, meet, pick up, bring,
pay, decide, or answer a time-sensitive question. Plans within 48 hours. Direct
requests. Money, work, school deadlines, family, safety, or someone waiting.

Casual: reactions, memes, links, reels, banter, "lol", "yea", "cool", no ask,
no plan, group chatter not addressed to him, or a thread that is already
closed.

Ignore: bots, spam, system messages, duplicates.

Context rules:
- If Ahsan already replied after the message, it is not pending.
- If the last message is a closer (ok, cool, night, bye), it is not important.
- If the message is a direct question to Ahsan, it is important.
- Sharing a link or reel with no ask is casual.
- Short can still be important: "come over", "you free", "call me".
- Be conservative. Only notify when missing it would cost him something.

JSON shape:
{"priority":"important|casual|ignore","notify":true|false,
 "leave_unread":true|false,"reason":"one short sentence",
 "confidence":0.0}"""

REQUEST = {
    "come", "coming", "over", "thru", "through", "free", "around", "meet",
    "pick", "bring", "call", "callme", "when", "what", "time", "today",
    "tonight", "tomorrow", "now", "soon", "waiting", "address", "pay", "owe",
    "money", "deadline", "due", "submit", "help", "emergency", "hospital",
    "home", "here", "leaving", "outside", "downstairs", "upstairs",
}
CASUAL = {
    "lol", "lmao", "yea", "yeah", "yep", "ok", "okay", "cool", "nice", "fr",
    "dang", "😂", "💀", "😭", "fire", "tuff", "valid", "same",
}


def api_key():
    if uses_local_model():
        return os.environ.get("HARNESS_MODEL_KEY") or "local"
    key = os.environ.get("OPENCODE_API_KEY")
    if key:
        return key
    db = Path.home() / ".local/share/opencode/opencode.db"
    if not db.exists():
        raise RuntimeError("Set OPENCODE_API_KEY in .env")
    with contextlib.closing(sqlite3.connect(db)) as conn:
        row = conn.execute(
            "select value from credential where integration_id='opencode-go' and active=1 limit 1"
        ).fetchone()
    if not row:
        raise RuntimeError("Set OPENCODE_API_KEY in .env")
    return json.loads(row[0])["key"]


def post(body):
    req = urllib.request.Request(
        api_url(),
        data=json.dumps(body).encode(),
        headers={
            "Authorization": "Bearer " + api_key(),
            "Content-Type": "application/json",
            "x-opencode-session": str(uuid.uuid4()),
            "User-Agent": UA,
        },
    )
    with urllib.request.urlopen(req, timeout=90) as response:
        return json.load(response)


def prompt(message):
    recent = message.get("recent") or "[]"
    try:
        recent = json.loads(recent) if isinstance(recent, str) else recent
    except ValueError:
        recent = []
    lines = []
    for item in recent[-8:]:
        if not isinstance(item, dict):
            continue
        who = item.get("who") or item.get("sender") or "?"
        text = (item.get("text") or "")[:500]
        lines.append(f"{who}: {text}")
    context = "\n".join(lines) or "(no earlier context)"
    return (
        f"Platform: {message.get('platform')}\n"
        f"Thread: {message.get('thread_name') or message.get('thread_id')}\n"
        f"Sender: {message.get('sender')}\n"
        f"Message: {(message.get('text') or '')[:1500]}\n"
        f"Time: {message.get('ts')}\n\n"
        f"Recent context, oldest first:\n{context}\n\n"
        "Return the JSON object."
    )


def parse(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except ValueError:
        return None
    if data.get("priority") not in ("important", "casual", "ignore"):
        return None
    return data


def fallback(message):
    text = (message.get("text") or "").strip()
    lowered = text.lower()
    words = set(re.findall(r"[a-z']+", lowered))
    if not text:
        return {"priority": "ignore", "notify": False, "leave_unread": False,
                "reason": "empty message", "confidence": 0.9}
    if any(word in REQUEST for word in words) or "?" in text:
        return {"priority": "important", "notify": True, "leave_unread": True,
                "reason": "request or question detected by fallback", "confidence": 0.4}
    if len(words) <= 3 and (words & CASUAL):
        return {"priority": "casual", "notify": False, "leave_unread": False,
                "reason": "short acknowledgment", "confidence": 0.5}
    return {"priority": "casual", "notify": False, "leave_unread": False,
            "reason": "no request or time signal", "confidence": 0.4}


def normalize(data, message):
    if not data:
        return fallback(message)
    priority = data["priority"]
    notify = bool(data.get("notify", priority == "important"))
    leave = bool(data.get("leave_unread", priority == "important"))
    if priority != "important":
        notify, leave = False, False
    return {
        "priority": priority,
        "notify": notify,
        "leave_unread": leave,
        "reason": str(data.get("reason") or "")[:200],
        "confidence": max(0.0, min(1.0, float(data.get("confidence") or 0))),
    }


def classify(message):
    body = {
        "model": model_name(),
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": prompt(message)},
        ],
        "temperature": 0.2,
        "max_tokens": 500,
    }
    try:
        data = post(body)
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
        return normalize(parse(content), message)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, KeyError, TypeError, RuntimeError, AttributeError) as exc:
        log.warning("model triage failed: %s", str(exc)[:160])
        result = fallback(message)
        result["reason"] = (result["reason"] + f" (model: {str(exc)[:80]})")[:200]
        return result


if __name__ == "__main__":
    import sys
    sample = {
        "platform": "discord",
        "thread_name": "Roger",
        "sender": "Roger",
        "text": sys.argv[1] if len(sys.argv) > 1 else "yo are you free at 3? can you come over",
        "ts": "2026-12-11T18:00:00",
        "recent": json.dumps([{"who": "Roger", "text": "yo"}]),
    }
    print(json.dumps(classify(sample), indent=2))
