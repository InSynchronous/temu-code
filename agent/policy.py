"""Tool risk tiers and approve/deny policy. Enforced in code, not by the model."""

from __future__ import annotations

from . import config, db

READ_TOOLS = {
    "dispatch_status",
    "dispatch_threads",
    "dispatch_conversation",
    "dispatch_needs",
    "dispatch_lanes",
    "dispatch_goals",
    "dispatch_advice",
    "dispatch_log",
    "dispatch_outbound_list",
    "search_memory",
    "list_reminders",
    "list_jobs",
    "coding_status",
    "coding_diff",
    "list_projects",
    "list_mcp",
    "tool_search",
}
LOCAL_TOOLS = {
    "remember",
    "forget_memory",
    "add_reminder",
    "cancel_reminder",
    "coding_start",
    "coding_cancel",
}
APPROVE_TOOLS = {
    "dispatch_send_dm",
    "dispatch_set_goal",
    "dispatch_queue_opener",
    "dispatch_complete_goal",
    "dispatch_cancel_opener",
    "dispatch_set_chat_paused",
    "dispatch_set_chat_ai",
    "dispatch_set_hyper",
    "dispatch_add_advice",
    "dispatch_delete_advice",
    "dispatch_add_lane",
    "dispatch_update_lane",
    "dispatch_activate_persona",
    "dispatch_regenerate_opener",
    "dispatch_clear_pauses",
    "dispatch_mark_handled",
    "coding_merge",
}
R3_TOOLS = set()


def summarize(tool, args):
    args = args or {}
    if tool == "dispatch_send_dm":
        who = args.get("thread_name") or args.get("recipient") or args.get("thread_id") or "someone"
        text = args.get("text") or args.get("message") or ""
        paused = " (thread is paused; this overrides the pause for one message)" if args.get("_thread_paused") else ""
        return f"send {who}: \"{text}\"{paused}"
    if tool in ("dispatch_set_goal", "dispatch_queue_opener"):
        return f"{tool.replace('dispatch_', '').replace('_', ' ')} on {args.get('thread_id') or args.get('lane') or 'lane'}: {args.get('goal') or args.get('message') or ''}"
    if tool == "coding_merge":
        return f"merge coding job {args.get('job_id')} branch into its project"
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
    if tool == "remember":
        if ctx.get("untrusted_tool_results"):
            return {"action": "approve", "risk": "R1", "reason": "memory write after untrusted tool output"}
        return {"action": "allow", "risk": "R1", "reason": "owner preference"}
    if tool in LOCAL_TOOLS:
        return {"action": "allow", "risk": "R1", "reason": "local reversible action"}
    if tool == "dispatch_send_dm":
        name = (args.get("thread_name") or args.get("recipient") or "").strip().lower()
        if name and name in config.hard_deny_lanes():
            return {"action": "deny", "risk": "R2", "reason": "hard-denied lane"}
        if not args.get("thread_id") or not (args.get("text") or "").strip():
            return {"action": "deny", "risk": "R2", "reason": "thread_id and text are required"}
        return {"action": "approve", "risk": "R2", "reason": "external message"}
    if tool in APPROVE_TOOLS:
        return {"action": "approve", "risk": "R2", "reason": "changes Dispatch state or external world"}
    if tool.startswith("mcp__"):
        parts = tool.split("__", 2)
        server = parts[1] if len(parts) == 3 else ""
        name = parts[2] if len(parts) == 3 else tool
        row = db.get_mcp_tool_row(server, name)
        if row:
            if not row.get("enabled"):
                return {"action": "deny", "risk": row.get("risk") or "R2", "reason": "MCP tool disabled or schema changed"}
            risk = row.get("risk") or "R2"
            if risk == "R0":
                return {"action": "allow", "risk": "R0", "reason": "allowed MCP read tool"}
            return {"action": "approve", "risk": risk, "reason": "MCP tool call"}
        return {"action": "approve", "risk": "R2", "reason": "unknown MCP tool"}
    return {"action": "approve", "risk": "R2", "reason": "unknown tool"}
