"""Tool risk tiers and approve/deny policy. Enforced in code, not by the model."""

from __future__ import annotations

from . import db

READ_TOOLS = {
    "dispatch_status",
    "dispatch_threads",
    "dispatch_conversation",
    "dispatch_media",
    "dispatch_presence",
    "dispatch_needs",
    "dispatch_lanes",
    "dispatch_goals",
    "dispatch_advice",
    "dispatch_log",
    "dispatch_outbound_list",
    "web_search",
    "news_search",
    "web_fetch",
    "search_memory",
    "list_reminders",
    "list_jobs",
    "coding_status",
    "coding_diff",
    "list_projects",
    "list_mcp",
    "list_processes",
    "process_output",
    "tool_search",
}
LOCAL_TOOLS = {
    "remember",
    "forget_memory",
    "add_reminder",
    "cancel_reminder",
}
# Local actions that stay available after untrusted tool output and do not need
# an approval card: isolated coding worktrees, Chrome screenshots, and
# reversible TemuBot chat controls.
SAFE_LOCAL_TOOLS = {
    "coding_start",
    "coding_cancel",
    "stop_process",
    "take_screenshot",
    "dispatch_set_chat_paused",
    "dispatch_set_chat_ai",
    "dispatch_set_hyper",
    "dispatch_clear_pauses",
    "dispatch_mark_handled",
    "chat_send_image",
    "set_model",
}
APPROVE_TOOLS = {
    "run_shell",
    "dispatch_send_dm",
    "telegram_send_photo",
    "browser_task",
    "dispatch_set_goal",
    "dispatch_queue_opener",
    "dispatch_complete_goal",
    "dispatch_cancel_opener",
    "dispatch_add_advice",
    "dispatch_delete_advice",
    "dispatch_add_lane",
    "dispatch_update_lane",
    "dispatch_activate_persona",
    "dispatch_regenerate_opener",
    "coding_merge",
    "coding_push",
    "deploy_self",
}
R3_TOOLS = set()
EXTERNAL_SEND_TOOLS = {"dispatch_send_dm", "telegram_send_photo"}


def summarize(tool, args):
    args = args or {}
    if tool == "run_shell":
        command = " ".join(str(args.get("command") or "").split())
        cwd = args.get("cwd") or "~"
        suffix = " (background)" if args.get("background") else ""
        return f"run shell command in {cwd}: {command[:300]}{suffix}"
    if tool == "dispatch_send_dm":
        who = args.get("thread_name") or args.get("recipient") or args.get("thread_id") or "someone"
        text = args.get("text") or args.get("message") or ""
        paused = " (thread is paused; this overrides the pause for one message)" if args.get("_thread_paused") else ""
        return f"send {who}: \"{text}\"{paused}"
    if tool in ("dispatch_set_goal", "dispatch_queue_opener"):
        return f"{tool.replace('dispatch_', '').replace('_', ' ')} on {args.get('thread_id') or args.get('lane') or 'lane'}: {args.get('goal') or args.get('message') or ''}"
    if tool == "take_screenshot":
        suffix = " (full page)" if args.get("full_page") else ""
        return f"take Chrome screenshot of {args.get('url') or ''}{suffix}"
    if tool == "telegram_send_photo":
        chat = args.get("chat_id") or args.get("conversation_id") or "telegram"
        caption = args.get("caption") or ""
        label = f"send Telegram photo to chat {chat} (image {args.get('media_id') or ''})"
        if caption:
            label += f" caption \"{caption[:200]}\""
        return label
    if tool == "chat_send_image":
        caption = args.get("caption") or ""
        label = f"send image to chat {args.get('conversation_id') or 'webchat'} (image {args.get('media_id') or ''})"
        if caption:
            label += f" caption \"{caption[:200]}\""
        return label
    if tool == "set_model":
        if args.get("reset"):
            return "reset main model to the configured default"
        return f"switch main model to {args.get('model') or 'named model'}"
    if tool == "browser_task":
        steps = args.get("steps") or []
        return f"run browser task on {args.get('url') or 'site'} ({len(steps)} steps)"
    if tool == "coding_merge":
        suffix = " and push to origin" if args.get("push") else ""
        if args.get("deploy"):
            suffix += " and deploy the live TemuBot app"
        repo_name = ""
        try:
            job = db.get_job(int(args.get("job_id"))) if args.get("job_id") is not None else None
            if job:
                result = job.get("result") if isinstance(job.get("result"), dict) else {}
                input_data = job.get("input") if isinstance(job.get("input"), dict) else {}
                repo = str(result.get("repo") or input_data.get("repo") or "").rstrip("/")
                repo_name = repo.rsplit("/", 1)[-1]
        except Exception:  # noqa: BLE001
            repo_name = ""
        label = f"merge the {repo_name} changes into its project" if repo_name else "merge the changes into the project"
        return f"{label}{suffix}"
    if tool == "coding_push":
        return f"push {args.get('repo_path')} {args.get('branch') or 'current branch'} to origin"
    if tool == "deploy_self":
        return f"deploy TemuBot self repo {args.get('repo_path') or ''} to the live app and restart services"
    if tool.startswith("dispatch_"):
        short = ", ".join(f"{k}={v}" for k, v in args.items() if k not in ("text", "message"))
        if "text" in args or "message" in args:
            short += f" text=\"{(args.get('text') or args.get('message') or '')[:160]}\""
        if "goal" in args:
            short += f" goal=\"{str(args.get('goal'))[:160]}\""
        return f"{tool.replace('dispatch_', '').replace('_', ' ')}: {short[:280]}"
    if tool.startswith("mcp__"):
        return f"run MCP tool {tool.replace('mcp__', '').replace('__', '.')} with {str(args)[:240]}"
    return f"{tool} with {str(args)[:240]}"


