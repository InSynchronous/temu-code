"""TemuBot agent daemon: HTTP API plus coordinator, jobs, scheduler, channels."""

from __future__ import annotations

import json
import logging
import os
import re
import signal
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import __version__, channels, coding, config, db, identity, mcp_registry, media, orchestrator, policy, proactive, scheduler, secretary, tools, watches
from .util import iso, json_load, now, parse_when

log = logging.getLogger("agent.daemon")


APPROVE_RE = re.compile(
    r"^(?:yes|y|yea|yeah|yep|yup|ya|approve|approved|do it|go|go ahead|send|send it)"
    r"(?:\s+(?:please|thanks|do it|[a-z0-9]{4}))*[.!]*$",
    re.I,
)
DENY_RE = re.compile(
    r"^(?:no|n|nay|nah|nope|deny|denied|cancel|don't|dont|drop|drop it)"
    r"(?:\s+(?:thanks|please|way|[a-z0-9]{4}))*[.!]*$",
    re.I,
)


def _decision(text):
    raw = (text or "").strip()
    if APPROVE_RE.match(raw):
        return "approve"
    if DENY_RE.match(raw):
        return "deny"
    return None


def _command_name(text):
    raw = (text or "").strip()
    if not raw.startswith("/"):
        return ""
    token = raw.split(None, 1)[0].lower().split("@", 1)[0]
    if token in ("/clear", "/context", "/yolo", "/model", "/proactive"):
        return token[1:]
    return ""


def _fmt_token_count(value):
    value = int(value or 0)
    if value >= 1000:
        return f"{value / 1000:.1f}k".replace(".0k", "k")
    return str(value)


def _context_summary(report):
    return (
        f"context: {report.get('messages', 0)} msgs, "
        f"~{_fmt_token_count(report.get('tokens'))} / "
        f"{_fmt_token_count(report.get('limit'))} tokens "
        f"({report.get('percent', 0)}%)"
    )


def _yolo_request(text):
    parts = (text or "").strip().split()
    arg = parts[1].lower() if len(parts) > 1 else ""
    if arg in ("on", "enable", "true", "1"):
        return True
    if arg in ("off", "disable", "false", "0"):
        return False
    if arg in ("status", "?"):
        return None
    if arg in ("", "toggle"):
        return db.get_state("yolo") != "1"
    return "invalid"


def _model_request(text):
    parts = (text or "").strip().split()
    if len(parts) < 2:
        return None
    arg = parts[1].lower()
    if arg in ("reset", "default", "off"):
        return "reset"
    if arg in ("list", "help", "aliases"):
        return "list"
    slug = config.resolve_model_alias("-".join(parts[1:]))
    return slug or "invalid"


def _proactive_request(text):
    parts = (text or "").strip().split()
    arg = parts[1].lower() if len(parts) > 1 else ""
    if arg in ("on", "enable", "true", "1"):
        return True
    if arg in ("off", "disable", "false", "0"):
        return False
    if arg in ("status", "?"):
        return None
    if arg in ("", "toggle"):
        return not proactive.is_enabled()
    return "invalid"


def _set_yolo(enabled):
    enabled = bool(enabled)
    previous = db.get_state("yolo") == "1"
    db.set_state("yolo", "1" if enabled else "0")
    auto_approved = 0
    if enabled:
        for item in db.pending_approvals():
            if item.get("tool") in policy.EXTERNAL_SEND_TOOLS:
                continue
            updated = resolve_approval(ident=item["id"], decision="approve", refresh=False)
            if updated and updated.get("status") == "approved":
                auto_approved += 1
        if auto_approved:
            try:
                channels.refresh_approval_batch()
            except Exception:  # noqa: BLE001
                pass
    db.add_event(
        kind="yolo_toggled",
        text=f"yolo mode {'on' if enabled else 'off'}",
        data={"yolo": enabled, "changed": previous != enabled, "auto_approved": auto_approved},
    )
    return {"yolo": enabled, "changed": previous != enabled, "auto_approved": auto_approved}


