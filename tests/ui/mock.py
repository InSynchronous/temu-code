"""Route-mocked browser session for the Dispatch UI smoke suite.

The real dashboard server still serves index.html, ui.css, and app.js from
http://127.0.0.1:8789. Every /api/* request is answered from the fixture in
fixture.py, including POSTs, which are refused with a 500 and recorded as a
hard failure. Nothing the suite clicks can reach the live harness.
"""

from __future__ import annotations

import base64
import copy
import hashlib
import json
import os
import re
from urllib.parse import parse_qs, unquote, urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from fixture import build_fixture, iso

import datetime as _dt


def _kind_of(item):
    if item.get("priority") == "important":
        return "held"
    if item.get("reply_status") == "error":
        return "error"
    if item.get("reply_status") == "sent":
        return "replied"
    if item.get("skip"):
        return "skipped"
    if not item.get("priority"):
        return "pending"
    return "logged"


def _filtered(items, query):
    lane = (query.get("lane") or [""])[0]
    kind = (query.get("kind") or [""])[0]
    text = (query.get("q") or [""])[0].strip().lower()
    out = []
    for item in items:
        if lane and item.get("bucket") != lane:
            continue
        if kind and _kind_of(item) != kind:
            continue
        if text:
            haystack = " ".join(
                str(item.get(field) or "")
                for field in ("thread", "sender", "text", "reason", "reply")
            ).lower()
            if text not in haystack:
                continue
        out.append(item)
    return out


