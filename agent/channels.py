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

from . import config, db, media
from .util import iso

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


def owner_telegram_target():
    channel, conversation = owner_target()
    if channel == "telegram" and str(conversation).startswith("telegram:"):
        return str(conversation)
    saved = db.get_state("owner:telegram")
    if saved and str(saved).startswith("telegram:"):
        return str(saved)
    ids = sorted(config.telegram_allowed_users())
    if ids:
        return f"telegram:{ids[0]}"
    if str(conversation).startswith("telegram:"):
        return str(conversation)
    return ""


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


# ---- approvals -------------------------------------------------------------

def approval_batch_text(approvals, telegram=False):
    items = list(approvals or [])
    if not items:
        return "No approvals waiting."
    lines = []
    if len(items) == 1:
        item = items[0]
        lines.append(f"approval needed [{item.get('code') or item.get('id')}]: {item.get('summary') or item.get('tool') or 'approval'}")
    else:
        lines.append(f"{len(items)} approvals waiting")
        lines.append("")
        for item in items:
            lines.append(f"{item.get('code') or item.get('id')} · {item.get('summary') or item.get('tool') or 'approval'}")
    if not telegram:
        lines.append("")
        if len(items) == 1:
            lines.append(f"reply yes {items[0].get('code') or items[0].get('id')} to approve or no {items[0].get('code') or items[0].get('id')} to deny.")
        else:
            lines.append("reply yes CODE or no CODE.")
    return "\n".join(lines)


def approval_batch_keyboard(approvals):
    rows = []
    for item in approvals or []:
        code = str(item.get("code") or item.get("id") or "")
        ident = str(item.get("id") or "")
        if not ident:
            continue
        rows.append([
            {"text": f"Approve {code}", "callback_data": f"a:{ident}:1"},
            {"text": f"Deny {code}", "callback_data": f"a:{ident}:0"},
        ])
    return {"inline_keyboard": rows}


def _approval_signature(approvals):
    payload = [
        (
            str(item.get("id") or ""),
            str(item.get("status") or ""),
            str(item.get("code") or ""),
            str(item.get("summary") or ""),
        )
        for item in approvals or []
    ]
    return hashlib.sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def _batch_prefix(channel, conversation_id):
    return f"approval_batch:{channel}:{conversation_id}"


def _approval_targets():
    raw = db.get_state("approval_batch:targets")
    targets = []
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                for item in parsed:
                    if not isinstance(item, dict):
                        continue
                    channel = str(item.get("channel") or "").strip()
                    conversation = str(item.get("conversation") or "").strip()
                    if channel and conversation:
                        targets.append({"channel": channel, "conversation": conversation})
        except (TypeError, ValueError):
            targets = []
    if targets:
        return targets
    # Migrate the single-surface state used by earlier builds.
    channel = db.get_state("approval_batch:channel")
    conversation = db.get_state("approval_batch:conversation")
    if channel and conversation:
        targets = [{"channel": channel, "conversation": conversation}]
        prefix = _batch_prefix(channel, conversation)
        old_message = db.get_state("approval_batch:message_id")
        old_signature = db.get_state("approval_batch:signature")
        if old_message:
            db.set_state(f"{prefix}:message_id", old_message)
        if old_signature:
            db.set_state(f"{prefix}:signature", old_signature)
        _save_approval_targets(targets)
    return targets