def resolve_approval(ident=None, code=None, decision="approve", refresh=True):
    if decision not in ("approve", "deny"):
        raise ValueError("decision must be approve or deny")
    approval = db.get_approval(ident=ident, code=code)
    if not approval:
        raise ValueError("approval not found")
    updated = db.resolve_approval(approval["id"], decision)
    if not updated:
        raise ValueError("approval not found")
    if updated.get("status") in ("approved", "denied") and updated.get("run_id"):
        run = db.get_run_row(updated["run_id"])
        if run and run.get("status") == "waiting_approval":
            db.update_run(updated["run_id"], status="queued", error="")
            db.add_event(updated["run_id"], kind="approval_resolved",
                         text=f"approval {updated['code']} {updated['status']}",
                         data={"approval_id": updated["id"], "decision": updated["status"]})
    if refresh:
        try:
            channels.refresh_approval_batch()
        except Exception:  # noqa: BLE001
            pass
    return updated


def approval_ack_text(updated, requested_decision):
    status = updated.get("status")
    if status == "approved" and requested_decision == "approve":
        return "approved."
    if status == "denied":
        if updated.get("decision") == "payload changed":
            return "that approval is blocked because its payload changed."
        return "denied."
    if status == "expired":
        return "that approval expired, so nothing ran."
    if status == "approved":
        return "that approval was already approved."
    return f"that approval is {status}, so nothing ran."


