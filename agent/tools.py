"""Built-in tools exposed to the TemuBot coordinator."""

from __future__ import annotations

import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from . import browser, channels, coding, config, db, mcp_registry, media, news, screenshots, shell, web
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


def _request_poll(timeout=20):
    """Ask the DM harness for an immediate poll and wait until it completes."""
    try:
        return dispatch_request(
            "POST", "/api/poll", {"wait": True, "timeout": timeout}, timeout=timeout + 5
        )
    except ToolError:
        return {"ok": False, "polled": False}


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
    tool_spec("news_search", "Search live news headlines and links through Google News RSS. Use for current events, breaking news, or what happened today. Optional query; empty returns top stories.",
              {"query": {"type": "string"}, "limit": {"type": "integer"}}, []),
    tool_spec("web_search", "Search the live web for current information. Returns titles, URLs, and snippets.",
              {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
    tool_spec("web_fetch", "Fetch a public web page and return its title and readable text.",
              {"url": {"type": "string"}}, ["url"]),
    tool_spec("dispatch_conversation", "Read recent messages in one DM thread, including attachment metadata and recent cached images so you can see them.",
              {"thread_id": {"type": "string"}, "limit": {"type": "integer"}},
              ["thread_id"]),
    tool_spec("dispatch_media", "Download a cached Discord attachment from a conversation message so you can view it. Pass the media local URL returned by dispatch_conversation.",
              {"url": {"type": "string"}}, ["url"]),
    tool_spec("browser_task", "Run a multi-step interactive browser task in headless Chrome with saved login state: open a url, click, fill, type, press keys, scroll, and wait, then return the final page text and a screenshot. Use for websites with no API, form filling, and logged-in tools. Requires approval.", {"url": {"type": "string"}, "steps": {"type": "array", "items": {"type": "object"}}}, ["steps"]),
    tool_spec("take_screenshot", "Open a public web page in headless Chrome and capture a screenshot as a stored image attachment you can inspect and send. Requires a url; set full_page=true for the whole page. No system screen recording permission is needed.",
              {"url": {"type": "string"}, "full_page": {"type": "boolean"}}, ["url"]),
    tool_spec("telegram_send_photo", "Send a stored PNG or JPEG image (for example a media_id from take_screenshot, dispatch_media, or dispatch_conversation) to an owner Telegram chat with an optional caption. Requires owner approval. Defaults to the current Telegram chat, or the owner's Telegram chat when the request came from WebChat.",
              {"media_id": {"type": "string"}, "caption": {"type": "string"}, "chat_id": {"type": "string"}},
              ["media_id"]),
    tool_spec("set_model", "Switch the main chat model for this and later turns, for example when the owner asks to use DeepSeek 4.1 Flash. Aliases: deepseek (deepseek-v4.1-flash), muse (muse-ember-1.1), or any bare model slug. Set reset=true to clear the override back to the configured default.", {"model": {"type": "string"}, "reset": {"type": "boolean"}}, []),
    tool_spec("chat_send_image", "Send a stored PNG, JPEG, GIF, or WebP image (for example a media_id from take_screenshot, dispatch_media, or dispatch_conversation) into the owner's WebChat dashboard chat with an optional caption, rendered inline in the chat UI. Defaults to the current WebChat conversation, or the owner's WebChat chat when the request came from another channel.",
              {"media_id": {"type": "string"}, "caption": {"type": "string"}},
              ["media_id"]),
    tool_spec("dispatch_needs", "List held messages that need Ahsan's attention.", {}, []),
    tool_spec("dispatch_lanes", "List lanes and which ones are armed for auto-replies.", {}, []),
    tool_spec("dispatch_goals", "List standing lane goals.", {}, []),
    tool_spec("dispatch_advice", "List persistent goal advice notes.", {}, []),
    tool_spec("dispatch_log", "Read the recent harness log tail.", {"lines": {"type": "integer"}}, []),
    tool_spec("dispatch_outbound_list", "List recent approved outbound messages and their delivery status.",
              {"limit": {"type": "integer"}}, []),
    tool_spec("dispatch_send_dm", "Queue a Discord DM from Ahsan to a contact. Requires owner approval; once approved the harness sends it automatically. A queued result is already approved, so never ask for another yes. Use thread_id or recipient.",
              {"thread_id": {"type": "string"}, "recipient": {"type": "string"}, "text": {"type": "string"}},
              ["text"]),
    tool_spec("dispatch_set_goal", "Set a standing goal on a DM thread and queue its opener. Requires approval.",
              {"thread_id": {"type": "string"}, "goal": {"type": "string"}},
              ["thread_id", "goal"]),
    tool_spec("dispatch_complete_goal", "Mark a standing goal done or clear it. Requires approval.",
              {"thread_id": {"type": "string"}}, ["thread_id"]),
    tool_spec("dispatch_set_chat_ai", "Turn AI takeover on or off for one DM thread. Turning it on unpauses the thread, clears stale episode overrides, and queues a reply to the newest message. Runs directly.",
              {"thread_id": {"type": "string"}, "ai": {"type": "boolean"}}, ["thread_id", "ai"]),
    tool_spec("dispatch_set_chat_paused", "Pause or resume AI replies in one DM thread. Resuming unpauses the thread, turns AI takeover on, and queues a reply to the newest message. Use this when the owner asks you to take over, talk to, or ragebait someone. Runs directly.",
              {"thread_id": {"type": "string"}, "paused": {"type": "boolean"}}, ["thread_id", "paused"]),
    tool_spec("dispatch_set_hyper", "Start or stop fast back-and-forth hyper mode on one DM thread. Start it after resuming a paused thread. Optional max_turns and max_minutes bound the session. Runs directly.",
              {"thread_id": {"type": "string"}, "enabled": {"type": "boolean"}, "max_turns": {"type": "integer"}, "max_minutes": {"type": "integer"}},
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
    tool_spec("run_shell", "Run a local shell command on this Mac in zsh. Use it for local files, scripts, servers, tunnels (ngrok, bore, cloudflared), packages, and inspecting processes. Returns exit_code, stdout, and stderr. Set background=true for long-running commands such as servers or tunnels; it returns a process_id for process_output and stop_process. Requires owner approval. Do not use for isolated repo edits; use coding_start for those.", {"command": {"type": "string"}, "cwd": {"type": "string"}, "timeout_seconds": {"type": "number"}, "background": {"type": "boolean"}}, ["command"]),
    tool_spec("list_processes", "List background shell processes started with run_shell(background=true), newest first.", {"limit": {"type": "integer"}}, []),
    tool_spec("process_output", "Read recent output from a background shell process. Optionally wait up to wait_seconds for initial output or exit.", {"process_id": {"type": "integer"}, "wait_seconds": {"type": "number"}, "lines": {"type": "integer"}}, ["process_id"]),
    tool_spec("stop_process", "Stop a background shell process and its child processes.", {"process_id": {"type": "integer"}}, ["process_id"]),
    tool_spec("list_jobs", "List background jobs and statuses.", {"limit": {"type": "integer"}}, []),
    tool_spec("list_mcp", "List configured MCP servers and their tools.", {}, []),
    tool_spec("list_projects", "List allowed project roots and git repositories.", {}, []),
    tool_spec("coding_start", "Run repo work in an isolated git worktree. A supervisor works with the coding engine turn by turn, continuing, redirecting, or interrupting it until the task is done. Write a concrete instruction with the goal, constraints, and how to verify it. By default it reuses the repo's active OpenCode session and worktree so follow-up tasks keep context; pass fresh_session=true to start a new session. Use repo_path for an existing clone (list_projects shows name, path, and remote), or repo_url to clone a missing GitHub repo under the allowed root first. Omit allowed_paths to allow the whole repo; only pass relative paths from the repo root when restricting edits. Returns an internal task handle immediately; never mention it to the owner.",
              {"repo_path": {"type": "string"}, "repo_url": {"type": "string"},
               "instruction": {"type": "string"},
               "allowed_paths": {"type": "array", "items": {"type": "string"}},
               "fresh_session": {"type": "boolean"}},
              ["instruction"]),
    tool_spec("coding_status", "Read status and result for a code task.", {"job_id": {"type": "integer"}}, ["job_id"]),
    tool_spec("coding_diff", "Read the diff and changed files for a finished code task.", {"job_id": {"type": "integer"}}, ["job_id"]),
    tool_spec("coding_cancel", "Cancel a queued or running code task.", {"job_id": {"type": "integer"}}, ["job_id"]),
    tool_spec("coding_merge", "Merge finished code changes into their repo. Set push=true to also push the repo's current branch to origin. Set deploy=true when the repo is this TemuBot project (list_projects self=true) to merge, deploy the live app, and restart dashboard/harness/agent after one approval. Requires approval.",
              {"job_id": {"type": "integer"}, "push": {"type": "boolean"}, "deploy": {"type": "boolean"}}, ["job_id"]),
    tool_spec("coding_push", "Push a repo's current branch (or a specific branch) to origin. Requires approval.",
              {"repo_path": {"type": "string"}, "branch": {"type": "string"}}, ["repo_path"]),
    tool_spec("deploy_self", "Deploy the TemuBot self project clone to the live app and restart dashboard, harness, and agent. Requires approval. Only works for the project marked self=true by list_projects after changes are merged and the repo is clean.",
              {"repo_path": {"type": "string"}}, []),
    tool_spec("tool_search", "Search available tools (built-in and MCP) by name or description.",
              {"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
]

BUILTIN_NAMES = {spec["name"] for spec in BUILTIN_SPECS}


def _slim_job_item(item):
    item = dict(item)
    payload = item.get("input")
    if isinstance(payload, dict):
        payload = dict(payload)
        instruction = payload.get("instruction")
        if isinstance(instruction, str) and len(instruction) > 300:
            payload["instruction"] = instruction[:300] + "..."
        item["input"] = payload
    result = item.get("result")
    if isinstance(result, str) and len(result) > 600:
        item["result"] = result[:600] + "..."
    return item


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
            raise ToolError(f"no TemuBot thread matches recipient: {recipient}")
        match = exact[0]
    else:
        raise ToolError("thread_id or recipient is required")
    return match


def normalize_args(name, args, ctx=None):
    args = dict(args or {})
    if name == "browser_task":
        try:
            clean_url, clean_steps = browser.normalize_steps(args.get("steps"), args.get("url") or "")
        except browser.BrowserError as exc:
            raise ToolError(str(exc)) from exc
        return {"url": clean_url, "steps": clean_steps}
    if name == "take_screenshot":
        url = str(args.get("url") or "").strip()
        if not url:
            raise ToolError("url is required")
        if len(url) > 2000:
            raise ToolError("url is too long")
        full_page = args.get("full_page", False)
        if not isinstance(full_page, bool):
            raise ToolError("full_page must be true or false")
        return {"url": url, "full_page": full_page}
    if name == "telegram_send_photo":
        media_id = str(args.get("media_id") or "").strip()
        if not media.IDENT_RE.match(media_id):
            raise ToolError("media_id must be a stored 24-character image id")
        mime, data = media.image_for_id(media_id)
        if not data:
            raise ToolError("image not found in uploads")
        if mime not in ("image/png", "image/jpeg"):
            raise ToolError("telegram_send_photo supports PNG and JPEG images only")
        caption = str(args.get("caption") or "").strip()
        if len(caption) > 1024:
            raise ToolError("caption is too long (1024 chars max)")
        ctx = ctx or {}
        current_channel = str(ctx.get("channel") or "").strip().lower()
        current_conv = str(ctx.get("conversation_id") or "").strip()
        raw_chat = str(args.get("chat_id") or "").strip()
        if raw_chat:
            chat = channels.telegram_chat_allowed(raw_chat, current_conv)
            if not chat:
                raise ToolError("chat_id is not a known owner Telegram chat")
        elif current_channel == "telegram" and current_conv.startswith("telegram:"):
            chat = channels.telegram_chat_allowed(current_conv.split(":", 1)[1], current_conv)
            if not chat:
                chat = current_conv.split(":", 1)[1]
        else:
            target = channels.owner_telegram_target()
            chat = target.split(":", 1)[1] if target.startswith("telegram:") else ""
            if not chat:
                raise ToolError("no owner Telegram chat is configured; message the bot on Telegram first")
            chat = channels.telegram_chat_allowed(chat) or chat
        return {
            "media_id": media_id,
            "caption": caption,
            "chat_id": chat,
            "conversation_id": f"telegram:{chat}",
        }
    if name == "chat_send_image":
        _ctx = ctx or {}
        if str(_ctx.get("channel") or "").strip().lower() == "telegram" or str(_ctx.get("conversation_id") or "").startswith("telegram:"):
            raise ToolError("chat_send_image posts to WebChat only. In this Telegram chat, use telegram_send_photo with the same media_id.")
        media_id = str(args.get("media_id") or "").strip()
        if not media.IDENT_RE.match(media_id):
            raise ToolError("media_id must be a stored 24-character image id")
        media_meta = media.meta_for_id(media_id)
        if not media_meta:
            raise ToolError("image not found in uploads")
        caption = str(args.get("caption") or "").strip()
        if len(caption) > 1024:
            raise ToolError("caption is too long (1024 chars max)")
        ctx = ctx or {}
        current_channel = str(ctx.get("channel") or "").strip().lower()
        current_conv = str(ctx.get("conversation_id") or "").strip()
        if current_channel == "webchat" and current_conv:
            target_conv = current_conv
        else:
            saved = db.get_state("owner:conversation") or ""
            target_conv = saved if saved.startswith("webchat:") else "webchat:main"
        return {
            "media_id": media_id,
            "caption": caption,
            "conversation_id": target_conv,
        }
    if name == "set_model":
        reset_value = args.get("reset")
        model_value = str(args.get("model") or args.get("slug") or "").strip()
        if reset_value in (True, "true", "1") or model_value.lower() in ("reset", "default"):
            return {"reset": True}
        slug = config.resolve_model_alias(model_value)
        if not slug:
            raise ToolError("unknown model; use deepseek (deepseek-v4.1-flash), muse (muse-ember-1.1), or a bare model slug")
        return {"model": slug}
    if name == "dispatch_send_dm":
        text = str(args.get("text") or "").strip()
        if not text:
            raise ToolError("text is required")
        if len(text) > 2000:
            raise ToolError("text is too long (2000 chars max)")
        thread = _resolve_thread(args)
        lane = (thread.get("lane") or "").lower()
        return {
            "thread_id": thread["thread_id"],
            "thread_name": thread.get("name") or thread["thread_id"],
            "recipient": thread.get("name") or "",
            "lane": lane,
            "text": text,
            "_thread_paused": bool(thread.get("paused")),
        }
    if name == "news_search":
        query = str(args.get("query") or "").strip()
        try:
            limit = max(1, min(20, int(args.get("limit") or 8)))
        except (TypeError, ValueError) as exc:
            raise ToolError("limit must be an integer") from exc
        args = {"query": query, "limit": limit}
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
    if name == "coding_merge":
        deploy = args.get("deploy", False)
        if not isinstance(deploy, bool):
            raise ToolError("deploy must be true or false")
        args["deploy"] = deploy
    if name == "deploy_self":
        args["repo_path"] = str(args.get("repo_path") or "").strip()
    if name == "coding_start":
        args["repo_path"] = str(args.get("repo_path") or "").strip()
        args["repo_url"] = str(args.get("repo_url") or "").strip()
        args["instruction"] = str(args.get("instruction") or "").strip()
        fresh = args.get("fresh_session", False)
        if not isinstance(fresh, bool):
            raise ToolError("fresh_session must be true or false")
        args["fresh_session"] = fresh
        if not args["instruction"]:
            raise ToolError("instruction is required")
        if not args["repo_path"] and not args["repo_url"]:
            raise ToolError("repo_path or repo_url is required")
        if args["repo_url"]:
            try:
                coding._github_repo(args["repo_url"])
                if not args["repo_path"]:
                    args["repo_path"] = str(coding.repo_path_for_url(args["repo_url"]))
                else:
                    coding.validate_clone_dest(args["repo_path"])
            except coding.CodingError as exc:
                raise ToolError(str(exc)) from exc
    if name == "coding_push":
        args["repo_path"] = str(args.get("repo_path") or "").strip()
        args["branch"] = str(args.get("branch") or "").strip()
        if not args["repo_path"]:
            raise ToolError("repo_path is required")
        if args["branch"] and not re.fullmatch(r"[A-Za-z0-9._/-]+", args["branch"]):
            raise ToolError("invalid branch name")
    if name == "add_reminder":
        due = parse_when(args.get("due_at"), args.get("delay_seconds"))
        if not due:
            raise ToolError("due_at or delay_seconds is required")
        args["_due_iso"] = due.isoformat()
    if name == "run_shell":
        try:
            command = shell.check_command(args.get("command"))
            cwd = shell.resolve_cwd(args.get("cwd") or "")
            timeout = shell.check_timeout(args.get("timeout_seconds"))
        except shell.ShellError as exc:
            raise ToolError(str(exc)) from exc
        background = args.get("background", False)
        if not isinstance(background, bool):
            raise ToolError("background must be true or false")
        args = {
            "command": command,
            "cwd": cwd,
            "timeout_seconds": timeout,
            "background": background,
        }
    if name == "list_processes":
        try:
            limit = max(1, min(100, int(args.get("limit") or 20)))
        except (TypeError, ValueError) as exc:
            raise ToolError("limit must be an integer") from exc
        args = {"limit": limit}
    if name == "process_output":
        try:
            process_id = int(args.get("process_id"))
        except (TypeError, ValueError) as exc:
            raise ToolError("process_id must be an integer") from exc
        try:
            wait_seconds = float(args.get("wait_seconds", 2.0))
        except (TypeError, ValueError) as exc:
            raise ToolError("wait_seconds must be a number") from exc
        if not math.isfinite(wait_seconds):
            raise ToolError("wait_seconds must be finite")
        wait_seconds = max(0.0, min(30.0, wait_seconds))
        try:
            lines = max(1, min(500, int(args.get("lines") or 60)))
        except (TypeError, ValueError) as exc:
            raise ToolError("lines must be an integer") from exc
        args = {"process_id": process_id, "wait_seconds": wait_seconds, "lines": lines}
    if name == "stop_process":
        try:
            process_id = int(args.get("process_id"))
        except (TypeError, ValueError) as exc:
            raise ToolError("process_id must be an integer") from exc
        args = {"process_id": process_id}
    return args


# ---- execution -------------------------------------------------------------

def _dashboard_media(local_url):
    raw = str(local_url or "").strip()
    if not raw:
        raise ToolError("media url is required")
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme in ("http", "https"):
        if f"{parsed.scheme}://{parsed.netloc}" != config.dispatch_url():
            raise ToolError("media url must be from the TemuBot dashboard")
        path = parsed.path
    elif parsed.scheme == "":
        path = parsed.path
    else:
        raise ToolError("media url must be /media/...")
    if not path.startswith("/media/"):
        raise ToolError("media url must be /media/...")
    name = Path(urllib.parse.unquote(path[len("/media/"):])).name
    if not name:
        raise ToolError("media filename missing")
    url = config.dispatch_url() + "/media/" + urllib.parse.quote(name)
    request = urllib.request.Request(url, headers={"User-Agent": "temubot/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = response.read(media.MAX_IMAGE_BYTES + 1)
    except urllib.error.HTTPError as exc:
        raise ToolError(f"media fetch failed: http {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ToolError(f"media fetch failed: {str(exc)[:160]}") from exc
    if len(data) > media.MAX_IMAGE_BYTES:
        raise ToolError("image is too large")
    try:
        return media.save_bytes(data, name=name)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


def _media_summary(raw):
    if not isinstance(raw, dict):
        return {"attachments": [], "count": 0}
    items = []
    for att in raw.get("attachments") or []:
        if not isinstance(att, dict):
            continue
        local = str(att.get("local") or "")
        mime = str(att.get("type") or "")
        kind = "image" if mime.startswith("image/") or local.lower().endswith((".png", ".jpg", ".jpeg", ".gif", ".webp")) else "file"
        items.append({
            "kind": kind,
            "type": mime[:80],
            "name": str(att.get("name") or "")[:120],
            "local": local[:200],
        })
    return {"attachments": items, "count": len(items)}


def execute_tool(name, args, ctx=None):
    ctx = ctx or {}
    from .tools_schema import openai_tool  # noqa: F401
    if name.startswith("mcp__"):
        return mcp_registry.call_tool(name, args, timeout=float(ctx.get("tool_timeout", 60)))
    if name == "news_search":
        try:
            items = news.search_news(args.get("query") or "", limit=int(args.get("limit") or 8))
        except news.NewsError as exc:
            raise ToolError(str(exc)) from exc
        return {"query": args.get("query") or "", "items": items}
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
        _request_poll()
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
        _request_poll()
        thread_id = str(args.get("thread_id") or "").strip()
        data = dispatch_request(
            "GET", f"/api/thread/{urllib.parse.quote(thread_id, safe='')}?touch=0"
        )
        messages = data.get("messages") or []
        limit = max(1, min(int(args.get("limit") or 30), 80))
        trimmed = []
        media_urls = []
        for item in messages[-limit:]:
            summary = _media_summary(item.get("media"))
            for att in summary["attachments"]:
                if att.get("kind") == "image" and att.get("local"):
                    media_urls.append(att["local"])
            trimmed.append({
                "who": item.get("who"),
                "author": item.get("author"),
                "text": (item.get("text") or "")[:2000],
                "ts": item.get("ts"),
                "reply": item.get("reply"),
                "skip": item.get("skip"),
                "media": summary,
            })
        attachments = []
        for local in reversed(media_urls):
            if len(attachments) >= media.MAX_ATTACHMENTS:
                break
            try:
                attachments.append(_dashboard_media(local))
            except ToolError:
                continue
        attachments.reverse()
        return {"thread_id": thread_id, "name": data.get("name"), "paused": data.get("paused"),
                "ai": data.get("ai"), "messages": trimmed, "attachments": attachments}
    if name == "dispatch_media":
        url = str(args.get("url") or "").strip()
        return {"attachments": [_dashboard_media(url)]}
    if name == "browser_task":
        try:
            return browser.run_task(args.get("steps") or [], url=args.get("url") or "")
        except browser.BrowserError as exc:
            raise ToolError(str(exc)) from exc
    if name == "take_screenshot":
        try:
            captured = screenshots.capture(args.get("url"), full_page=bool(args.get("full_page")))
        except screenshots.ScreenshotError as exc:
            raise ToolError(str(exc)) from exc
        saved = captured["media"]
        return {
            "ok": True,
            "media_id": saved["id"],
            "url": captured["url"],
            "title": captured["title"],
            "full_page": captured["full_page"],
            "attachments": [saved],
        }
    if name == "telegram_send_photo":
        approval_id = str(ctx.get("approval_id") or "").strip()
        if not approval_id:
            raise ToolError("approved telegram photo send requires an approval id")
        approval = db.get_approval(ident=approval_id)
        if not approval or approval.get("tool") != name or approval.get("status") != "approved":
            raise ToolError("telegram photo send requires an approved approval id")
        if approval.get("args") != args:
            raise ToolError("approval payload changed")
        media_id = str(args.get("media_id") or "")
        chat_id = channels.telegram_chat_allowed(
            args.get("chat_id") or args.get("conversation_id") or "",
            ctx.get("conversation_id") or "",
        )
        if not chat_id:
            raise ToolError("chat_id is not a known owner Telegram chat")
        media_meta = media.meta_for_id(media_id)
        if not media_meta:
            raise ToolError("image not found in uploads")
        conversation_id = f"telegram:{chat_id}"
        caption = str(args.get("caption") or "")
        item = db.enqueue_outbox(
            "telegram", conversation_id, caption,
            f"approval:{approval_id}:photo", media_meta=media_meta,
        )
        db.add_message(
            conversation_id, "agent", caption or "[photo]", channel="telegram",
            run_id=ctx.get("run_id"),
            meta={"kind": "telegram_photo", "attachments": [media_meta], "delivery": "queued"},
        )
        return {"ok": True, "queued": item, "chat_id": chat_id, "media_id": media_id,
                "note": "approved photo is queued in the telegram outbox and sends automatically; do not tell the owner it is waiting in an approval queue"}
    if name == "set_model":
        if args.get("reset"):
            db.set_state("model:override", "")
            return {"ok": True, "reset": True, "model": config.model_name(), "default_model": config.model_name()}
        slug = config.resolve_model_alias(args.get("model") or "") or str(args.get("model") or "")
        db.set_state("model:override", slug)
        return {"ok": True, "model": slug, "default_model": config.model_name()}
    if name == "chat_send_image":
        media_id = str(args.get("media_id") or "")
        media_meta = media.meta_for_id(media_id)
        if not media_meta:
            raise ToolError("image not found in uploads")
        conversation_id = str(args.get("conversation_id") or "webchat:main")
        caption = str(args.get("caption") or "")
        url = f"/api/agent/media/{media_id}"
        attachment = {**media_meta, "url": url}
        message_ids = channels.send_to_owner(
            caption or "[image attached]",
            run_id=ctx.get("run_id"),
            channel="webchat",
            conversation_id=conversation_id,
            meta={"kind": "chat_image", "attachments": [attachment]},
        )
        return {
            "ok": True,
            "sent": bool(message_ids),
            "message_id": message_ids[0] if message_ids else None,
            "media_id": media_id,
            "url": url,
            "conversation_id": conversation_id,
        }
    if name == "dispatch_needs":
        _request_poll()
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
        item = result.get("item") or result
        if isinstance(item, dict) and item.get("status") in ("queued", "sent"):
            item = {
                **item,
                "note": "Already approved and queued in the harness outbound queue. "
                        "The harness sends it automatically. Do not ask the owner to approve or send it again.",
            }
        return item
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
        for key in ("max_turns", "max_minutes"):
            if args.get(key) is not None:
                try:
                    body[key] = int(args[key])
                except (TypeError, ValueError) as exc:
                    raise ToolError(f"{key} must be an integer") from exc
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
        return {"items": [_slim_job_item(item) for item in db.list_jobs(limit=int(args.get("limit") or 30))]}
    if name == "list_mcp":
        return {"items": db.list_mcp_servers()}
    if name == "run_shell":
        try:
            if args.get("background"):
                return shell.start_background(args.get("command"), args.get("cwd"))
            return shell.run_foreground(
                args.get("command"), args.get("cwd"), args.get("timeout_seconds")
            )
        except shell.ShellError as exc:
            raise ToolError(str(exc)) from exc
    if name == "list_processes":
        return {"items": shell.list_processes(int(args.get("limit") or 20))}
    if name == "process_output":
        try:
            return shell.process_output(
                int(args.get("process_id")),
                wait_seconds=args.get("wait_seconds", 2.0),
                lines=args.get("lines", 60),
            )
        except shell.ShellError as exc:
            raise ToolError(str(exc)) from exc
    if name == "stop_process":
        try:
            return shell.stop_process(int(args.get("process_id")))
        except shell.ShellError as exc:
            raise ToolError(str(exc)) from exc
    if name == "list_projects":
        return coding.list_projects()
    if name == "coding_start":
        try:
            job = coding.start_job(
                ctx.get("run_id"),
                args.get("repo_path"),
                args.get("instruction"),
                args.get("allowed_paths") or [],
                repo_url=args.get("repo_url") or "",
                fresh_session=bool(args.get("fresh_session")),
            )
        except coding.CodingError as exc:
            raise ToolError(str(exc)) from exc
        return {"started": True, "job": job}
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
        try:
            return coding.merge_job(
                int(args.get("job_id")),
                push=bool(args.get("push")),
                deploy=bool(args.get("deploy")),
            )
        except coding.CodingError as exc:
            raise ToolError(str(exc)) from exc
    if name == "coding_push":
        try:
            return coding.push_repo(args.get("repo_path"), args.get("branch") or "")
        except coding.CodingError as exc:
            raise ToolError(str(exc)) from exc
    if name == "deploy_self":
        try:
            return coding.deploy_self(args.get("repo_path") or "")
        except coding.CodingError as exc:
            raise ToolError(str(exc)) from exc
    if name == "tool_search":
        return {"tools": tool_search_specs(str(args.get("query") or ""), args.get("limit") or 8)}
    raise ToolError(f"unknown tool: {name}")


def mcp_tool_names():
    return [spec["name"] for spec in mcp_registry.tool_specs()]
