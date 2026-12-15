"""Owner channels, reply splitting, Telegram polling, and the agent outbox."""

from __future__ import annotations

import hashlib
import json
import logging
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config, db

log = logging.getLogger("agent.channels")


def split_text(text, limit=1200, max_parts=None):
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    parts = []
    remaining = text
    while remaining and (max_parts is None or len(parts) < max_parts):
        if len(remaining) <= limit:
            parts.append(remaining.strip())
            break
        cut = remaining.rfind("\n\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    if remaining and parts and max_parts is not None:
        tail = parts[-1]
        room = max(0, limit - 2)
        parts[-1] = (tail[: room - len(remaining)] + "…") if len(tail) + 1 < limit else tail
    return [part for part in parts if part]


def owner_target(channel=None, conversation_id=None):
    if channel and conversation_id:
        return channel, conversation_id
    return (
        db.get_state("owner:channel") or "webchat",
        db.get_state("owner:conversation") or "webchat:main",
    )


def send_agent_message(conversation_id, channel, text, run_id=None, meta=None, idempotency_key=None):
    """Persist an agent message and queue delivery for non-WebChat channels."""
    text = (text or "").strip()
    if not text:
        return []
    if idempotency_key:
        stamp = db.get_state("msg:" + idempotency_key)
        if stamp:
            return []
    parts = split_text(text) if channel != "webchat" else [text]
    sent = []
    for index, part in enumerate(parts):
        key = f"{idempotency_key}:{index}" if idempotency_key else f"msg:{run_id or 0}:{time.time_ns()}:{index}"
        try:
            message_id = db.add_message(
                conversation_id, "agent", part, channel=channel, run_id=run_id,
                meta={**(meta or {}), "delivery": "sent" if channel == "webchat" else "queued"},
            )
        except Exception:  # noqa: BLE001
            continue
        if channel == "telegram":
            db.enqueue_outbox(channel, conversation_id, part, key)
        sent.append(message_id)
    if idempotency_key:
        db.set_state("msg:" + idempotency_key, "1")
    return sent


def send_to_owner(text, run_id=None, channel=None, conversation_id=None, idempotency_key=None, meta=None):
    resolved_channel, resolved_conv = owner_target(channel, conversation_id)
    return send_agent_message(
        resolved_conv, resolved_channel, text, run_id=run_id,
        meta=meta, idempotency_key=idempotency_key,
    )


# ---- Telegram --------------------------------------------------------------

class DeliveryUncertain(RuntimeError):
    pass


class TelegramChannel:
    name = "telegram"

    def __init__(self):
        self.token = config.telegram_token()
        self.allowed = config.telegram_allowed_users()
        self.allowed_usernames = config.telegram_allowed_usernames()
        self.base = config.telegram_api_base()

    @property
    def enabled(self):
        return bool(self.token and (self.allowed or self.allowed_usernames))

    def _call(self, method, payload=None, query=None, timeout=20):
        url = f"{self.base}/bot{self.token}/{method}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        data = None if payload is None else json.dumps(payload).encode()
        headers = {"Content-Type": "application/json"} if data is not None else {}
        request = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload is not None else "GET")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"{}")

    def send(self, conversation_id, text):
        chat_id = str(conversation_id).split(":", 1)[-1]
        try:
            result = self._call("sendMessage", {
                "chat_id": chat_id,
                "text": text[:4000],
                "disable_web_page_preview": True,
            })
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 401, 403, 404, 429):
                raise RuntimeError(f"telegram rejected message: http {exc.code}") from exc
            raise DeliveryUncertain(f"telegram http {exc.code}") from exc
        except urllib.error.URLError as exc:
            reason = getattr(exc, "reason", None)
            if isinstance(reason, (ConnectionRefusedError, socket.gaierror)):
                raise RuntimeError(f"telegram unreachable: {reason}") from exc
            raise DeliveryUncertain(f"telegram delivery uncertain: {reason or exc}") from exc
        except (TimeoutError, OSError, ValueError) as exc:
            raise DeliveryUncertain(f"telegram delivery uncertain: {exc}") from exc
        if not result.get("ok"):
            raise RuntimeError(str(result.get("description") or "telegram send failed"))
        return str((result.get("result") or {}).get("message_id") or "")

    def poll_once(self, ingest, stop_event):
        offset = db.get_state("telegram:offset") or ""
        query = {"timeout": 1}
        if offset:
            query["offset"] = offset
        data = self._call("getUpdates", query=query, timeout=12)
        if not data.get("ok"):
            return
        for update in data.get("result") or []:
            update_id = update.get("update_id")
            message = update.get("message") or update.get("edited_message") or {}
            text = (message.get("text") or "").strip()
            if not text:
                if update_id is not None:
                    db.set_state("telegram:offset", str(int(update_id) + 1))
                continue
            chat_id = str((message.get("chat") or {}).get("id") or "")
            user_id = str((message.get("from") or {}).get("id") or "")
            username = str((message.get("from") or {}).get("username") or "").strip().lower().lstrip("@")
            allowed = user_id in self.allowed or (username and username in self.allowed_usernames)
            if not chat_id or not user_id or not allowed:
                db.add_event(kind="channel_blocked", text="ignored telegram message from unknown sender",
                             data={"chat_id": chat_id, "user_id": user_id, "username": username})
                if update_id is not None:
                    db.set_state("telegram:offset", str(int(update_id) + 1))
                continue
            # Advance only after the update is durably ingested. A crash before
            # this line replays the update; inbound dedup drops the duplicate.
            ingest(
                channel="telegram",
                conversation_id=f"telegram:{chat_id}",
                sender=user_id,
                text=text,
                external_id=f"telegram:{update_id}",
            )
            if update_id is not None:
                db.set_state("telegram:offset", str(int(update_id) + 1))

    def run_poll(self, ingest, stop_event):
        if not self.enabled:
            return
        while not stop_event.is_set():
            try:
                self.poll_once(ingest, stop_event)
            except Exception as exc:  # noqa: BLE001
                log.warning("telegram poll failed: %s", str(exc)[:200])
                stop_event.wait(2)
                continue
            stop_event.wait(0.5)