def ingest_owner_message(channel, conversation_id, sender, text, external_id, attachments=None):
    """Record an owner message and either resolve approval, stop, or queue a run."""
    text = (text or "").strip()
    attachments = attachments if isinstance(attachments, list) else []
    if not text and attachments:
        text = "[image attached]"
    command = _command_name(text)
    meta = {"attachments": attachments} if attachments else {}
    if command:
        meta["command"] = command
    message_id, duplicate = db.record_inbound(
        channel, external_id, conversation_id, str(sender), text, meta=meta or None
    )
    if duplicate:
        return {"message_id": message_id, "run_id": None, "approval_resolved": False, "ignored": True}
    db.set_state("owner:channel", channel)
    db.set_state("owner:conversation", conversation_id)
    lower = text.lower().strip()
    if not text:
        return {"message_id": message_id, "run_id": None, "approval_resolved": False, "ignored": True}
    if command == "clear":
        cancelled = db.cancel_conversation_runs(conversation_id, reason="context cleared")
        channels.send_to_owner(
            "context cleared.",
            run_id=None,
            channel=channel,
            conversation_id=conversation_id,
            idempotency_key=f"command:{message_id}:clear",
            meta={"kind": "command_reply", "command": "clear"},
        )
        marker = orchestrator.clear_context(conversation_id)
        if cancelled.get("approvals"):
            try:
                channels.refresh_approval_batch()
            except Exception:  # noqa: BLE001
                pass
        return {
            "message_id": message_id,
            "run_id": None,
            "approval_resolved": False,
            "ignored": True,
            "command": "clear",
            "cleared_after_id": marker,
            "cancelled_runs": cancelled.get("runs", 0),
        }
    if command == "context":
        report = orchestrator.context_report(conversation_id)
        summary = _context_summary(report)
        channels.send_to_owner(
            summary,
            run_id=None,
            channel=channel,
            conversation_id=conversation_id,
            idempotency_key=f"command:{message_id}:context",
            meta={"kind": "command_reply", "command": "context"},
        )
        db.add_event(kind="context_report", text=summary, data=report)
        return {
            "message_id": message_id,
            "run_id": None,
            "approval_resolved": False,
            "ignored": True,
            "command": "context",
            "context": report,
        }
    if command == "yolo":
        action = _yolo_request(text)
        if action == "invalid":
            reply = "usage: /yolo [on|off|status]"
            enabled = db.get_state("yolo") == "1"
            changed = False
            auto_approved = 0
        elif action is None:
            enabled = db.get_state("yolo") == "1"
            changed = False
            auto_approved = 0
            reply = (
                "yolo is on. local approvals auto-approve; sends still ask."
                if enabled
                else "yolo is off."
            )
        else:
            result = _set_yolo(action)
            enabled = result["yolo"]
            changed = result["changed"]
            auto_approved = result["auto_approved"]
            if enabled:
                reply = (
                    f"yolo on. auto-approved {auto_approved} waiting; sends still ask."
                    if auto_approved
                    else "yolo on. local approvals auto-approve; sends still ask."
                )
            else:
                reply = "yolo off. approvals gated again."
        channels.send_to_owner(
            reply,
            run_id=None,
            channel=channel,
            conversation_id=conversation_id,
            idempotency_key=f"command:{message_id}:yolo",
            meta={"kind": "command_reply", "command": "yolo"},
        )
        return {
            "message_id": message_id,
            "run_id": None,
            "approval_resolved": False,
            "ignored": True,
            "command": "yolo",
            "yolo": enabled,
            "changed": changed,
            "auto_approved": auto_approved,
        }
    if command == "model":
        action = _model_request(text)
        if action == "invalid":
            reply = "usage: /model [deepseek|muse|list|<slug>|reset]"
            slug = orchestrator.effective_model()
            changed = False
        elif action == "list":
            slug = orchestrator.effective_model()
            changed = False
            reply = (
                f"active model: {slug} (default {config.model_name()})\n"
                "aliases: deepseek -> deepseek-v4.1-flash, muse -> muse-ember-1.1\n"
                "note: -free slugs hit the public free endpoint and hit quota limits easily."
            )
        elif action is None:
            slug = orchestrator.effective_model()
            changed = False
            override = (db.get_state("model:override") or "").strip()
            reply = f"model: {slug}" + (f" (override, default {config.model_name()})" if override else f" (default {config.model_name()})")
        elif action == "reset":
            db.set_state("model:override", "")
            slug = config.model_name()
            changed = True
            reply = f"model reset to {slug}."
        else:
            db.set_state("model:override", action)
            slug = action
            changed = True
            reply = f"model set to {slug}. applies from the next reply on."
            if config.is_free_model(slug) and not config.is_go_model(slug):
                reply += " note: -free slugs use the public free endpoint and often hit quota limits; use /model deepseek or /model muse if it fails."
        channels.send_to_owner(
            reply,
            run_id=None,
            channel=channel,
            conversation_id=conversation_id,
            idempotency_key=f"command:{message_id}:model",
            meta={"kind": "command_reply", "command": "model"},
        )
        return {
            "message_id": message_id,
            "run_id": None,
            "approval_resolved": False,
            "ignored": True,
            "command": "model",
            "model": slug,
            "changed": changed,
        }
    if command == "proactive":
        action = _proactive_request(text)
        if action == "invalid":
            reply = "usage: /proactive [on|off|status]"
            enabled = proactive.is_enabled()
            changed = False
        elif action is None:
            enabled = proactive.is_enabled()
            changed = False
            if enabled:
                reply = (
                    f"proactive dms on. {config.proactive_max_per_day()}/day, "
                    f"{config.proactive_hours_start()}-{config.proactive_hours_end()}."
                )
            else:
                reply = "proactive dms off."
        else:
            enabled = proactive.set_enabled(action)
            changed = True
            reply = "proactive dms on." if enabled else "proactive dms off."
        channels.send_to_owner(
            reply,
            run_id=None,
            channel=channel,
            conversation_id=conversation_id,
            idempotency_key=f"command:{message_id}:proactive",
            meta={"kind": "command_reply", "command": "proactive"},
        )
        return {
            "message_id": message_id,
            "run_id": None,
            "approval_resolved": False,
            "ignored": True,
            "command": "proactive",
            "enabled": enabled,
            "changed": changed,
        }
    if db.get_state("paused") == "1":
        db.add_event(kind="message_ignored", text="message received while agent is paused")
        return {"message_id": message_id, "run_id": None, "approval_resolved": False, "ignored": True}
    if lower.rstrip(".! ") in ("stop", "/stop", "stop everything", "cancel everything"):
        runs, jobs = db.request_stop_all()
        coding.terminate_all()
        channels.refresh_approval_batch()
        db.add_event(kind="stop_requested", text=f"owner stopped work: {runs} run(s), {jobs} job(s)")
        channels.send_to_owner("stopped.", run_id=None, channel=channel, conversation_id=conversation_id,
                               idempotency_key=f"stop:{message_id}")
        return {"message_id": message_id, "run_id": None, "approval_resolved": False, "ignored": True}
    # Approval replies: "yes", "no", or with a 4-char code. Ambiguous only when
    # multiple approvals are pending and no code was supplied.
    decision = _decision(text)
    if decision:
        pending = db.pending_approvals()
        if pending:
            upper = text.upper()
            chosen = next(
                (item for item in pending if re.search(rf"\b{re.escape(item['code'].upper())}\b", upper)),
                None,
            )
            if not chosen and len(pending) == 1:
                chosen = pending[0]
            if chosen:
                updated = resolve_approval(ident=chosen["id"], decision=decision)
                channels.send_to_owner(
                    approval_ack_text(updated, decision),
                    run_id=updated.get("run_id"),
                    channel=channel,
                    conversation_id=conversation_id,
                    idempotency_key=f"approval-ack:{updated['id']}:{decision}:{updated.get('status')}",
                    meta={"kind": "approval_ack", "approval_id": updated["id"]},
                )
                return {"message_id": message_id, "run_id": updated.get("run_id"), "approval_resolved": True, "ignored": False}
            if len(pending) > 1:
                channels.send_to_owner(
                    "multiple approvals are waiting. reply with the code, like yea "
                    + pending[0]["code"]
                    + " or nay "
                    + pending[0]["code"]
                    + ".",
                    channel=channel, conversation_id=conversation_id,
                    idempotency_key=f"approval-ambiguous:{message_id}",
                )
                return {"message_id": message_id, "run_id": None, "approval_resolved": False, "ignored": True}
    run_id = db.create_run(text, trigger_message_id=message_id, conversation_id=conversation_id, channel=channel)
    db.add_event(
        run_id, kind="message_received", text=f"owner message queued run {run_id}",
        data={"message_id": message_id, "attachments": len(attachments)},
    )
    return {
        "message_id": message_id,
        "run_id": run_id,
        "approval_resolved": False,
        "ignored": False,
        "attachments": attachments,
    }


