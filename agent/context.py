"""Context window accounting, clearing, and token-budget trimming."""

from __future__ import annotations

import json

from . import db


def estimate_tokens(value):
    if value is None:
        return 0
    if isinstance(value, str):
        text = value
    else:
        try:
            text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            text = str(value)
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def _content_tokens(content):
    if isinstance(content, str):
        return estimate_tokens(content)
    if isinstance(content, list):
        total = 0
        for part in content:
            if not isinstance(part, dict):
                total += estimate_tokens(part)
                continue
            if part.get("type") == "image_url":
                total += 1000
            elif part.get("type") == "text":
                total += estimate_tokens(part.get("text") or "")
            else:
                total += estimate_tokens(part)
        return total
    return estimate_tokens(content)


def message_tokens(message):
    if not isinstance(message, dict):
        return estimate_tokens(message)
    total = _content_tokens(message.get("content"))
    if message.get("tool_calls"):
        total += estimate_tokens(message.get("tool_calls"))
    return total


def clear_key(conversation_id):
    return f"context:clear:{conversation_id}"


def clear_runs_key(conversation_id):
    return f"context:clear_runs:{conversation_id}"


def context_clear_after(conversation_id):
    raw = db.get_state(clear_key(conversation_id), "0")
    try:
        return max(0, int(raw or 0))
    except (TypeError, ValueError):
        return 0


def context_clear_run_cutoff(conversation_id):
    raw = db.get_state(clear_runs_key(conversation_id), "0")
    try:
        return max(0, int(raw or 0))
    except (TypeError, ValueError):
        return 0


def clear_context(conversation_id):
    marker = db.latest_message_id(conversation_id)
    run_cutoff = db.latest_run_id(conversation_id)
    db.set_state(clear_key(conversation_id), str(marker))
    db.set_state(clear_runs_key(conversation_id), str(run_cutoff))
    db.add_event(
        kind="context_cleared",
        text=f"context cleared for {conversation_id}",
        data={
            "conversation_id": str(conversation_id),
            "after_message_id": marker,
            "before_run_id": run_cutoff,
        },
    )
    return marker


def is_command_message(item):
    if not isinstance(item, dict):
        return False
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    if meta.get("command"):
        return True
    return str(meta.get("kind") or "") == "command_reply"


def fit_messages(messages, max_tokens, reserve_tokens=0):
    """Trim oldest messages in place until they fit the token budget."""
    limit = max(1, int(max_tokens))
    reserve = max(0, int(reserve_tokens))
    budget = max(1, limit - reserve)
    total = sum(message_tokens(item) for item in messages)
    trimmed = 0
    while len(messages) > 1 and total > budget:
        total -= message_tokens(messages.pop(0))
        trimmed += 1
        while messages and messages[0].get("role") == "tool":
            total -= message_tokens(messages.pop(0))
            trimmed += 1
        while messages and messages[0].get("role") == "assistant":
            total -= message_tokens(messages.pop(0))
            trimmed += 1
    if messages and total > budget:
        last = messages[-1]
        content = last.get("content")
        if isinstance(content, list):
            text = "\n".join(
                str(part.get("text") or "")
                for part in content
                if isinstance(part, dict) and part.get("type") == "text"
            )
            last["content"] = text[: max(64, budget * 4)]
        elif isinstance(content, str):
            last["content"] = content[: max(64, budget * 4)]
    return messages, trimmed