def start_telegram_thread(ingest, stop_event):
    channel = TelegramChannel()
    if not channel.enabled:
        return None

    def loop():
        channel.run_poll(ingest, stop_event)

    thread = threading.Thread(target=loop, name="telegram", daemon=True)
    thread.start()
    return thread


def outbox_worker_loop(stop_event):
    channel = TelegramChannel()
    while not stop_event.is_set():
        try:
            if db.get_state("paused") == "1":
                stop_event.wait(1)
                continue
            rows = db.pending_outbox(5)
            if not rows:
                stop_event.wait(0.5)
                continue
            for row in rows:
                if db.get_state("paused") == "1":
                    break
                if row["channel"] != "telegram":
                    db.update_outbox(row["id"], status="error", error=f"unsupported channel: {row['channel']}")
                    continue
                db.update_outbox(row["id"], status="sending")
                try:
                    if not channel.token:
                        raise RuntimeError("telegram is not configured")
                    ext = channel.send(row["conversation_id"], row["text"])
                    db.update_outbox(row["id"], status="sent", external_id=ext, error="")
                    db.add_event(kind="outbox_sent", text=f"telegram message sent to {row['conversation_id']}",
                                 data={"id": row["id"], "external_id": ext})
                except DeliveryUncertain as exc:
                    attempts = int(row.get("attempts") or 0) + 1
                    message = f"uncertain: {str(exc)[:280]}"
                    db.update_outbox(row["id"], status="error", error=message, attempts=attempts)
                    db.add_event(kind="outbox_failed", text=f"telegram delivery uncertain: {str(exc)[:150]}",
                                 data={"id": row["id"], "uncertain": True})
                    stop_event.wait(2)
                except Exception as exc:  # noqa: BLE001
                    attempts = int(row.get("attempts") or 0) + 1
                    if attempts < 3:
                        db.update_outbox(row["id"], status="queued", error=str(exc)[:300], attempts=attempts)
                    else:
                        db.update_outbox(row["id"], status="error", error=str(exc)[:300], attempts=attempts)
                        db.add_event(kind="outbox_failed", text=f"telegram send failed: {str(exc)[:150]}",
                                     data={"id": row["id"]})
                    stop_event.wait(min(5 * attempts, 15))
        except Exception as exc:  # noqa: BLE001
            log.exception("outbox worker: %s", exc)
            stop_event.wait(1)