class Service:
    def __init__(self):
        self.started_at = iso()
        self.token = config.agent_token()
        self.stop_event = threading.Event()
        self.threads = []

    def start(self):
        db.init()
        self.stop_event.clear()
        self.threads = [
            threading.Thread(target=orchestrator.coordinator_loop, args=(self.stop_event,), name="coordinator", daemon=True),
            threading.Thread(target=coding.job_worker_loop, args=(self.stop_event,), name="jobs", daemon=True),
            threading.Thread(target=scheduler.scheduler_loop, args=(self.stop_event,), name="scheduler", daemon=True),
            threading.Thread(target=proactive.loop, args=(self.stop_event,), name="proactive", daemon=True),
            threading.Thread(target=watches.needs_loop, args=(self.stop_event,), name="needs-watch", daemon=True),
            threading.Thread(target=watches.email_loop, args=(self.stop_event,), name="email-watch", daemon=True),
            threading.Thread(target=watches.news_loop, args=(self.stop_event,), name="news-watch", daemon=True),
            threading.Thread(target=channels.outbox_worker_loop, args=(self.stop_event,), name="outbox", daemon=True),
        ]
        for thread in self.threads:
            thread.start()
        telegram = channels.start_telegram_thread(
            ingest_owner_message_telegram,
            self.stop_event,
            resolve_approval=resolve_approval,
            secretary_ingest=secretary.enqueue_guest_message,
        )
        if telegram:
            self.threads.append(telegram)
        if config.secretary_enabled():
            worker = threading.Thread(
                target=secretary.worker_loop, args=(self.stop_event,),
                name="secretary", daemon=True,
            )
            worker.start()
            self.threads.append(worker)
        mcp_thread = mcp_registry.start_background_refresh(self.stop_event)
        if mcp_thread:
            self.threads.append(mcp_thread)
        try:
            channels.refresh_approval_batch()
        except Exception:  # noqa: BLE001
            pass

    def stop(self):
        self.stop_event.set()
        try:
            coding.requeue_running_jobs("agent shutdown")
        except Exception:  # noqa: BLE001
            log.exception("failed to requeue running jobs on shutdown")

    def status(self):
        telegram = channels.TelegramChannel()
        return {
            "ok": True,
            "name": "TemuBot",
            "version": __version__,
            "paused": db.get_state("paused") == "1",
            "yolo": db.get_state("yolo") == "1",
            "pid": os.getpid(),
            "started_at": self.started_at,
            "model": orchestrator.effective_model(),
            "session": "main",
            "channels": {
                "webchat": {"enabled": True},
                "telegram": {"enabled": telegram.enabled},
            },
            "secretary": {
                "enabled": config.secretary_enabled(),
                "model": config.secretary_model(),
                "new_peers_per_day": config.secretary_new_peers_per_day(),
                "context_limit": config.context_limit_tokens(),
            },
            "proactive": {
                "enabled": proactive.is_enabled(),
                "last_sent_at": db.get_state("proactive:last_sent_at") or "",
                "max_per_day": config.proactive_max_per_day(),
                "hours": [config.proactive_hours_start(), config.proactive_hours_end()],
            },
            "watches": watches.status(),
            "counts": db.count_state(),
            "identity": {"name": "TemuBot"},
            "last_message_at": (db.list_messages(conversation_id=None, session_limit=1) or [{}])[-1].get("created_at"),
        }


