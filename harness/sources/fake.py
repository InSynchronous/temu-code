#!/usr/bin/env python3
"""Local fake DM source for process-level tests.

Talks to tests/fake_dm/dm_server.py over HTTP. Message and thread shapes match
DiscordSource so the rest of the harness does not branch on the platform. No
browser, no Discord token, no live data.
"""

import json
import logging
import os
import urllib.error
import urllib.request

from store import (
    ai_ids,
    get_state,
    save_thread_messages,
    set_hot,
    set_thread_paused,
    thread_paused,
    paused_source,
)

log = logging.getLogger("harness.fake")

DEFAULT_URL = "http://127.0.0.1:8790"


class FakeSource:
    name = "fake"

    def __init__(self, context=None, lookback_minutes=30):
        # context is accepted for signature parity with the browser sources.
        self.context = context
        self.lookback = lookback_minutes * 60
        self.base = (os.environ.get("HARNESS_FAKE_DM_URL") or DEFAULT_URL).rstrip("/")
        self._me = "me"

    def _request(self, method, path, payload=None):
        url = f"{self.base}{path}"
        data = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)

    def start(self):
        try:
            self._request("GET", "/health")
            return True
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            log.warning("fake DM unreachable: %s", str(exc)[:160])
            return False

    def logged_in(self):
        return self.start()

    def typing(self, thread_id):
        # The fake service does not model typing indicators.
        return None

    def presence(self, timeout=None):
        if not self.start():
            return {
                "ok": False,
                "status": "error",
                "source": "fake",
                "error": "fake DM unreachable",
                "presences": [],
            }
        try:
            data = self._request("GET", "/control/presence")
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            log.warning("fake presence failed: %s", str(exc)[:160])
            return {
                "ok": False,
                "status": "error",
                "source": "fake",
                "error": str(exc)[:200],
                "presences": [],
            }
        presences = data.get("presences")
        ok = bool(data.get("ok", True))
        return {
            "ok": ok,
            "status": "ok" if ok else "error",
            "source": "fake",
            "error": "" if ok else str(data.get("error") or "presence error"),
            "updated_at": data.get("updated_at"),
            "presences": presences if isinstance(presences, list) else [],
        }

    def _slug(self, thread_id):
        text = str(thread_id or "")
        return text.split(":", 1)[1] if text.startswith("fake:") else text

    def send(self, thread_id, text, reply_to=None):
        if not self.start():
            return {"ok": False, "error": "fake DM unreachable"}
        payload = {
            "thread_id": self._slug(thread_id),
            "text": text,
            "reply_to": reply_to or "",
            "ai": True,
        }
        try:
            result = self._request("POST", "/control/outgoing", payload)
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            log.warning("fake send failed: %s", str(exc)[:160])
            return {"ok": False, "error": str(exc)[:200]}
        log.info("send thread=%s ok=%s id=%s", thread_id, result.get("ok"), result.get("id"))
        return {"ok": bool(result.get("ok")), "id": result.get("id")}

    def poll(self):
        if not self.start():
            log.warning("poll skipped: fake DM unreachable")
            return {"login": False, "messages": []}
        try:
            cursor = int(get_state("fake:cursor") or 0)
        except (TypeError, ValueError):
            cursor = 0
        try:
            data = self._request("GET", f"/poll?cursor={cursor}")
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            log.warning("fake poll failed: %s", str(exc)[:160])
            return {"login": False, "messages": []}

        head = int(data.get("head") or 0)
        me = data.get("me") or self._me
        self._me = me
        messages = []
        for channel in data.get("threads") or []:
            slug = channel.get("id")
            if not slug:
                continue
            key = f"fake:{slug}"
            name = channel.get("name") or "DM"
            rows = sorted(channel.get("messages") or [], key=lambda item: int(item.get("seq") or 0))
            ai_seen = ai_ids(key)

            def media_for(item):
                attachments = item.get("attachments") or []
                embeds = item.get("embeds") or []
                media = {"attachments": attachments, "embeds": embeds}
                return media if (attachments or embeds) else {}

            save_thread_messages([{
                "id": item.get("id"),
                "thread_id": key,
                "thread_name": name,
                "author_id": item.get("author_id") or "",
                "author": item.get("author") or "",
                "text": item.get("text") or "",
                "ts": item.get("ts") or "",
                "is_me": bool(item.get("is_me")),
                "is_ai": item.get("id") in ai_seen,
                "media": media_for(item),
            } for item in rows])

            if any(item.get("is_me") for item in rows):
                # Match Discord: a human turn in a new poll stops the lane.
                human = any(
                    item.get("is_me")
                    and item.get("id") not in ai_seen
                    and int(item.get("seq") or 0) > cursor
                    for item in rows
                )
                if human and (not thread_paused(key) or paused_source(key) != "human"):
                    set_thread_paused(key, True, "human")
                    log.info("human message: paused AI in %s", key)

            recent = [{
                "who": "me" if item.get("is_me") else item.get("author") or name,
                "text": (item.get("text") or "")[:500],
                "ts": item.get("ts") or "",
                "ai": item.get("id") in ai_seen,
                "media": bool(media_for(item)),
            } for item in rows[-8:]]

            for item in rows:
                seq = int(item.get("seq") or 0)
                if seq <= cursor:
                    continue
                if item.get("is_me"):
                    continue
                text = (item.get("text") or "").strip()
                if not text:
                    continue
                set_hot(key)
                messages.append({
                    "is_group": bool(channel.get("group")),
                    "id": f"fake:{item.get('id')}",
                    "platform": "fake",
                    "thread_id": key,
                    "thread_name": name,
                    "sender": item.get("author") or name,
                    "sender_id": item.get("author_id") or "",
                    "text": text,
                    "ts": item.get("ts") or "",
                    "recent": recent,
                    "reply_to_me": 1 if item.get("reply_to_author_id") == me else 0,
                    "reply_to_ai": 1 if item.get("reply_to_id") in ai_seen else 0,
                    "reply_to_author": item.get("reply_to_author") or "",
                    "reply_to_text": item.get("reply_to_text") or "",
                    "media": media_for(item),
                    "has_media": bool(media_for(item)),
                })

        cursors = {"fake:cursor": str(head)} if head > cursor else {}
        log.debug("fake poll cursor=%s head=%s new=%s", cursor, head, len(messages))
        return {"login": True, "messages": messages, "cursors": cursors}