class Dashboard:
    """One isolated browser context with all API traffic mocked."""

    def __init__(
        self,
        browser,
        base_url=None,
        fixture=None,
        viewport=None,
        reduced_motion="reduce",
        entry="/harness.html",
    ):
        self.browser = browser
        self.entry = entry
        if base_url is None:
            base_url = os.environ.get("DISPATCH_UI_BASE_URL", "http://127.0.0.1:8789")
        self.base_url = base_url.rstrip("/")
        self.fixture = copy.deepcopy(fixture) if fixture is not None else build_fixture()
        self.context = browser.new_context(
            viewport=viewport or {"width": 1280, "height": 900},
            color_scheme="dark",
            reduced_motion=reduced_motion,
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(7000)

        self.page_errors: list[str] = []
        self.console_errors: list[str] = []
        self.failed_requests: list[str] = []
        self.aborted_requests: list[str] = []
        self.bad_responses: list[str] = []
        self.posts: list[dict] = []
        self.allow_http: set[int] = set()
        self.allow_console: list[re.Pattern] = []
        self.requests: list[str] = []
        self.agent_requests: list[dict] = []
        self.agent_writes: list[dict] = []
        self.overrides: dict[str, tuple[int, dict]] = {}

        self.context.route("**/favicon.ico", lambda route: route.fulfill(status=204, body=""))
        self.context.route("**/api/**", self._route)

        self.page.on("pageerror", lambda exc: self.page_errors.append(f"{type(exc).__name__}: {exc}"))
        self.page.on("console", self._console)
        self.page.on("requestfailed", self._request_failed)
        self.page.on("response", self._response)

    # ---------- routes ----------

    def _console(self, message):
        if message.type == "error":
            self.console_errors.append(message.text)

    def _request_failed(self, request):
        failure = request.failure or "failed"
        entry = f"{request.method} {request.url} -> {failure}"
        if "ERR_ABORTED" in failure and "/api/" in request.url:
            # A reload or navigation cancelled a poll in flight. Expected.
            self.aborted_requests.append(entry)
            return
        self.failed_requests.append(entry)

    def _response(self, response):
        status = response.status
        if status < 400:
            return
        if response.url.endswith("/favicon.ico"):
            return
        if status in self.allow_http:
            return
        self.bad_responses.append(f"{status} {response.request.method} {response.url}")

    def _json(self, route, payload, status=200):
        route.fulfill(
            status=status,
            content_type="application/json; charset=utf-8",
            headers={"cache-control": "no-store"},
            body=json.dumps(payload),
        )

    def _route(self, route):
        request = route.request
        parsed = urlparse(request.url)
        path = parsed.path
        query = parse_qs(parsed.query)
        self.requests.append(f"{request.method} {parsed.path}")

        if path.startswith("/api/agent/"):
            self._agent_route(route, parsed, query, request)
            return

        if request.method != "GET":
            self.posts.append(
                {
                    "method": request.method,
                    "path": path,
                    "body": request.post_data,
                }
            )
            self._json(route, {"error": "blocked by UI smoke suite"}, 500)
            return

        if path in self.overrides:
            status, payload = self.overrides[path]
            self._json(route, payload, status)
            return

        fixture = self.fixture

        if path == "/api/status":
            payload = copy.deepcopy(fixture["status"])
            if not payload.get("missing"):
                payload["last_poll"] = iso(_dt.datetime.now(_dt.timezone.utc))
            self._json(route, payload)
            return
        if path == "/api/presence":
            self._json(route, copy.deepcopy(fixture.get("presence") or {
                "ok": False, "status": "unavailable", "error": "", "source": "",
                "updated_at": None, "collected_at": None, "stale": True,
                "counts": {"online": 0, "idle": 0, "dnd": 0, "offline": 0}, "items": [],
            }))
            return
        if path == "/api/lanes":
            self._json(route, {"items": fixture["lanes"]})
            return
        if path == "/api/threads":
            self._json(route, {"items": fixture["threads"]})
            return
        if path == "/api/activity":
            items = _filtered(fixture["activity"], query)
            limit = int((query.get("limit") or ["400"])[0])
            self._json(route, {"items": items[: max(1, min(limit, 1000))]})
            return
        if path == "/api/needs":
            items = [
                item
                for item in fixture["activity"]
                if item.get("priority") == "important"
                and not item.get("reply")
                and not item.get("skip")
            ]
            self._json(route, {"items": copy.deepcopy(items)})
            return
        if path == "/api/standing":
            self._json(route, {"items": fixture["standing"]})
            return
        if path == "/api/advice":
            self._json(route, {"items": fixture["advice"]})
            return
        if path.startswith("/api/thread/"):
            thread_id = unquote(path[len("/api/thread/") :])
            conv = fixture["conversations"].get(thread_id)
            if conv is None:
                self._json(route, {"error": f"no fixture thread {thread_id}"}, 404)
                return
            self._json(route, conv)
            return
        if path == "/api/proactive":
            episode_id = (query.get("episode_id") or [""])[0]
            self._json(route, {"item": fixture["proactive"].get(episode_id)})
            return
        if path == "/api/personas":
            items = copy.deepcopy(fixture["personas"])
            active = next((item for item in items if item.get("active")), None)
            self._json(
                route,
                {
                    "items": items,
                    "active": active,
                    "sources": fixture["persona_sources"],
                },
            )
            return
        if path == "/api/log":
            self._json(route, {"lines": fixture["log_lines"]})
            return

        self._json(route, {"error": f"no fixture for {path}"}, 404)

    # ---------- agent routes ----------

    def _agent_route(self, route, parsed, query, request):
        path = parsed.path
        method = request.method
        self.agent_requests.append(
            {"method": method, "path": path, "query": {key: list(value) for key, value in query.items()}}
        )
        override_key = f"{method} {path}"
        if override_key in self.overrides or path in self.overrides:
            status, payload = self.overrides.get(override_key, self.overrides.get(path))
            self._json(route, payload, status)
            return
        agent = self.fixture["agent"]
        authorization = request.headers.get("authorization", "")
        if authorization != f"Bearer {agent['token']}":
            self._json(route, {"error": "unauthorized"}, 401)
            return
        media_match = re.match(r"^/api/agent/media/([a-f0-9]{24})$", path)
        if method == "GET" and media_match:
            tiny_png = base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
            )
            route.fulfill(status=200, content_type="image/png", body=tiny_png)
            return
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            try:
                body = json.loads(request.post_data or "{}") if method != "DELETE" else {}
            except ValueError:
                self._json(route, {"error": "bad json"}, 400)
                return
            self.agent_writes.append(
                {"method": method, "path": path, "body": copy.deepcopy(body)}
            )
        else:
            body = {}

        def now():
            return iso(_dt.datetime.now(_dt.timezone.utc))

        def next_id(kind):
            value = int(agent["next"].get(kind, 1))
            agent["next"][kind] = value + 1
            return value

        def first_query(name, default=""):
            values = query.get(name)
            return values[0] if values else default

        def conversations_list():
            if "conversations" not in agent:
                agent["conversations"] = [
                    {
                        "id": "webchat:main",
                        "title": "Main thread",
                        "channel": "webchat",
                        "pinned": True,
                        "archived": False,
                        "created_at": now(),
                        "updated_at": now(),
                        "last_message": (agent.get("messages") or [{}])[-1].get("text", ""),
                        "last_message_at": (agent.get("messages") or [{}])[-1].get("created_at"),
                        "last_role": (agent.get("messages") or [{}])[-1].get("role", ""),
                        "message_count": len(agent.get("messages") or []),
                        "pending_approvals": sum(
                            1 for item in agent.get("approvals", []) if item.get("status") == "pending"
                        ),
                        "active_run": None,
                    }
                ]
            return agent["conversations"]

        if method == "GET" and path == "/api/agent/conversations":
            include_archived = first_query("include_archived", "0").lower() in ("1", "true", "yes")
            items = [
                copy.deepcopy(item)
                for item in conversations_list()
                if include_archived or not item.get("archived")
            ]
            self._json(route, {"items": items})
            return

        if method == "POST" and path == "/api/agent/conversations":
            convs = conversations_list()
            if body.get("id"):
                conv = next((item for item in convs if item.get("id") == body.get("id")), None)
                if conv is None:
                    self._json(route, {"error": "conversation not found"}, 404)
                    return
                if "title" in body:
                    conv["title"] = str(body.get("title") or "").strip()[:120] or conv.get("title")
                if "pinned" in body:
                    if not isinstance(body.get("pinned"), bool):
                        self._json(route, {"error": "pinned must be true or false"}, 400)
                        return
                    conv["pinned"] = body["pinned"]
                if "archived" in body:
                    if not isinstance(body.get("archived"), bool):
                        self._json(route, {"error": "archived must be true or false"}, 400)
                        return
                    conv["archived"] = body["archived"]
                self._json(route, {"item": copy.deepcopy(conv)})
                return
            stamp = now()
            seq = next_id("conversation")
            item = {
                "id": f"webchat:s{seq}",
                "title": str(body.get("title") or "").strip()[:120] or "New session",
                "channel": str(body.get("channel") or "webchat"),
                "pinned": False,
                "archived": False,
                "created_at": stamp,
                "updated_at": stamp,
                "last_message": "",
                "last_message_at": None,
                "last_role": "",
                "message_count": 0,
                "pending_approvals": 0,
                "active_run": None,
            }
            convs.insert(0, item)
            self._json(route, {"item": copy.deepcopy(item)})
            return

        if method == "GET" and path == "/api/agent/projects":
            payload = agent.get("projects") or {
                "allowed_roots": ["/Users/aa103869/.dispatch/projects"],
                "projects": [],
            }
            self._json(route, copy.deepcopy(payload))
            return

        if method == "GET" and path == "/api/agent/tools":
            if "tools" in agent:
                items = agent["tools"]
            else:
                items = []
                for server in agent.get("mcp", []):
                    for tool in server.get("tools") or []:
                        items.append({
                            "name": f"mcp__{server['name']}__{tool['name']}",
                            "description": tool.get("description", ""),
                            "source": f"mcp:{server['name']}",
                            "server": server["name"],
                            "tool": tool["name"],
                            "risk": {"low": "R0", "medium": "R1", "high": "R2"}.get(tool.get("risk"), "R2"),
                            "enabled": bool(server.get("enabled", True) and tool.get("enabled", True)),
                        })
            self._json(route, {"items": copy.deepcopy(items)})
            return

        if method == "GET" and path == "/api/agent/audit":
            run_id = first_query("run_id", "")
            items = agent.get("audit", [])
            if run_id:
                items = [item for item in items if str(item.get("run_id")) == str(run_id)]
            self._json(route, {"items": copy.deepcopy(items[:50])})
            return

        match = re.match(r"^/api/agent/runs/(\d+)$", path)
        if method == "GET" and match:
            run_id = int(match.group(1))
            run = next((item for item in agent.get("runs", []) if int(item.get("id", 0)) == run_id), None)
            if run is None:
                self._json(route, {"error": "run not found"}, 404)
                return
            item = copy.deepcopy(run)
            item.setdefault("source_conversation_id", "webchat:main")
            item.setdefault("source_channel", "webchat")
            transcripts = agent.get("run_transcripts", {})
            if str(run_id) in transcripts:
                item["transcript"] = copy.deepcopy(transcripts[str(run_id)])
                item.setdefault("attempts", 1)
                item.setdefault("pending", {})
            else:
                item.setdefault("transcript", [
                    {"role": "user", "content": item.get("prompt", "")},
                ])
                item.setdefault("attempts", 1)
                item.setdefault("pending", {})
            self._json(route, {"item": item})
            return

        match = re.match(r"^/api/agent/jobs/(\d+)/merge$", path)
        if method == "POST" and match:
            job_id = int(match.group(1))
            job = next((item for item in agent.get("jobs", []) if int(item.get("id", 0)) == job_id), None)
            if job is None:
                self._json(route, {"error": "job not found"}, 404)
                return
            if job.get("status") != "done":
                self._json(route, {"error": f"job is {job.get('status')}, not done"}, 400)
                return
            result = job.setdefault("result", {})
            already = bool(result.get("merged"))
            result["merged"] = True
            result["merged_head"] = "merged-" + str(job_id)
            job["updated_at"] = now()
            self._json(route, {
                "ok": True,
                "merged": not already,
                "already_merged": already,
                "job": copy.deepcopy(job),
            })
            return

        if method == "GET" and path == "/api/agent/status":
            runs = agent["runs"]
            jobs = agent["jobs"]
            approvals = [item for item in agent["approvals"] if item.get("status") == "pending"]
            payload = {
                "ok": True,
                "name": agent["name"],
                "version": agent["version"],
                "paused": bool(agent["paused"]),
                "yolo": bool(agent.get("yolo", False)),
                "pid": agent["pid"],
                "started_at": agent["started_at"],
                "model": agent["model"],
                "session": agent["session"],
                "channels": copy.deepcopy(agent["channels"]),
                "counts": {
                    "runs_active": sum(1 for run in runs if run.get("status") in ("queued", "running")),
                    "runs_waiting_approval": sum(
                        1 for run in runs if run.get("status") == "waiting_approval"
                    ),
                    "approvals_pending": len(approvals),
                    "jobs_active": sum(1 for job in jobs if job.get("status") in ("queued", "running")),
                    "memories": len(agent["memory"]),
                    "reminders": len(agent["reminders"]),
                    "routines": len(agent["routines"]),
                    "mcp_servers": len(agent["mcp"]),
                },
                "identity": {"name": agent["name"]},
                "last_message_at": agent.get("last_message_at"),
            }
            self._json(route, payload)
            return

        if method == "GET" and path == "/api/agent/messages":
            conversation = first_query("conversation_id", "webchat:main")
            try:
                after = int(first_query("after", "0"))
            except ValueError:
                after = 0
            try:
                limit = int(first_query("limit", "100"))
            except ValueError:
                limit = 100
            items = [
                item
                for item in agent["messages"]
                if item.get("conversation_id") == conversation and int(item["id"]) > after
            ]
            items.sort(key=lambda item: int(item["id"]))
            self._json(route, {"items": copy.deepcopy(items[: max(1, min(limit, 500))])})
            return

        if method == "GET" and path == "/api/agent/approvals":
            status_filter = first_query("status", "")
            items = agent["approvals"]
            if status_filter:
                items = [item for item in items if item.get("status") == status_filter]
            self._json(route, {"items": copy.deepcopy(items)})
            return

        if method == "GET" and path == "/api/agent/runs":
            limit = int(first_query("limit", "20") or 20)
            self._json(route, {"items": copy.deepcopy(agent["runs"][:limit])})
            return

        if method == "GET" and path == "/api/agent/events":
            try:
                after = int(first_query("after", "0"))
            except ValueError:
                after = 0
            try:
                limit = int(first_query("limit", "100"))
            except ValueError:
                limit = 100
            items = [item for item in agent["events"] if int(item["id"]) > after]
            items.sort(key=lambda item: int(item["id"]))
            if first_query("tail", "0").lower() in ("1", "true", "yes") and after == 0:
                items = items[-max(1, min(limit, 500)):]
            else:
                items = items[: max(1, min(limit, 500))]
            self._json(route, {"items": copy.deepcopy(items)})
            return

        if method == "GET" and path == "/api/agent/memory":
            needle = first_query("q", "").strip().lower()
            try:
                limit = int(first_query("limit", "50"))
            except ValueError:
                limit = 50
            items = agent["memory"]
            if needle:
                items = [
                    item
                    for item in items
                    if needle
                    in " ".join(
                        str(item.get(field) or "")
                        for field in ("content", "scope", "source")
                    ).lower()
                ]
            self._json(route, {"items": copy.deepcopy(items[: max(1, min(limit, 200))])})
            return

        if method == "GET" and path == "/api/agent/reminders":
            self._json(route, {"items": copy.deepcopy(agent["reminders"])})
            return

        if method == "GET" and path == "/api/agent/jobs":
            limit = int(first_query("limit", "30") or 30)
            self._json(route, {"items": copy.deepcopy(agent["jobs"][:limit])})
            return

        if method == "GET" and path == "/api/agent/routines":
            self._json(route, {"items": copy.deepcopy(agent["routines"])})
            return

        if method == "GET" and path == "/api/agent/mcp":
            self._json(route, {"items": copy.deepcopy(agent["mcp"])})
            return

        if method == "GET" and path == "/api/agent/skills":
            self._json(route, {"items": copy.deepcopy(agent.get("skills", []))})
            return

        if method == "POST" and path == "/api/agent/message":
            text = str(body.get("text") or "").strip()
            raw_images = body.get("images")
            if raw_images is not None and not isinstance(raw_images, list):
                self._json(route, {"error": "images must be a list"}, 400)
                return
            run_id = next_id("run")
            message_id = next_id("message")
            attachments = []
            for index, item in enumerate(raw_images or []):
                if isinstance(item, str):
                    data_url, name = item, f"image-{index + 1}"
                elif isinstance(item, dict):
                    data_url = item.get("data_url") or item.get("url") or ""
                    name = str(item.get("name") or f"image-{index + 1}")
                else:
                    self._json(route, {"error": "bad image attachment"}, 400)
                    return
                if not str(data_url).startswith("data:image/"):
                    self._json(route, {"error": "bad image data"}, 400)
                    return
                ident = hashlib.sha256(f"{message_id}:{index}:{data_url[:80]}".encode()).hexdigest()[:24]
                attachments.append({
                    "id": ident,
                    "kind": "image",
                    "mime": "image/png",
                    "ext": "png",
                    "size": int(len(str(data_url)) * 0.75),
                    "name": name,
                    "file": f"{ident}.png",
                })
                agent.setdefault("media", {})[ident] = data_url
            if len(attachments) > 4:
                self._json(route, {"error": "at most 4 images per message"}, 400)
                return
            if not text and not attachments:
                self._json(route, {"error": "text or image is required"}, 400)
                return
            stamp = now()
            conversation = str(body.get("conversation_id") or "webchat:main")
            channel = str(body.get("channel") or "webchat")
            text = text or "[image attached]"
            message = {
                "id": message_id,
                "conversation_id": conversation,
                "role": "owner",
                "text": text,
                "created_at": stamp,
                "channel": channel,
                "run_id": run_id,
                "meta": {"attachments": attachments} if attachments else {},
            }
            agent["messages"].append(message)
            agent["runs"].insert(
                0,
                {
                    "id": run_id,
                    "status": "queued",
                    "prompt": text,
                    "created_at": stamp,
                    "started_at": None,
                    "finished_at": None,
                    "error": "",
                    "source_conversation_id": conversation,
                    "source_channel": channel,
                },
            )
            conv = next((item for item in conversations_list() if item.get("id") == conversation), None)
            if conv is not None:
                conv["updated_at"] = stamp
                conv["last_message"] = text
                conv["last_message_at"] = stamp
                conv["last_role"] = "owner"
                conv["message_count"] = int(conv.get("message_count") or 0) + 1
                conv["active_run"] = {
                    "id": run_id, "status": "queued", "prompt": text, "created_at": stamp,
                }
                if conversation != "webchat:main" and conv.get("title") in ("", "New session"):
                    conv["title"] = text[:72]
            event_id = next_id("event")
            agent["events"].append(
                {
                    "id": event_id,
                    "run_id": run_id,
                    "job_id": None,
                    "kind": "run_queued",
                    "text": f"Queued run #{run_id}.",
                    "data": {},
                    "created_at": stamp,
                }
            )
            agent["last_message_at"] = stamp
            self._json(
                route,
                {
                    "ok": True,
                    "message_id": message_id,
                    "run_id": run_id,
                    "approval_resolved": False,
                    "ignored": False,
                    "attachments": attachments,
                },
            )
            return

        if method == "POST" and path == "/api/agent/approvals/resolve":
            decision = body.get("decision")
            if decision not in ("approve", "deny"):
                self._json(route, {"error": "decision must be approve or deny"}, 400)
                return
            approval = None
            if body.get("id"):
                approval = next(
                    (item for item in agent["approvals"] if item.get("id") == body.get("id")),
                    None,
                )
            elif body.get("code"):
                approval = next(
                    (item for item in agent["approvals"] if item.get("code") == body.get("code")),
                    None,
                )
            if approval is None:
                self._json(route, {"error": "approval not found"}, 404)
                return
            if approval.get("status") != "pending":
                self._json(route, {"error": "approval already resolved"}, 409)
                return
            stamp = now()
            approval["status"] = "approved" if decision == "approve" else "denied"
            approval["resolved_at"] = stamp
            run_id = approval.get("run_id")
            if run_id is not None:
                run = next((item for item in agent.get("runs", []) if int(item.get("id", 0)) == int(run_id)), None)
                if run and run.get("status") in ("waiting_approval", "queued", "running"):
                    run["status"] = "done"
                    run["finished_at"] = stamp
                    run["error"] = ""
                if "conversations" in agent:
                    conv_id = (run or {}).get("source_conversation_id") or "webchat:main"
                    conv = next((item for item in agent["conversations"] if item.get("id") == conv_id), None)
                    if conv is not None:
                        conv["pending_approvals"] = sum(
                            1 for item in agent.get("approvals", []) if item.get("status") == "pending"
                        )
                        if conv.get("active_run") and int(conv["active_run"].get("id", 0)) == int(run_id):
                            conv["active_run"] = None
            event_id = next_id("event")
            agent["events"].append(
                {
                    "id": event_id,
                    "run_id": approval.get("run_id"),
                    "job_id": approval.get("job_id"),
                    "kind": "approval_resolved",
                    "text": f"{approval['status'].title()} {approval.get('code') or approval.get('id')}.",
                    "data": {"approval_id": approval.get("id"), "decision": decision},
                    "created_at": stamp,
                }
            )
            self._json(
                route,
                {
                    "ok": True,
                    "approval": copy.deepcopy(approval),
                    "run_id": approval.get("run_id"),
                },
            )
            return

        if method == "POST" and path == "/api/agent/stop":
            stamp = now()
            cancelled_runs = 0
            cancelled_jobs = 0
            for run in agent["runs"]:
                if run.get("status") in ("queued", "running", "waiting_approval"):
                    run["status"] = "cancelled"
                    run["finished_at"] = stamp
                    cancelled_runs += 1
            for job in agent["jobs"]:
                if job.get("status") in ("queued", "running"):
                    job["status"] = "cancelled"
                    job["updated_at"] = stamp
                    cancelled_jobs += 1
            self._json(
                route,
                {"ok": True, "cancelled_runs": cancelled_runs, "cancelled_jobs": cancelled_jobs},
            )
            return

        if method == "POST" and path == "/api/agent/pause":
            paused = body.get("paused")
            if not isinstance(paused, bool):
                self._json(route, {"error": "paused must be true or false"}, 400)
                return
            agent["paused"] = paused
            self._json(route, {"ok": True, "paused": paused})
            return

        if method == "POST" and path == "/api/agent/yolo":
            yolo = body.get("yolo")
            if not isinstance(yolo, bool):
                self._json(route, {"error": "yolo must be true or false"}, 400)
                return
            agent["yolo"] = yolo
            self._json(route, {"ok": True, "yolo": yolo, "changed": True, "auto_approved": 0})
            return

        if method == "POST" and path == "/api/agent/memory":
            content = str(body.get("content") or "").strip()
            if not content:
                self._json(route, {"error": "content required"}, 400)
                return
            stamp = now()
            item = {
                "id": next_id("memory"),
                "content": content,
                "scope": str(body.get("scope") or "global"),
                "source": str(body.get("source") or "webchat"),
                "created_at": stamp,
                "updated_at": stamp,
            }
            agent["memory"].append(item)
            self._json(route, {"item": copy.deepcopy(item)})
            return

        match = re.match(r"^/api/agent/memory/([^/]+)$", path)
        if method == "DELETE" and match:
            item_id = unquote(match.group(1))
            before = len(agent["memory"])
            agent["memory"] = [
                item for item in agent["memory"] if str(item.get("id")) != item_id
            ]
            if len(agent["memory"]) == before:
                self._json(route, {"error": "memory not found"}, 404)
                return
            self._json(route, {"ok": True})
            return

        if method == "POST" and path == "/api/agent/reminders":
            text = str(body.get("text") or "").strip()
            if not text:
                self._json(route, {"error": "text required"}, 400)
                return
            stamp = now()
            if body.get("due_at"):
                due_at = str(body["due_at"])
            elif body.get("delay_seconds") is not None:
                try:
                    delay = float(body["delay_seconds"])
                except (TypeError, ValueError):
                    delay = 0
                if delay <= 0:
                    self._json(route, {"error": "delay_seconds must be positive"}, 400)
                    return
                due_at = iso(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=delay))
            else:
                self._json(route, {"error": "due_at or delay_seconds required"}, 400)
                return
            item = {
                "id": next_id("reminder"),
                "text": text,
                "due_at": due_at,
                "status": "pending",
                "created_at": stamp,
                "fired_at": None,
            }
            agent["reminders"].append(item)
            self._json(route, {"item": copy.deepcopy(item)})
            return

        match = re.match(r"^/api/agent/reminders/([^/]+)$", path)
        if method == "DELETE" and match:
            item_id = unquote(match.group(1))
            item = next((row for row in agent["reminders"] if str(row.get("id")) == item_id), None)
            if item is None:
                self._json(route, {"error": "reminder not found"}, 404)
                return
            if item.get("status") == "pending":
                item["status"] = "cancelled"
            self._json(route, {"ok": True})
            return

        match = re.match(r"^/api/agent/jobs/([^/]+)/cancel$", path)
        if method == "POST" and match:
            job_id = unquote(match.group(1))
            job = next((row for row in agent["jobs"] if str(row.get("id")) == job_id), None)
            if job is None:
                self._json(route, {"error": "job not found"}, 404)
                return
            if job.get("status") in ("queued", "running"):
                job["status"] = "cancelled"
                job["updated_at"] = now()
            self._json(route, {"ok": True, "job": copy.deepcopy(job)})
            return

        if method == "POST" and path == "/api/agent/routines":
            name = str(body.get("name") or "").strip()
            prompt = str(body.get("prompt") or "").strip()
            schedule = str(body.get("schedule") or "").strip()
            if not name or not prompt or not schedule:
                self._json(route, {"error": "name, prompt, and schedule required"}, 400)
                return
            existing = next((row for row in agent["routines"] if row.get("name") == name), None)
            if existing is not None:
                existing["prompt"] = prompt
                existing["schedule"] = schedule
                if "enabled" in body:
                    existing["enabled"] = bool(body.get("enabled"))
                self._json(route, {"item": copy.deepcopy(existing)})
                return
            stamp = now()
            item = {
                "id": next_id("routine"),
                "name": name,
                "prompt": prompt,
                "schedule": schedule,
                "enabled": bool(body.get("enabled", True)),
                "last_run_at": None,
                "next_run_at": iso(_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(days=1)),
                "created_at": stamp,
            }
            agent["routines"].append(item)
            self._json(route, {"item": copy.deepcopy(item)})
            return

        match = re.match(r"^/api/agent/routines/([^/]+)/run$", path)
        if method == "POST" and match:
            routine_id = unquote(match.group(1))
            routine = next(
                (row for row in agent["routines"] if str(row.get("id")) == routine_id), None
            )
            if routine is None:
                self._json(route, {"error": "routine not found"}, 404)
                return
            stamp = now()
            run_id = next_id("run")
            agent["runs"].insert(
                0,
                {
                    "id": run_id,
                    "status": "queued",
                    "prompt": routine.get("prompt") or routine.get("name") or "",
                    "created_at": stamp,
                    "started_at": None,
                    "finished_at": None,
                    "error": "",
                },
            )
            routine["last_run_at"] = stamp
            event_id = next_id("event")
            agent["events"].append(
                {
                    "id": event_id,
                    "run_id": run_id,
                    "job_id": None,
                    "kind": "routine_queued",
                    "text": f"Routine {routine.get('name')} queued run #{run_id}.",
                    "data": {"routine_id": routine.get("id")},
                    "created_at": stamp,
                }
            )
            self._json(route, {"ok": True, "run_id": run_id})
            return

        match = re.match(r"^/api/agent/routines/([^/]+)$", path)
        if method == "DELETE" and match:
            routine_id = unquote(match.group(1))
            before = len(agent["routines"])
            agent["routines"] = [
                row for row in agent["routines"] if str(row.get("id")) != routine_id
            ]
            if len(agent["routines"]) == before:
                self._json(route, {"error": "routine not found"}, 404)
                return
            self._json(route, {"ok": True})
            return

        if method == "POST" and path == "/api/agent/mcp":
            name = str(body.get("name") or "").strip()
            transport = str(body.get("transport") or "stdio").strip().lower()
            if not name:
                self._json(route, {"error": "name required"}, 400)
                return
            if transport not in ("stdio", "http"):
                self._json(route, {"error": "transport must be stdio or http"}, 400)
                return
            if transport == "stdio" and not str(body.get("command") or "").strip():
                self._json(route, {"error": "command required for stdio"}, 400)
                return
            if transport == "http" and not str(body.get("url") or "").strip():
                self._json(route, {"error": "url required for http"}, 400)
                return
            existing = next((row for row in agent["mcp"] if row.get("name") == name), None)
            if existing is None:
                slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "tool"
                existing = {
                    "name": name,
                    "transport": transport,
                    "enabled": bool(body.get("enabled", True)),
                    "status": "ok",
                    "error": "",
                    "tools": [
                        {
                            "name": f"{slug}_tool",
                            "description": f"Run {name} through MCP.",
                            "risk": "low",
                            "enabled": True,
                        }
                    ],
                }
                agent["mcp"].append(existing)
            else:
                existing["transport"] = transport
                if "enabled" in body:
                    existing["enabled"] = bool(body.get("enabled"))
                existing["status"] = "ok"
                existing["error"] = ""
            if transport == "stdio":
                existing["command"] = str(body.get("command") or "").strip()
                existing["args"] = [str(arg) for arg in (body.get("args") or [])]
                existing["env"] = copy.deepcopy(body.get("env") or {})
            else:
                existing["url"] = str(body.get("url") or "").strip()
            if "tools" in agent:
                for tool in existing.get("tools") or []:
                    full = f"mcp__{name}__{tool['name']}"
                    if not any(entry.get("name") == full for entry in agent["tools"]):
                        agent["tools"].append({
                            "name": full,
                            "description": tool.get("description", ""),
                            "source": f"mcp:{name}",
                            "server": name,
                            "tool": tool["name"],
                            "risk": {"low": "R0", "medium": "R1", "high": "R2"}.get(tool.get("risk"), "R2"),
                            "enabled": bool(tool.get("enabled", True)),
                        })
            self._json(route, {"item": copy.deepcopy(existing)})
            return

        match = re.match(r"^/api/agent/mcp/([^/]+)/refresh$", path)
        if method == "POST" and match:
            name = unquote(match.group(1))
            server = next((row for row in agent["mcp"] if row.get("name") == name), None)
            if server is None:
                self._json(route, {"error": "mcp server not found"}, 404)
                return
            server["status"] = "ok"
            server["error"] = ""
            self._json(route, {"item": copy.deepcopy(server)})
            return

        match = re.match(r"^/api/agent/mcp/([^/]+)/tools/([^/]+)$", path)
        if method == "POST" and match:
            name = unquote(match.group(1))
            tool_name = unquote(match.group(2))
            if not isinstance(body.get("enabled"), bool):
                self._json(route, {"error": "enabled must be true or false"}, 400)
                return
            server = next((row for row in agent["mcp"] if row.get("name") == name), None)
            if server is None:
                self._json(route, {"error": "mcp server not found"}, 404)
                return
            tool = next((row for row in server.get("tools") or [] if row.get("name") == tool_name), None)
            if tool is None:
                self._json(route, {"error": "mcp tool not found"}, 404)
                return
            tool["enabled"] = body["enabled"]
            for entry in agent.get("tools", []):
                if entry.get("server") == name and entry.get("tool") == tool_name:
                    entry["enabled"] = body["enabled"]
            self._json(route, {"item": copy.deepcopy(server)})
            return

        match = re.match(r"^/api/agent/mcp/([^/]+)$", path)
        if method == "DELETE" and match:
            name = unquote(match.group(1))
            before = len(agent["mcp"])
            agent["mcp"] = [row for row in agent["mcp"] if row.get("name") != name]
            if len(agent["mcp"]) == before:
                self._json(route, {"error": "mcp server not found"}, 404)
                return
            if "tools" in agent:
                agent["tools"] = [row for row in agent["tools"] if row.get("server") != name]
            self._json(route, {"ok": True})
            return

        self._json(route, {"error": f"no agent fixture for {method} {path}"}, 404)

    # ---------- navigation ----------

    def goto(self, path="/", wait_ready=True):
        if path.startswith("http"):
            url = path
        else:
            if self.entry and self.entry != "/":
                if path == "/":
                    path = self.entry
                elif path.startswith("/?"):
                    path = self.entry + "?" + path[2:]
            url = self.base_url + path
        try:
            self.page.goto(url, wait_until="domcontentloaded")
        except PlaywrightError as exc:
            raise AssertionError(f"navigation to {url} failed: {exc}") from exc
        if wait_ready:
            self.wait_ready()

    def reload(self, wait_ready=True):
        self.page.reload(wait_until="domcontentloaded")
        if wait_ready:
            self.wait_ready()

    def wait_ready(self, timeout=7000):
        if self.entry == "/":
            try:
                self.page.wait_for_function(
                    """() => {
                      const boot = document.querySelector('#boot-screen');
                      if (boot && !boot.hidden) return false;
                      const auth = document.querySelector('#auth-screen');
                      if (auth && !auth.hidden) return true;
                      const shell = document.querySelector('#app-shell');
                      const state = document.querySelector('#agent-state-text');
                      return Boolean(shell && !shell.hidden && state && state.textContent !== 'connecting');
                    }""",
                    timeout=timeout,
                )
            except PlaywrightTimeoutError as exc:
                raise AssertionError("agent harness never finished booting") from exc
            return
        try:
            self.page.wait_for_function(
                """() => {
                  const state = document.querySelector('#state-text');
                  const lanes = document.querySelectorAll('#lane-list .lane');
                  const error = document.querySelector('#error');
                  return (state && state.textContent !== 'connecting' && lanes.length > 0)
                      || (error && !error.hidden);
                }""",
                timeout=timeout,
            )
        except PlaywrightTimeoutError as exc:
            raise AssertionError(
                "dashboard never finished booting (state-text stayed 'connecting' "
                "and #error stayed hidden)"
            ) from exc

    def wait_view(self, view, timeout=7000):
        selector = {
            "board": "#board",
            "lanes": "#lane-settings",
            "personas": "#persona-settings",
        }[view]
        try:
            self.page.wait_for_function(
                """(selector) => {
                  const node = document.querySelector(selector);
                  return node && !node.hidden && getComputedStyle(node).display !== 'none';
                }""",
                arg=selector,
                timeout=timeout,
            )
        except PlaywrightTimeoutError as exc:
            raise AssertionError(f"view {view!r} never became visible ({selector})") from exc

    def wait_thread(self, thread_id=None, timeout=7000):
        try:
            self.page.wait_for_function(
                """(threadId) => {
                  const conv = document.querySelector('#conversation');
                  const title = document.querySelector('#conv-title');
                  if (!conv || conv.hidden) return false;
                  if (!title || title.textContent === 'Thread' || title.textContent === '') return false;
                  const loading = document.querySelector('#conv-body .empty');
                  if (loading && /Loading thread/.test(loading.textContent)) return false;
                  if (threadId) {
                    return location.search.includes('thread=' + threadId);
                  }
                  return true;
                }""",
                arg=thread_id,
                timeout=timeout,
            )
        except PlaywrightTimeoutError as exc:
            raise AssertionError(f"conversation {thread_id or ''} never opened") from exc

    # ---------- results ----------

    def url(self):
        return self.page.url

    def query(self):
        return parse_qs(urlparse(self.page.url).query)

    def finish(self):
        """Wait a beat, then report every runtime problem the page produced."""
        try:
            self.page.wait_for_timeout(120)
        except PlaywrightError:
            pass
        problems = []
        for message in self.page_errors:
            problems.append(f"page error: {message}")
        for message in self.console_errors:
            if any(pattern.search(message) for pattern in self.allow_console):
                continue
            problems.append(f"console error: {message}")
        for entry in self.failed_requests:
            problems.append(f"failed request: {entry}")
        for entry in self.bad_responses:
            problems.append(f"HTTP error response: {entry}")
        for entry in self.posts:
            problems.append(
                "mutation attempted: {method} {path} body={body}".format(**entry)
            )
        if problems:
            raise AssertionError("runtime was not clean:\n  " + "\n  ".join(problems))

    def close(self):
        try:
            self.context.close()
        except PlaywrightError:
            pass


__all__ = ["Dashboard", "build_fixture"]