def ingest_owner_message_telegram(**kwargs):
    return ingest_owner_message(
        kwargs["channel"],
        kwargs["conversation_id"],
        kwargs["sender"],
        kwargs["text"],
        kwargs["external_id"],
        attachments=kwargs.get("attachments"),
    )


class Handler(BaseHTTPRequestHandler):
    server_version = "TemuBot/1.0"
    service = None

    def log_message(self, fmt, *args):
        sys.stderr.write("%s %s\n" % (self.log_date_time_string(), fmt % args))

    def send_json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _auth(self):
        header = self.headers.get("Authorization") or ""
        token = header[7:].strip() if header.lower().startswith("bearer ") else ""
        if not token:
            token = (self.headers.get("X-Dispatch-Agent-Token") or "").strip()
        return bool(token and token == self.service.token)

    def _body(self):
        try:
            path = urlparse(self.path).path
            limit = 20_000_000 if path == "/api/agent/message" else 512000
            declared = int(self.headers.get("Content-Length") or 0)
            if declared > limit:
                raise ValueError("request body too large")
            length = max(0, min(declared, limit))
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw or b"{}")
        except (ValueError, OSError):
            raise ValueError("bad json")
        if not isinstance(body, dict):
            raise ValueError("bad json")
        return body

    def _dispatch(self, method):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)
        if method == "GET" and path == "/health":
            self.send_json({"ok": True, "name": "TemuBot"})
            return
        if not path.startswith("/api/agent"):
            self.send_json({"error": "not found"}, 404)
            return
        if not self._auth():
            self.send_json({"error": "unauthorized"}, 401)
            return
        try:
            if method == "GET":
                self._get(path, query)
            elif method == "POST":
                self._post(path, self._body())
            elif method == "DELETE":
                self._delete(path)
            else:
                self.send_json({"error": "method not allowed"}, 405)
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400)
        except LookupError as exc:
            self.send_json({"error": str(exc)}, 404)
        except Exception as exc:  # noqa: BLE001
            log.exception("agent API error %s %s: %s", method, path, exc)
            self.send_json({"error": str(exc)[:400]}, 502)

    def _get(self, path, query):
        if path == "/api/agent/status":
            self.send_json(self.service.status())
            return
        media_match = re.fullmatch(r"/api/agent/media/([a-f0-9]{24})", path)
        if media_match:
            mime, data = media.image_for_id(media_match.group(1))
            if not data:
                raise LookupError("media not found")
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "private, max-age=3600")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/agent/messages":
            conv = (query.get("conversation_id") or ["webchat:main"])[0]
            after = int((query.get("after") or ["0"])[0] or 0)
            limit = int((query.get("limit") or ["100"])[0] or 100)
            self.send_json({"items": db.list_messages(conversation_id=conv or None, after=after, limit=limit)})
            return
        if path == "/api/agent/conversations":
            limit = int((query.get("limit") or ["100"])[0] or 100)
            include_archived = str((query.get("include_archived") or ["0"])[0]).lower() in ("1", "true", "yes")
            self.send_json({"items": db.list_conversations(include_archived=include_archived, limit=limit)})
            return
        if path == "/api/agent/runs":
            limit = int((query.get("limit") or ["20"])[0] or 20)
            self.send_json({"items": db.list_runs(limit)})
            return
        match = re.fullmatch(r"/api/agent/runs/(\d+)", path)
        if match:
            run = db.get_run(int(match.group(1)), include_private=True)
            if not run:
                raise LookupError("run not found")
            self.send_json({"item": run})
            return
        if path == "/api/agent/audit":
            limit = int((query.get("limit") or ["100"])[0] or 100)
            raw_run = (query.get("run_id") or [""])[0]
            run_id = int(raw_run) if raw_run else None
            self.send_json({"items": db.list_audit(run_id=run_id, limit=limit)})
            return
        if path == "/api/agent/projects":
            self.send_json(coding.list_projects())
            return
        if path == "/api/agent/tools":
            server_map = {item["name"]: item for item in db.list_mcp_servers()}
            items = []
            for spec in tools.BUILTIN_SPECS:
                name = spec["name"]
                if name in policy.READ_TOOLS:
                    risk = "R0"
                elif name in policy.SAFE_LOCAL_TOOLS or name in policy.LOCAL_TOOLS or name == "remember":
                    risk = "R1"
                else:
                    risk = "R2"
                items.append({
                    "name": name,
                    "description": spec.get("description") or "",
                    "parameters": spec.get("parameters") or {},
                    "source": "builtin",
                    "risk": risk,
                    "enabled": True,
                })
            for row in db.list_mcp_tools():
                server = server_map.get(row["server"])
                items.append({
                    "name": f"mcp__{row['server']}__{row['name']}",
                    "description": row.get("description") or "",
                    "parameters": json_load(row.get("schema"), {}),
                    "source": f"mcp:{row['server']}",
                    "server": row["server"],
                    "tool": row["name"],
                    "risk": row.get("risk") or "R2",
                    "enabled": bool(server and server.get("enabled") and row.get("enabled")),
                })
            self.send_json({"items": items})
            return
        if path == "/api/agent/events":
            after = int((query.get("after") or ["0"])[0] or 0)
            limit = int((query.get("limit") or ["100"])[0] or 100)
            tail = str((query.get("tail") or ["0"])[0]).lower() in ("1", "true", "yes")
            self.send_json({"items": db.list_events(after, limit, tail=tail)})
            return
        if path == "/api/agent/approvals":
            status = (query.get("status") or [None])[0]
            limit = int((query.get("limit") or ["50"])[0] or 50)
            self.send_json({"items": db.list_approvals(status=status, limit=limit)})
            return
        if path == "/api/agent/memory":
            q = (query.get("q") or [""])[0]
            limit = int((query.get("limit") or ["50"])[0] or 50)
            self.send_json({"items": db.list_memories(query=q, limit=limit)})
            return
        if path == "/api/agent/reminders":
            self.send_json({"items": db.list_reminders()})
            return
        if path == "/api/agent/jobs":
            limit = int((query.get("limit") or ["30"])[0] or 30)
            self.send_json({"items": db.list_jobs(limit)})
            return
        if path == "/api/agent/routines":
            self.send_json({"items": db.list_routines()})
            return
        if path == "/api/agent/mcp":
            self.send_json({"items": mcp_registry.list_servers()})
            return
        if path == "/api/agent/skills":
            self.send_json({"items": [identity.skill_public(item) for item in identity.load_skills()]})
            return
        self.send_json({"error": "not found"}, 404)

    def _post(self, path, body):
        if path == "/api/agent/message":
            raw_images = body.get("images")
            if raw_images is None:
                raw_images = body.get("attachments")
            attachments = media.save_input_images(raw_images) if raw_images is not None else []
            text = str(body.get("text") or "").strip()
            if not text and not attachments:
                raise ValueError("text or image is required")
            channel = str(body.get("channel") or "webchat")
            conv = str(body.get("conversation_id") or ("webchat:main" if channel == "webchat" else f"{channel}:main"))
            external_id = str(body.get("external_id") or f"api:{uuid.uuid4().hex}")
            result = ingest_owner_message(channel, conv, "owner", text, external_id, attachments=attachments)
            self.send_json({"ok": True, **result})
            return
        if path == "/api/agent/conversations":
            if body.get("id") is not None:
                conv_id = str(body.get("id") or "").strip()
                if not conv_id:
                    raise ValueError("id is required")
                updates = {}
                if "title" in body:
                    updates["title"] = str(body.get("title") or "").strip()[:120]
                if "pinned" in body:
                    if not isinstance(body.get("pinned"), bool):
                        raise ValueError("pinned must be true or false")
                    updates["pinned"] = body["pinned"]
                if "archived" in body:
                    if not isinstance(body.get("archived"), bool):
                        raise ValueError("archived must be true or false")
                    updates["archived"] = body["archived"]
                item = db.update_conversation(conv_id, **updates)
                if not item:
                    raise LookupError("conversation not found")
            else:
                item = db.create_conversation(
                    str(body.get("title") or "").strip(),
                    str(body.get("channel") or "webchat"),
                )
            self.send_json({"item": item})
            return
        if path == "/api/agent/approvals/resolve":
            raw_decision = body.get("decision")
            if raw_decision is None:
                raise ValueError("decision must be approve or deny")
            decision = str(raw_decision).strip().lower()
            if decision in ("yes", "approved", "ok"):
                decision = "approve"
            if decision in ("no", "denied", "cancel"):
                decision = "deny"
            if decision not in ("approve", "deny"):
                raise ValueError("decision must be approve or deny")
            current = db.get_approval(ident=body.get("id"), code=body.get("code"))
            if not current:
                raise LookupError("approval not found")
            if current["status"] != "pending":
                self.send_json(
                    {"error": f"approval is already {current['status']}; nothing ran",
                     "approval": db.approval_public(current)},
                    409,
                )
                return
            updated = resolve_approval(ident=current["id"], code=None, decision=decision)
            expected = "approved" if decision == "approve" else "denied"
            if updated.get("status") != expected:
                message = (
                    "approval payload changed; execution blocked"
                    if updated.get("decision") == "payload changed"
                    else f"approval is {updated.get('status')}; nothing ran"
                )
                self.send_json(
                    {"error": message, "approval": db.approval_public(updated)},
                    409,
                )
                return
            self.send_json({"ok": True, "approval": db.approval_public(updated), "run_id": updated.get("run_id")})
            return
        if path == "/api/agent/stop":
            runs, jobs = db.request_stop_all()
            coding.terminate_all()
            channels.refresh_approval_batch()
            db.add_event(kind="stop_requested", text=f"stop via API: {runs} run(s), {jobs} job(s)")
            self.send_json({"ok": True, "cancelled_runs": runs, "cancelled_jobs": jobs})
            return
        if path == "/api/agent/pause":
            if not isinstance(body.get("paused"), bool):
                raise ValueError("paused must be true or false")
            db.set_state("paused", "1" if body["paused"] else "0")
            if body["paused"]:
                coding.pause_running_jobs()
            db.add_event(kind="paused" if body["paused"] else "resumed", text="agent paused" if body["paused"] else "agent resumed")
            self.send_json({"ok": True, "paused": body["paused"]})
            return
        if path == "/api/agent/yolo":
            if not isinstance(body.get("yolo"), bool):
                raise ValueError("yolo must be true or false")
            result = _set_yolo(body["yolo"])
            self.send_json({"ok": True, **result})
            return
        if path == "/api/agent/memory":
            content = str(body.get("content") or "").strip()
            if not content:
                raise ValueError("content is required")
            item = db.add_memory(content, scope=str(body.get("scope") or "owner"), source=str(body.get("source") or "owner"))
            self.send_json({"item": item})
            return
        if path == "/api/agent/reminders":
            text = str(body.get("text") or "").strip()
            if not text:
                raise ValueError("text is required")
            due = parse_when(body.get("due_at"), body.get("delay_seconds"))
            if not due:
                raise ValueError("due_at or delay_seconds is required")
            item = db.add_reminder(text, due)
            self.send_json({"item": item})
            return
        if path == "/api/agent/routines":
            name = str(body.get("name") or "").strip()
            prompt = str(body.get("prompt") or "").strip()
            schedule_text = str(body.get("schedule") or "").strip()
            if not name or not prompt or not schedule_text:
                raise ValueError("name, prompt, and schedule are required")
            nxt = scheduler.next_run(schedule_text)
            existing = None
            if body.get("id") is not None:
                try:
                    existing = db.get_routine(int(body["id"]))
                except (TypeError, ValueError):
                    existing = None
            if existing is None:
                existing = db.find_routine_by_name(name)
            if existing:
                db.update_routine(
                    existing["id"], name=name, prompt=prompt, schedule=schedule_text,
                    enabled=bool(body.get("enabled", existing["enabled"])),
                    next_run_at=iso(nxt),
                )
                item = db.get_routine(existing["id"])
            else:
                item = db.add_routine(name, prompt, schedule_text, nxt, enabled=bool(body.get("enabled", True)))
            self.send_json({"item": item})
            return
        match = re.fullmatch(r"/api/agent/routines/(\d+)/run", path)
        if match:
            routine = db.get_routine(int(match.group(1)))
            if not routine:
                raise LookupError("routine not found")
            channel, conv = channels.owner_target()
            run_id = db.create_run(routine["prompt"], conversation_id=conv, channel=channel)
            db.update_routine(routine["id"], last_run_at=iso())
            db.add_event(run_id, kind="routine_run", text=f"routine {routine['name']} test run {run_id}", data={"routine_id": routine["id"]})
            self.send_json({"ok": True, "run_id": run_id})
            return
        match = re.fullmatch(r"/api/agent/jobs/(\d+)/cancel", path)
        if match:
            job = coding.cancel_job(int(match.group(1)))
            if not job:
                raise LookupError("job not found")
            self.send_json({"ok": True, "job": job})
            return
        match = re.fullmatch(r"/api/agent/jobs/(\d+)/merge", path)
        if match:
            job_id = int(match.group(1))
            try:
                result = coding.merge_job(job_id)
            except coding.CodingError as exc:
                raise ValueError(str(exc)) from exc
            self.send_json({"ok": True, **result, "job": db.get_job(job_id)})
            return
        if path == "/api/agent/mcp":
            item = mcp_registry.add_server(body)
            self.send_json({"item": item})
            return
        match = re.fullmatch(r"/api/agent/mcp/([^/]+)/refresh", path)
        if match:
            name = unquote(match.group(1))
            if not db.get_mcp_server(name):
                raise LookupError("MCP server not found")
            self.send_json({"item": mcp_registry.refresh_server(name)})
            return
        match = re.fullmatch(r"/api/agent/mcp/([^/]+)/tools/([^/]+)", path)
        if match:
            if "enabled" not in body or not isinstance(body.get("enabled"), bool):
                raise ValueError("enabled must be true or false")
            server_name = unquote(match.group(1))
            tool_name = unquote(match.group(2))
            if not db.get_mcp_server(server_name):
                raise LookupError("MCP server not found")
            if not db.get_mcp_tool_row(server_name, tool_name):
                raise LookupError("MCP tool not found")
            self.send_json({"item": mcp_registry.set_tool_enabled(server_name, tool_name, body["enabled"])})
            return
        self.send_json({"error": "not found"}, 404)

    def _delete(self, path):
        match = re.fullmatch(r"/api/agent/memory/(\d+)", path)
        if match:
            self.send_json({"ok": db.delete_memory(int(match.group(1)))})
            return
        match = re.fullmatch(r"/api/agent/reminders/(\d+)", path)
        if match:
            self.send_json({"ok": db.cancel_reminder(int(match.group(1)))})
            return
        match = re.fullmatch(r"/api/agent/routines/(\d+)", path)
        if match:
            self.send_json({"ok": db.delete_routine(int(match.group(1)))})
            return
        match = re.fullmatch(r"/api/agent/mcp/([^/]+)", path)
        if match:
            name = unquote(match.group(1))
            if not db.get_mcp_server(name):
                raise LookupError("MCP server not found")
            self.send_json({"ok": mcp_registry.delete_server(name)})
            return
        self.send_json({"error": "not found"}, 404)

    def do_GET(self):
        self._dispatch("GET")

    def do_POST(self):
        self._dispatch("POST")

    def do_DELETE(self):
        self._dispatch("DELETE")

    def do_PUT(self):
        self._dispatch("PUT")

    def do_PATCH(self):
        self._dispatch("PATCH")



def make_server(service=None):
    service = service or Service()
    Handler.service = service
    server = ThreadingHTTPServer(("127.0.0.1", config.port()), Handler)
    return service, server


def main():
    logging.basicConfig(level=os.environ.get("DISPATCH_LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s", datefmt="%H:%M:%S",
                        stream=sys.stdout)
    config.ensure_dirs()
    db.init()
    service = Service()
    service.start()
    Handler.service = service
    server = ThreadingHTTPServer(("127.0.0.1", config.port()), Handler)

    def _handle_stop(_signum, _frame):
        raise KeyboardInterrupt

    try:
        signal.signal(signal.SIGTERM, _handle_stop)
        signal.signal(signal.SIGINT, _handle_stop)
    except Exception:  # noqa: BLE001
        pass
    log.info("TemuBot agent listening on http://127.0.0.1:%s", config.port())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        service.stop()
        server.server_close()
    return 0