def evaluate(tool, args, ctx=None):
    """Return {'action': 'allow'|'deny'|'approve', 'risk', 'reason'}."""
    ctx = ctx or {}
    args = args or {}
    if tool in R3_TOOLS:
        return {"action": "deny", "risk": "R3", "reason": "this action is not allowed"}
    if tool in READ_TOOLS:
        return {"action": "allow", "risk": "R0", "reason": "read-only"}
    if tool in SAFE_LOCAL_TOOLS:
        return {"action": "allow", "risk": "R1", "reason": "local reversible action"}
    if tool in LOCAL_TOOLS:
        if ctx.get("untrusted_tool_results"):
            return {"action": "approve", "risk": "R1", "reason": "local action after untrusted tool output"}
        return {"action": "allow", "risk": "R1", "reason": "local reversible action"}
    if tool == "run_shell":
        if not str(args.get("command") or "").strip():
            return {"action": "deny", "risk": "R2", "reason": "command is required"}
        return {"action": "approve", "risk": "R2", "reason": "local shell command; exact owner approval required"}
    if tool == "dispatch_send_dm":
        if not args.get("thread_id") or not (args.get("text") or "").strip():
            return {"action": "deny", "risk": "R2", "reason": "thread_id and text are required"}
        return {"action": "approve", "risk": "R2", "reason": "external message; exact owner approval required"}
    if tool == "telegram_send_photo":
        if not args.get("media_id") or not (args.get("chat_id") or args.get("conversation_id")):
            return {"action": "deny", "risk": "R2", "reason": "media_id and chat_id are required"}
        return {"action": "approve", "risk": "R2", "reason": "external Telegram photo; exact owner approval required"}
    if tool in APPROVE_TOOLS:
        return {"action": "approve", "risk": "R2", "reason": "changes TemuBot state or external world"}
    if tool.startswith("mcp__"):
        parts = tool.split("__", 2)
        server = parts[1] if len(parts) == 3 else ""
        name = parts[2] if len(parts) == 3 else tool
        row = db.get_mcp_tool_row(server, name)
        if not row:
            return {"action": "deny", "risk": "R2", "reason": "unknown MCP tool"}
        if not row.get("enabled"):
            return {"action": "deny", "risk": row.get("risk") or "R2", "reason": "MCP tool disabled or schema changed"}
        risk = row.get("risk") or "R2"
        if risk == "R0":
            return {"action": "allow", "risk": "R0", "reason": "allowed MCP read tool"}
        return {"action": "approve", "risk": risk, "reason": "MCP tool call"}
    return {"action": "approve", "risk": "R2", "reason": "unknown tool"}
