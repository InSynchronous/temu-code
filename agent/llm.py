"""OpenAI-compatible chat client with tool-calling support."""

from __future__ import annotations

import http.client
import json
import logging
import re
import time
import urllib.error
import urllib.request
import uuid

from . import config

log = logging.getLogger("agent.llm")


class LLMError(RuntimeError):
    pass


def _extract_json(text):
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S).strip()
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else None
    except ValueError:
        pass
    start, end = raw.find("{"), raw.rfind("}")
    if start >= 0 and end > start:
        try:
            value = json.loads(raw[start:end + 1])
            return value if isinstance(value, dict) else None
        except ValueError:
            pass
    return None


def _parse_content_tool(content):
    """Accept a JSON tool fallback when a provider lacks native tool calls."""
    data = _extract_json(content)
    if not data:
        return None
    if "tool" in data and "args" in data:
        calls = [{"name": data["tool"], "args": data["args"]}]
    elif "tool_calls" in data and isinstance(data["tool_calls"], list):
        calls = [
            {
                "name": str(item.get("name") or item.get("tool") or ""),
                "args": item.get("args") or item.get("arguments") or {},
            }
            for item in data["tool_calls"]
            if isinstance(item, dict)
        ]
    else:
        return None
    out = []
    for index, call in enumerate(calls):
        name = (call.get("name") or "").strip()
        args = call.get("args")
        if not name:
            continue
        if isinstance(args, str):
            parsed = _extract_json(args)
            args = parsed if parsed is not None else {}
        if not isinstance(args, dict):
            args = {}
        out.append({
            "id": f"call_{uuid.uuid4().hex[:12]}",
            "name": name,
            "arguments": args,
            "_parsed": True,
        })
    return out or None


def complete(messages, tools=None, temperature=0.2, max_tokens=1600, timeout=60, model=None, attempts=2):
    """Call the configured model and normalize content/tool calls."""
    model_id = model or config.model_name()
    body = {
        "model": model_id,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "auto"
    url = config.model_url(model_id)
    try:
        key = config.model_key(model_id)
    except Exception as exc:  # noqa: BLE001
        raise LLMError(str(exc)) from exc
    headers = {
        "Authorization": "Bearer " + key,
        "Content-Type": "application/json",
        "User-Agent": "temubot/1.0",
        "x-opencode-session": str(uuid.uuid4()),
    }
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    last_error = None
    total = max(1, int(attempts))
    for attempt in range(total):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.load(response)
            return parse_response(payload)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:  # noqa: BLE001
                pass
            last_error = f"model http {exc.code}: {detail}"
            if exc.code in (400, 401, 403, 404):
                raise LLMError(last_error) from exc
            if attempt < total - 1:
                time.sleep(1.2)
                continue
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
            last_error = f"model error: {str(exc)[:300]}"
            if attempt < total - 1:
                time.sleep(1.2)
                continue
    raise LLMError(last_error or "model request failed")


def parse_response(payload):
    choices = payload.get("choices") or []
    if not choices:
        raise LLMError("model returned no choices")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, dict) and part.get("type") == "text":
                parts.append(part.get("text") or "")
        content = "\n".join(parts)
    content = (content or "").strip()
    tool_calls = []
    for call in message.get("tool_calls") or []:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") or {}
        name = str(fn.get("name") or call.get("name") or "").strip()
        raw_args = fn.get("arguments", call.get("arguments", {}))
        if isinstance(raw_args, str):
            parsed = _extract_json(raw_args)
            args = parsed if parsed is not None else {}
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            args = {}
        if name:
            tool_calls.append({
                "id": str(call.get("id") or f"call_{uuid.uuid4().hex[:12]}"),
                "name": name,
                "arguments": args,
                "_parsed": False,
            })
    if not tool_calls and content:
        parsed_calls = _parse_content_tool(content)
        if parsed_calls:
            tool_calls = parsed_calls
            content = ""
    return {
        "content": content,
        "tool_calls": tool_calls,
        "finish_reason": choices[0].get("finish_reason"),
    }


def assistant_message(content, tool_calls):
    msg = {"role": "assistant", "content": content or None}
    if tool_calls:
        msg["tool_calls"] = [
            {
                "id": call["id"],
                "type": "function",
                "function": {
                    "name": call["name"],
                    "arguments": json.dumps(call.get("arguments") or {}),
                },
            }
            for call in tool_calls
        ]
    return msg


def tool_result_message(call_id, result, name=None):
    text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
    return {
        "role": "tool",
        "tool_call_id": call_id,
        "name": name or "",
        "content": text[:12000],
    }