def _save_approval_targets(targets):
    deduped = []
    seen = set()
    for item in targets:
        key = (item["channel"], item["conversation"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    db.set_state("approval_batch:targets", json.dumps(deduped, separators=(",", ":")))


def _register_approval_target(channel, conversation_id):
    targets = _approval_targets()
    key = (channel, conversation_id)
    if not any((item["channel"], item["conversation"]) == key for item in targets):
        targets.append({"channel": channel, "conversation": conversation_id})
        _save_approval_targets(targets)


def send_approval_batch(approvals=None, run_id=None, channel=None, conversation_id=None):
    """Send one approval prompt per target surface, editing Telegram in place."""
    items = sorted(
        list(approvals if approvals is not None else db.pending_approvals()),
        key=lambda item: str(item.get("created_at") or ""),
    )
    target_channel, target_conv = owner_target(channel, conversation_id)
    prefix = _batch_prefix(target_channel, target_conv)
    signature = _approval_signature(items)
    last_signature = db.get_state(f"{prefix}:signature")
    if signature == last_signature:
        if target_channel != "telegram":
            return
        legacy_message = db.get_state(f"{prefix}:message_id")
        legacy_at = db.get_state(f"{prefix}:message_at")
        if not legacy_message or legacy_at:
            return
    _register_approval_target(target_channel, target_conv)

    telegram = TelegramChannel()
    if target_channel == "telegram" and telegram.enabled:
        text = approval_batch_text(items, telegram=True)
        markup = approval_batch_keyboard(items)
        message_id = db.get_state(f"{prefix}:message_id")
        message_at = db.get_state(f"{prefix}:message_at")
        if items and message_id and not message_at:
            # Legacy batch binding from before freshness tracking: the stored
            # message may be old and invisible after an edit, so send fresh.
            message_id = ""
        if not items:
            # Close the current batch message, then drop the binding. Editing
            # an old Telegram message does not move it or notify the owner, so
            # the next approval has to start with a fresh message.
            if message_id:
                try:
                    telegram.edit_message(target_conv, message_id, text, markup)
                except Exception as exc:  # noqa: BLE001
                    if "not modified" not in str(exc).lower():
                        log.warning("approval batch clear failed: %s", str(exc)[:200])
                db.set_state(f"{prefix}:message_id", "")
            db.set_state(f"{prefix}:message_at", "")
            db.set_state(f"{prefix}:signature", signature)
            return
        if message_id:
            try:
                telegram.edit_message(target_conv, message_id, text, markup)
                db.set_state(f"{prefix}:message_at", iso())
                db.set_state(f"{prefix}:signature", signature)
                return
            except Exception as exc:  # noqa: BLE001
                if "not modified" in str(exc).lower():
                    db.set_state(f"{prefix}:message_at", iso())
                    db.set_state(f"{prefix}:signature", signature)
                    return
                log.warning("approval batch edit failed: %s", str(exc)[:200])
        try:
            sent_id = telegram.send(target_conv, text, reply_markup=markup)
            db.set_state(f"{prefix}:message_id", sent_id)
            db.set_state(f"{prefix}:message_at", iso())
            db.set_state(f"{prefix}:signature", signature)
            db.add_message(
                target_conv, "agent", text, channel="telegram", run_id=run_id,
                meta={"kind": "approval_batch", "delivery": "sent"},
            )
        except Exception as exc:  # noqa: BLE001
            db.add_event(
                kind="approval_batch_failed",
                text=f"approval batch failed: {str(exc)[:150]}",
                data={"channel": target_channel, "conversation": target_conv},
            )
        return

    if items:
        send_agent_message(
            target_conv, target_channel, approval_batch_text(items, telegram=False),
            run_id=run_id, meta={"kind": "approval_batch"},
        )
    db.set_state(f"{prefix}:signature", signature)


def refresh_approval_batch():
    """Update every known approval surface, not just the last one used."""
    targets = _approval_targets()
    if not targets and db.pending_approvals():
        channel, conversation = owner_target()
        targets = [{"channel": channel, "conversation": conversation}]
    for target in targets:
        send_approval_batch(
            db.pending_approvals(),
            channel=target["channel"],
            conversation_id=target["conversation"],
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

    def send(self, conversation_id, text, reply_markup=None):
        chat_id = str(conversation_id).split(":", 1)[-1]
        payload = {
            "chat_id": chat_id,
            "text": text[:4000],
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            result = self._call("sendMessage", payload)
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

    def edit_message(self, conversation_id, message_id, text, reply_markup=None):
        chat_id = str(conversation_id).split(":", 1)[-1]
        payload = {
            "chat_id": chat_id,
            "message_id": int(message_id),
            "text": text[:4000],
            "disable_web_page_preview": True,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        try:
            result = self._call("editMessageText", payload)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = json.loads(exc.read() or b"{}")
                detail = str(body.get("description") or "")
            except Exception:  # noqa: BLE001
                detail = ""
            raise RuntimeError(detail or f"telegram edit failed: http {exc.code}") from exc
        if not result.get("ok"):
            raise RuntimeError(str(result.get("description") or "telegram edit failed"))
        return True

    def answer_callback(self, callback_id, text=""):
        try:
            self._call("answerCallbackQuery", {
                "callback_query_id": str(callback_id),
                "text": str(text or "")[:200],
            }, timeout=10)
            return True
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                body = json.loads(exc.read() or b"{}")
                detail = str(body.get("description") or "")
            except Exception:  # noqa: BLE001
                detail = ""
            log.warning("telegram callback answer failed: http %s %s", exc.code, detail[:160])
            return False
        except Exception as exc:  # noqa: BLE001
            log.warning("telegram callback answer failed: %s", str(exc)[:160])
            return False

    def download_image(self, file_id, name="image", max_bytes=None):
        limit = max_bytes or media.MAX_IMAGE_BYTES
        result = self._call("getFile", {"file_id": str(file_id)}, timeout=20)
        if not result.get("ok"):
            raise RuntimeError(str(result.get("description") or "telegram getFile failed")[:160])
        file_path = str((result.get("result") or {}).get("file_path") or "").strip()
        parts = [part for part in file_path.split("/") if part]
        if not parts or any(part in (".", "..") for part in parts):
            raise RuntimeError("telegram returned a bad file path")
        url = f"{self.base}/file/bot{self.token}/{urllib.parse.quote('/'.join(parts), safe='/')}"
        request = urllib.request.Request(url, headers={"User-Agent": "dispatch-agent/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                length = response.headers.get("Content-Length")
                if length and length.isdigit() and int(length) > limit:
                    raise RuntimeError("image is too large")
                chunks = []
                total = 0
                while True:
                    chunk = response.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > limit:
                        raise RuntimeError("image is too large")
                    chunks.append(chunk)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"telegram file download failed: http {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"telegram file download failed: {str(exc)[:120]}") from exc
        except (TimeoutError, OSError) as exc:
            raise RuntimeError(f"telegram file download failed: {str(exc)[:120]}") from exc
        return media.save_bytes(b"".join(chunks), name=name)

    def message_images(self, message):
        """Download and store supported image attachments from one Telegram message."""
        candidates = []
        photos = message.get("photo")
        if isinstance(photos, list) and photos:
            best = max(
                (item for item in photos if isinstance(item, dict) and item.get("file_id")),
                key=lambda item: (
                    int(item.get("width") or 0) * int(item.get("height") or 0),
                    int(item.get("file_size") or 0),
                ),
                default=None,
            )
            if best:
                candidates.append((best.get("file_id"), "photo.jpg", best.get("file_size")))
        document = message.get("document")
        if isinstance(document, dict) and document.get("file_id"):
            mime = str(document.get("mime_type") or "").split(";", 1)[0].strip().lower()
            if mime in media.SUPPORTED_MIME:
                candidates.append((
                    document.get("file_id"),
                    str(document.get("file_name") or "image"),
                    document.get("file_size"),
                ))
        if not candidates:
            return [], ["unsupported image type"]
        attachments = []
        notes = []
        for file_id, name, declared_size in candidates[:media.MAX_ATTACHMENTS]:
            try:
                if declared_size and int(declared_size) > media.MAX_IMAGE_BYTES:
                    raise ValueError("image is too large")
                attachments.append(self.download_image(file_id, name=name))
            except Exception as exc:  # noqa: BLE001
                note = str(exc)[:180]
                notes.append(note)
                db.add_event(
                    kind="media_rejected",
                    text=f"telegram image ignored: {note}",
                    data={"file_id": str(file_id)[:120]},
                )
        return attachments, notes

    def _sender_allowed(self, user_id, username):
        user_id = str(user_id or "")
        username = str(username or "").strip().lower().lstrip("@")
        return user_id in self.allowed or (username and username in self.allowed_usernames)

    def _handle_callback(self, callback, resolve_approval):
        callback_id = callback.get("id")
        sender = callback.get("from") or {}
        user_id = str(sender.get("id") or "")
        username = str(sender.get("username") or "")
        if not self._sender_allowed(user_id, username):
            db.add_event(
                kind="channel_blocked",
                text="ignored telegram approval button from unknown sender",
                data={"user_id": user_id, "username": username},
            )
            self.answer_callback(callback_id, "not allowed")
            return
        data = str(callback.get("data") or "")
        parts = data.split(":")
        if len(parts) != 3 or parts[0] != "a" or not parts[1] or parts[2] not in ("0", "1"):
            self.answer_callback(callback_id, "bad approval action")
            return
        decision = "approve" if parts[2] == "1" else "deny"
        try:
            if resolve_approval is None:
                raise RuntimeError("approval resolver unavailable")
            # Answer Telegram before editing the batch message. Editing can hit
            # the network and callback IDs expire; the owner should get a quick
            # toast either way.
            updated = resolve_approval(ident=parts[1], decision=decision, refresh=False)
            status = (updated or {}).get("status") or "unknown"
            code = (updated or {}).get("code") or parts[1]
            if status == "approved":
                answer = f"approved {code}"
            elif status == "denied":
                answer = f"denied {code}"
            else:
                answer = f"approval is {status}"
            self.answer_callback(callback_id, answer)
        except Exception as exc:  # noqa: BLE001
            self.answer_callback(callback_id, f"couldn't resolve: {str(exc)[:120]}")
        finally:
            refresh_approval_batch()

    def poll_once(self, ingest, stop_event, resolve_approval=None, secretary_ingest=None):
        offset = db.get_state("telegram:offset") or ""
        query = {"timeout": 1}
        if offset:
            query["offset"] = offset
        data = self._call("getUpdates", query=query, timeout=12)
        if not data.get("ok"):
            return
        for update in data.get("result") or []:
            update_id = update.get("update_id")
            callback = update.get("callback_query")
            if callback:
                self._handle_callback(callback, resolve_approval)
                if update_id is not None:
                    db.set_state("telegram:offset", str(int(update_id) + 1))
                continue
            message = update.get("message") or update.get("edited_message") or {}
            text = (message.get("text") or message.get("caption") or "").strip()
            has_media = bool(message.get("photo") or message.get("document"))
            if not text and not has_media:
                if update_id is not None:
                    db.set_state("telegram:offset", str(int(update_id) + 1))
                continue
            chat_id = str((message.get("chat") or {}).get("id") or "")
            user_id = str((message.get("from") or {}).get("id") or "")
            sender = message.get("from") or {}
            username = str(sender.get("username") or "").strip().lower().lstrip("@")
            if not chat_id or not user_id or not self._sender_allowed(user_id, username):
                chat = message.get("chat") or {}
                is_private = (
                    str(chat.get("type") or "private") == "private"
                    and str(chat_id) == str(user_id)
                    and not bool(sender.get("is_bot"))
                )
                if secretary_ingest and is_private and config.secretary_enabled():
                    display = " ".join(
                        part for part in (sender.get("first_name"), sender.get("last_name")) if part
                    ).strip() or username or "guest"
                    try:
                        secretary_ingest(
                            update_id=f"telegram:{update_id}",
                            chat_id=chat_id,
                            user_id=user_id,
                            username=username,
                            display_name=display[:120],
                            text=text,
                            has_media=has_media,
                        )
                    except Exception as exc:  # noqa: BLE001
                        db.add_event(
                            kind="secretary_error",
                            text=f"secretary enqueue failed: {str(exc)[:160]}",
                            data={"chat_id": chat_id, "user_id": user_id},
                        )
                else:
                    db.add_event(kind="channel_blocked", text="ignored telegram message from unknown sender",
                                 data={"chat_id": chat_id, "user_id": user_id, "username": username})
                if update_id is not None:
                    db.set_state("telegram:offset", str(int(update_id) + 1))
                continue
            db.set_state("owner:telegram", f"telegram:{chat_id}")
            attachments = []
            notes = []
            if has_media:
                try:
                    attachments, notes = self.message_images(message)
                except Exception as exc:  # noqa: BLE001
                    notes = [str(exc)[:160]]
                    db.add_event(kind="media_rejected", text=f"telegram image ignored: {notes[0]}")
            if notes:
                note = "[image could not be read: " + "; ".join(notes[:2]) + "]"
                text = f"{text}\n{note}".strip() if text else note
            elif not text and attachments:
                text = "[image attached]"
            # Advance only after the update is durably ingested. A crash before
            # this line replays the update; inbound dedup drops the duplicate.
            ingest(
                channel="telegram",
                conversation_id=f"telegram:{chat_id}",
                sender=user_id,
                text=text,
                external_id=f"telegram:{update_id}",
                attachments=attachments,
            )
            if update_id is not None:
                db.set_state("telegram:offset", str(int(update_id) + 1))

    def run_poll(self, ingest, stop_event, resolve_approval=None, secretary_ingest=None):
        if not self.enabled:
            return
        while not stop_event.is_set():
            try:
                self.poll_once(
                    ingest, stop_event, resolve_approval=resolve_approval,
                    secretary_ingest=secretary_ingest,
                )
            except Exception as exc:  # noqa: BLE001
                log.warning("telegram poll failed: %s", str(exc)[:200])
                stop_event.wait(2)
                continue
            stop_event.wait(0.5)


def start_telegram_thread(ingest, stop_event, resolve_approval=None, secretary_ingest=None):
    channel = TelegramChannel()
    if not channel.enabled:
        return None

    def loop():
        channel.run_poll(
            ingest, stop_event, resolve_approval=resolve_approval,
            secretary_ingest=secretary_ingest,
        )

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
