"""Built-in tools exposed to the Dispatch coordinator."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request

from . import coding, config, db, mcp_registry, web
from .tools_schema import tool_spec
from .util import parse_when


class ToolError(RuntimeError):
    pass


def dispatch_request(method, path, body=None, timeout=45):
    url = config.dispatch_url() + path
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")
            parsed = json.loads(detail)
            detail = parsed.get("error", detail)
        except Exception:  # noqa: BLE001
            pass
        raise ToolError(f"dispatch {exc.code}: {str(detail)[:300]}") from exc
    except urllib.error.URLError as exc:
        raise ToolError(f"dispatch dashboard unreachable at {config.dispatch_url()}: {exc.reason}") from exc


def _trim_thread(item):
    return {
        "thread_id": item.get("thread_id"),
        "name": item.get("name"),
        "lane": item.get("lane"),
        "paused": bool(item.get("paused")),
        "ai": bool(item.get("ai")),
        "hyper": bool(item.get("hyper")),
        "current": bool(item.get("current")),
        "last_text": (item.get("last_text") or "")[:200],
        "last_ts": item.get("last_ts"),
        "last_author": item.get("last_author"),
        "presence": item.get("presence"),
    }


# ---- specs -----------------------------------------------------------------

BUILTIN_SPECS = [
    tool_spec("dispatch_status", "Read the DM harness live state: running, paused, lanes, last poll.",
              {}, []),
    tool_spec("dispatch_threads", "List current DM conversations with thread_id, lane, pause state, last text, and Discord presence.",
              {}, []),
    tool_spec("dispatch_presence", "Read Discord friend presence: online, idle, dnd, or offline, plus activities and last update. Optional recipient filters by name, username, lane, or thread_id.",
              {"recipient": {"type": "string"}}, []),
    tool_spec("web_search", "Search the live web for current information. Returns titles, URLs, and snippets.",
              {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    tool_spec("web_fetch", "Fetch a public web page and return its title and readable text.",
              {"url": {"type": "string"}}, ["url"]),
    tool_spec("dispatch_conversation", "Read recent messages in one DM thread.",
              {"thread_id": {"type": "string"}, "limit": {"type": "integer"}},
              ["thread_id"]),
    tool_spec("dispatch_needs", "List held messages that need Ahsan's attention.", {}, []),
    tool_spec("dispatch_lanes", "List lanes and which ones are armed for auto-replies.", {}, []),
    tool_spec("dispatch_goals", "List standing lane goals.", {}, []),
    tool_spec("dispatch_advice", "List persistent goal advice notes.", {}, []),
    tool_spec("dispatch_log", "Read the recent harness log tail.", {"lines": {"type": "integer"}}, []),
    tool_spec("dispatch_outbound_list", "List recent approved outbound messages and their delivery status.",
              {"limit": {"type": "integer"}}, []),
    tool_spec("dispatch_send_dm", "Queue a Discord DM from Ahsan to a contact. Requires owner approval; the harness sends it through the normal guards. Use thread_id or recipient.",
              {"thread_id": {"type": "string"}, "recipient": {"type": "string"}, "text": {"type": "string"}},
              ["text"]),
    tool_spec("dispatch_set_goal", "Set a standing goal on a DM thread and queue its opener. Requires approval.",
              {"thread_id": {"type": "string"}, "goal": {"type": "string"}},
              ["thread_id", "goal"]),
    tool_spec("dispatch_complete_goal", "Mark a standing goal done or clear it. Requires approval.",
              {"thread_id": {"type": "string"}}, ["thread_id"]),
    tool_spec("dispatch_set_chat_ai", "Turn AI takeover on or off for one DM thread. Requires approval.",
              {"thread_id": {"type": "string"}, "ai": {"type": "boolean"}}, ["thread_id", "ai"]),
    tool_spec("dispatch_set_chat_paused", "Pause or resume AI in one DM thread. Requires approval.",
              {"thread_id": {"type": "string"}, "paused": {"type": "boolean"}}, ["thread_id", "paused"]),
    tool_spec("dispatch_set_hyper", "Start or stop hyper mode on one DM thread. Requires approval.",
              {"thread_id": {"type": "string"}, "enabled": {"type": "boolean"}, "max_turns": {"type": "integer"}},
              ["thread_id", "enabled"]),
    tool_spec("dispatch_add_advice", "Save a persistent advice note for a lane or thread. Requires approval.",
              {"text": {"type": "string"}, "lane": {"type": "string"}, "thread_id": {"type": "string"}}, ["text"]),
    tool_spec("dispatch_delete_advice", "Delete a persistent advice note by id. Requires approval.",
              {"id": {"type": "integer"}}, ["id"]),
    tool_spec("dispatch_clear_pauses", "Clear per-thread pauses, optionally for one lane. Requires approval.",
              {"lane": {"type": "string"}}, []),
    tool_spec("dispatch_mark_handled", "Mark a held message handled by message_id. Requires approval.",
              {"message_id": {"type": "string"}}, ["message_id"]),
    tool_spec("remember", "Save a durable fact or preference about Ahsan.",
              {"content": {"type": "string"}, "scope": {"type": "string"}}, ["content"]),
    tool_spec("search_memory", "Search durable memories.",
              {"query": {"type": "string"}, "limit": {"type": "integer"}}, []),
    tool_spec("forget_memory", "Delete a memory by id.", {"id": {"type": "integer"}}, ["id"]),
    tool_spec("add_reminder", "Create a one-shot reminder. Give due_at (ISO or 'in 10m') or delay_seconds.",
              {"text": {"type": "string"}, "due_at": {"type": "string"}, "delay_seconds": {"type": "number"}},
              ["text"]),
    tool_spec("list_reminders", "List reminders.", {}, []),
    tool_spec("cancel_reminder", "Cancel a pending reminder by id.", {"id": {"type": "integer"}}, ["id"]),
    tool_spec("list_jobs", "List background jobs and statuses.", {"limit": {"type": "integer"}}, []),
    tool_spec("list_mcp", "List configured MCP servers and their tools.", {}, []),
    tool_spec("list_projects", "List allowed project roots and git repositories.", {}, []),
    tool_spec("coding_start", "Start a background coding job in an isolated git worktree for an allowed repo. Returns a job id immediately.",
              {"repo_path": {"type": "string"}, "instruction": {"type": "string"},
               "allowed_paths": {"type": "array", "items": {"type": "string"}}},
              ["repo_path", "instruction"]),
    tool_spec("coding_status", "Read a coding job status and result.", {"job_id": {"type": "integer"}}, ["job_id"]),
    tool_spec("coding_diff", "Read the diff and changed files for a finished coding job.", {"job_id": {"type": "integer"}}, ["job_id"]),
    tool_spec("coding_cancel", "Cancel a queued or running coding job.", {"job_id": {"type": "integer"}}, ["job_id"]),
    tool_spec("coding_merge", "Merge a finished coding job branch into its repo. Requires approval.",
              {"job_id": {"type": "integer"}}, ["job_id"]),
    tool_spec("tool_search", "Search available tools (built-in and MCP) by name or description.",
              {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
]

BUILTIN_NAMES = {spec["name"] for spec in BUILTIN_SPECS}


def tool_specs():
    return list(BUILTIN_SPECS) + mcp_registry.tool_specs()


def openai_tools():
    from .tools_schema import openai_tool
    return [openai_tool(spec) for spec in tool_specs()]


def tool_search_specs(query, limit=8):
    words = [w for w in (query or "").lower().split() if w]
    scored = []
    for spec in tool_specs():
        haystack = f"{spec['name']} {spec.get('description') or ''}".lower()
        score = sum(2 if word in spec["name"].lower() else 1 for word in words if word in haystack)
        if not words or score:
            scored.append((score, spec))
    scored.sort(key=lambda item: (-item[0], item[1]["name"]))
    return [
        {
            "name": spec["name"],
            "description": spec.get("description") or "",
            "parameters": spec.get("parameters") or {},
        }
        for _, spec in scored[: max(1, min(int(limit or 8), 20))]
    ]


# ---- argument normalization ------------------------------------------------

def _resolve_thread(args):
    threads = dispatch_request("GET", "/api/threads").get("items") or []
    thread_id = str(args.get("thread_id") or "").strip()
    recipient = str(args.get("recipient") or "").strip()
    match = None
    if thread_id:
        match = next((item for item in threads if item.get("thread_id") == thread_id), None)
        if not match:
            raise ToolError(f"unknown thread_id: {thread_id}")
    elif recipient:
        target = recipient.lower().lstrip("@")
        exact = [item for item in threads if (item.get("name") or "").lower() == target]
        if not exact:
            exact = [item for item in threads if (item.get("lane") or "").lower() == target]
        if not exact:
            exact = [item for item in threads if target in (item.get("name") or "").lower()]
        if not exact:
            raise ToolError(f"no Dispatch thread matches recipient: {recipient}")
        match = exact[0]
    else:
        raise ToolError("thread_id or recipient is required")
    return match


def normalize_args(name, args):
    args = dict(args or {})
    if name == "dispatch_send_dm":
        text = str(args.get("text") or "").strip()
        if not text:
            raise ToolError("text is required")
        if len(text) > 2000:
            raise ToolError("text is too long (2000 chars max)")
        thread = _resolve_thread(args)
        lane = (thread.get("lane") or "").lower()
        name_l = (thread.get("name") or "").lower()
        if name_l in config.hard_deny_lanes() or lane in config.hard_deny_lanes():
            raise ToolError(f"lane {thread.get('name') or lane} is hard-denied for agent sends")
        return {
            "thread_id": thread["thread_id"],
            "thread_name": thread.get("name") or thread["thread_id"],
            "recipient": thread.get("name") or "",
            "lane": lane,
            "text": text,
            "_thread_paused": bool(thread.get("paused")),
        }
    if name == "web_search":
        query = str(args.get("query") or "").strip()
        if not query:
            raise ToolError("query is required")
        args["query"] = query
    if name == "web_fetch":
        url = str(args.get("url") or "").strip()
        if not url:
            raise ToolError("url is required")
        args["url"] = url
    if name == "dispatch_presence":
        recipient = str(args.get("recipient") or "").strip()
        if recipient:
            args["recipient"] = recipient
    if name == "coding_start":
        args["repo_path"] = str(args.get("repo_path") or "").strip()
        args["instruction"] = str(args.get("instruction") or "").strip()
        if not args["repo_path"] or not args["instruction"]:
            raise ToolError("repo_path and instruction are required")
    if name == "add_reminder":
        due = parse_when(args.get("due_at"), args.get("delay_seconds"))
        if not due:
            raise ToolError("due_at or delay_seconds is required")
        args["_due_iso"] = due.isoformat()
    return args


# ---- execution -------------------------------------------------------------

def execute_tool(name, args, ctx=None):
    ctx = ctx or {}
    from .tools_schema import openai_tool  # noqa: F401
    if name.startswith("mcp__"):
        return mcp_registry.call_tool(name, args, timeout=float(ctx.get("tool_timeout", 60)))
    if name == "web_search":
        try:
            return web.search(str(args.get("query") or ""), args.get("limit") or 5)
        except web.WebError as exc:
            raise ToolError(str(exc)) from exc
    if name == "web_fetch":
        try:
            return web.fetch(str(args.get("url") or ""))
        except web.WebError as exc:
            raise ToolError(str(exc)) from exc
    if name == "dispatch_status":
        return dispatch_request("GET", "/api/status")
    if name == "dispatch_threads":
        items = dispatch_request("GET", "/api/threads").get("items") or []
        return {"items": [_trim_thread(item) for item in items[:20]]}
    if name == "dispatch_presence":
        data = dispatch_request("GET", "/api/presence")
        items = data.get("items") or []
        recipient = str(args.get("recipient") or "").strip().lower().lstrip("@")
        if recipient:
            def matches(item):
                haystack = " ".join(str(item.get(key) or "") for key in (
                    "name", "global_name", "username", "nickname", "thread_id", "id",
                )).lower()
                return recipient in haystack
            filtered = [item for item in items if matches(item)]
            if not filtered:
                try:
                    threads = dispatch_request("GET", "/api/threads").get("items") or []
                except ToolError:
                    threads = []
                wanted = {
                    thread.get("thread_id")
                    for thread in threads
                    if any(
                        recipient in str(thread.get(key) or "").lower()
                        for key in ("name", "lane", "thread_id")
                    )
                }
                filtered = [item for item in items if item.get("thread_id") in wanted]
            items = filtered
        return {
            "ok": bool(data.get("ok")),
            "status": data.get("status") or "unavailable",
            "source": data.get("source") or "",
            "error": data.get("error") or "",
            "updated_at": data.get("updated_at"),
            "stale": bool(data.get("stale")),
            "counts": data.get("counts") or {},
            "items": items[:100],
        }
    if name == "dispatch_conversation":
        thread_id = str(args.get("thread_id") or "").strip()
        data = dispatch_request("GET", f"/api/thread/{urllib.parse.quote(thread_id, safe='')}")
        messages = data.get("messages") or []
        limit = max(1, min(int(args.get("limit") or 30), 80))
        trimmed = []
        for item in messages[-limit:]:
            trimmed.append({
                "who": item.get("who"),
                "author": item.get("author"),
                "text": (item.get("text") or "")[:2000],
                "ts": item.get("ts"),
                "reply": item.get("reply"),
                "skip": item.get("skip"),
            })
        return {"thread_id": thread_id, "name": data.get("name"), "paused": data.get("paused"),
                "ai": data.get("ai"), "messages": trimmed}
    if name == "dispatch_needs":
        return dispatch_request("GET", "/api/needs")
    if name == "dispatch_lanes":
        return dispatch_request("GET", "/api/lanes")
    if name == "dispatch_goals":
        return dispatch_request("GET", "/api/standing")
    if name == "dispatch_advice":
        return dispatch_request("GET", "/api/advice")
    if name == "dispatch_log":
        lines = max(1, min(int(args.get("lines") or 40), 120))
        return dispatch_request("GET", f"/api/log?lines={lines}")
    if name == "dispatch_outbound_list":
        limit = max(1, min(int(args.get("limit") or 10), 50))
        return dispatch_request("GET", f"/api/outbound?limit={limit}")
    if name == "dispatch_send_dm":
        approval_id = str(ctx.get("approval_id") or "").strip()
        if not approval_id:
            raise ToolError("approved outbound send requires an approval id")
        body = {
            "thread_id": args["thread_id"],
            "thread_name": args.get("thread_name") or "",
            "message": args.get("text"),
            "approval_id": approval_id,
            "force": True,
            "idempotency_key": f"approval:{approval_id}",
        }
        result = dispatch_request("POST", "/api/outbound", body)
        return result.get("item") or result
    if name == "dispatch_set_goal":
        body = {
            "thread_id": str(args.get("thread_id") or ""),
            "goal": str(args.get("goal") or ""),
            "mode": "watch",
            "queue": True,
            "force": False,
        }
        if not body["thread_id"] or not body["goal"]:
            raise ToolError("thread_id and goal are required")
        return dispatch_request("POST", "/api/proactive/plan", body)
    if name == "dispatch_complete_goal":
        return dispatch_request("POST", "/api/standing", {"thread_id": str(args.get("thread_id") or ""), "done": True})
    if name == "dispatch_set_chat_ai":
        return dispatch_request("POST", "/api/thread", {"thread_id": str(args.get("thread_id") or ""), "ai": bool(args.get("ai"))})
    if name == "dispatch_set_chat_paused":
        return dispatch_request("POST", "/api/thread", {"thread_id": str(args.get("thread_id") or ""), "paused": bool(args.get("paused"))})
    if name == "dispatch_set_hyper":
        body = {"thread_id": str(args.get("thread_id") or ""), "enabled": bool(args.get("enabled"))}
        if args.get("max_turns"):
            body["max_turns"] = int(args["max_turns"])
        return dispatch_request("POST", "/api/hyper", body)
    if name == "dispatch_add_advice":
        return dispatch_request("POST", "/api/advice", {
            "text": str(args.get("text") or ""),
            "lane": str(args.get("lane") or ""),
            "thread_id": str(args.get("thread_id") or ""),
            "source": "agent",
        })
    if name == "dispatch_delete_advice":
        return dispatch_request("POST", "/api/advice/delete", {"id": int(args.get("id"))})
    if name == "dispatch_clear_pauses":
        return dispatch_request("POST", "/api/threads/resume", {"lane": str(args.get("lane") or "")})
    if name == "dispatch_mark_handled":
        return dispatch_request("POST", "/api/needs/handled", {"message_id": str(args.get("message_id") or "")})
    if name == "remember":
        content = str(args.get("content") or "").strip()
        if not content:
            raise ToolError("content is required")
        return {"item": db.add_memory(content, scope=str(args.get("scope") or "owner"), source=f"agent:run:{ctx.get('run_id') or 0}")}
    if name == "search_memory":
        return {"items": db.list_memories(query=str(args.get("query") or ""), limit=int(args.get("limit") or 20))}
    if name == "forget_memory":
        return {"ok": db.delete_memory(int(args.get("id")))}
    if name == "add_reminder":
        due = args.get("_due_iso") or parse_when(args.get("due_at"), args.get("delay_seconds"))
        if not due:
            raise ToolError("due_at or delay_seconds is required")
        item = db.add_reminder(str(args.get("text") or ""), due)
        return {"item": item}
    if name == "list_reminders":
        return {"items": db.list_reminders(limit=int(args.get("limit") or 50))}
    if name == "cancel_reminder":
        ok = db.cancel_reminder(int(args.get("id")))
        return {"ok": ok}
    if name == "list_jobs":
        return {"items": db.list_jobs(limit=int(args.get("limit") or 30))}
    if name == "list_mcp":
        return {"items": db.list_mcp_servers()}
    if name == "list_projects":
        return coding.list_projects()
    if name == "coding_start":
        job = coding.start_job(
            ctx.get("run_id"),
            args.get("repo_path"),
            args.get("instruction"),
            args.get("allowed_paths") or [],
        )
        return {"job": job}
    if name == "coding_status":
        job = db.get_job(int(args.get("job_id")))
        if not job:
            raise ToolError("job not found")
        return {"job": job}
    if name == "coding_diff":
        job = db.get_job(int(args.get("job_id")))
        if not job:
            raise ToolError("job not found")
        result = job.get("result") or {}
        return {
            "job_id": job["id"],
            "status": job["status"],
            "changed_files": result.get("changed_files") or [],
            "diff_stat": result.get("diff_stat") or "",
            "diff": result.get("diff") or "",
        }
    if name == "coding_cancel":
        job = coding.cancel_job(int(args.get("job_id")))
        if not job:
            raise ToolError("job not found")
        return {"job": job}
    if name == "coding_merge":
        return coding.merge_job(int(args.get("job_id")))
    if name == "tool_search":
        return {"tools": tool_search_specs(str(args.get("query") or ""), args.get("limit") or 8)}
    raise ToolError(f"unknown tool: {name}")


def mcp_tool_names():
    return [spec["name"] for spec in mcp_registry.tool_specs()]
