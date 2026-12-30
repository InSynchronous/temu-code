"""OpenAI-compatible chat client with tool-calling support."""

from __future__ import annotations

import email.utils
import http.client
import json
import logging
import math
import random
import re
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone

from . import config

log = logging.getLogger("agent.llm")


class LLMError(RuntimeError):
    def __init__(self, message, *, status=None, retry_after=None, rate_limited=False, quota=False):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
        self.rate_limited = bool(rate_limited)
        self.quota = bool(quota)

    def user_message(self, model=None):
        if self.quota:
            if model and str(model).lower().endswith("-free"):
                return f"model quota is used up rn for {model} (free endpoint). run /model deepseek or /model muse to switch"
            return "model quota is used up rn, run /model deepseek or /model muse or try later"
        if self.rate_limited:
            if self.retry_after is not None and self.retry_after >= 5:
                return f"model is rate limited rn, try again in {int(round(self.retry_after))}s"
            return "model is rate limited rn, try again in a bit"
        if self.status is not None and int(self.status) >= 500:
            return "model is having trouble rn, try again in a bit"
        if self.status is not None:
            return f"model request failed (http {self.status})"
        return "couldn't reach the model, try again in a bit"


_QUOTA_MARKERS = (
    "freeusagelimiterror",
    "usage limit reached",
    "usage limit exceeded",
    "quota exceeded",
    "quota reached",
    "insufficient_quota",
    "insufficient quota",
    "billing hard limit",
    "out of credits",
    "subscribe to opencode",
)


def _brief_detail(detail, limit=240):
    text = (detail or "").strip()
    if not text:
        return ""
    try:
        payload = json.loads(text)
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            for key in ("message", "type", "code"):
                if error.get(key):
                    text = str(error.get(key))
                    break
        elif payload.get("message") or payload.get("description"):
            text = str(payload.get("message") or payload.get("description"))
    return " ".join(text.split())[:limit]


def _parse_retry_value(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return max(0.0, number) if math.isfinite(number) else None
    raw = str(value).strip()
    if not raw:
        return None
    try:
        number = float(raw)
        return max(0.0, number) if math.isfinite(number) else None
    except ValueError:
        pass
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return max(0.0, (parsed - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _header_retry_after(headers):
    if headers is None:
        return None
    for key in ("Retry-After", "retry-after", "Retry-after"):
        try:
            value = headers.get(key)
        except Exception:  # noqa: BLE001
            continue
        parsed = _parse_retry_value(value)
        if parsed is not None:
            return parsed
    return None


def _body_retry_after(detail):
    if not detail:
        return None
    payload = None
    try:
        payload = json.loads(detail)
    except ValueError:
        payload = None
    values = []

    def walk(obj, depth=0):
        if depth > 3:
            return
        if isinstance(obj, dict):
            for key, value in obj.items():
                normalized = str(key).lower().replace("-", "_")
                if normalized in ("retry_after", "retryafter", "retry_after_seconds"):
                    values.append(value)
                if isinstance(value, (dict, list)):
                    walk(value, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                walk(item, depth + 1)

    if payload is not None:
        walk(payload)
    for value in values:
        parsed = _parse_retry_value(value)
        if parsed is not None:
            return parsed
    text = detail
    if payload is not None:
        try:
            text = json.dumps(payload)
        except (TypeError, ValueError):
            pass
    for pattern in (
        r"retry(?:[-_ ]?after)?\D{0,24}?(\d+(?:\.\d+)?)\s*(ms|seconds?|secs?|s|minutes?|mins?|m)?",
        r"try again in\s+(\d+(?:\.\d+)?)\s*(ms|seconds?|secs?|s|minutes?|mins?|m)?",
    ):
        match = re.search(pattern, text or "", re.I)
        if not match:
            continue
        try:
            number = float(match.group(1))
        except ValueError:
            continue
        unit = (match.group(2) or "s").lower()
        if unit == "ms":
            number /= 1000.0
        elif unit.startswith("m"):
            number *= 60.0
        return max(0.0, number)
    return None


def _is_quota_detail(detail):
    lowered = (detail or "").lower()
    return any(marker in lowered for marker in _QUOTA_MARKERS)


def _retry_delay(attempt_index, retry_after=None):
    maximum = config.model_retry_max_seconds()
    if retry_after is not None:
        return max(0.0, min(maximum, float(retry_after)))
    base = config.model_retry_base_seconds()
    delay = min(maximum, base * (2 ** max(0, int(attempt_index))))
    if delay > 0:
        delay += random.uniform(0.0, min(0.5, delay * 0.25))
    return max(0.0, min(maximum, delay))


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


_DSML_TAG = r"<\s*[|｜]\s*DSML\s*[|｜]"
_DSML_INVOKE_RE = re.compile(
    _DSML_TAG + r"\s*invoke\s+name=\"([^\"]+)\"[^>]*>(.*?)</\s*[|｜]\s*DSML\s*[|｜]\s*invoke>",
    re.S | re.I,
)
_DSML_PARAM_RE = re.compile(
    _DSML_TAG + r"\s*parameter\s+name=\"([^\"]+)\"(?:\s+string=\"(true|false)\")?[^>]*>"
    r"(.*?)</\s*[|｜]\s*DSML\s*[|｜]\s*parameter>",
    re.S | re.I,
)


def _parse_dsml_tool_calls(content):
    """Parse DeepSeek DSML tool-call markup leaked into plain text."""
    if not content or "DSML" not in content:
        return None
    calls = []
    for match in _DSML_INVOKE_RE.finditer(content):
        name = (match.group(1) or "").strip()
        if not name:
            continue
        args = {}
        body = match.group(2) or ""
        for param in _DSML_PARAM_RE.finditer(body):
            key = (param.group(1) or "").strip()
            if not key:
                continue
            kind = (param.group(2) or "true").lower()
            raw = (param.group(3) or "").strip()
            if kind == "false":
                try:
                    value = json.loads(raw)
                except ValueError:
                    value = raw
            else:
                value = raw
            args[key] = value
        calls.append({
            "id": f"call_{uuid.uuid4().hex[:12]}",
            "name": name,
            "arguments": args,
            "_parsed": True,
        })
    return calls or None


def complete(messages, tools=None, temperature=0.2, max_tokens=1600, timeout=60, model=None, attempts=None):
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
    total = config.model_attempts() if attempts is None else max(1, int(attempts))
    for attempt in range(total):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.load(response)
            return parse_response(payload, allow_content_tools=bool(tools))
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                raw = exc.read() if hasattr(exc, "read") else b""
                detail = (raw or b"").decode("utf-8", errors="replace")[:1000]
            except Exception:  # noqa: BLE001
                pass
            try:
                exc.close()
            except Exception:  # noqa: BLE001
                pass
            code = int(getattr(exc, "code", 0) or 0)
            retry_after = _header_retry_after(getattr(exc, "headers", None))
            if retry_after is None:
                retry_after = _body_retry_after(detail)
            if code == 429:
                quota = _is_quota_detail(detail)
                meta = {
                    "status": 429,
                    "retry_after": retry_after,
                    "rate_limited": True,
                    "quota": quota,
                }
                if quota:
                    log.warning("model quota limit (http 429): %s", _brief_detail(detail))
                    raise LLMError("model quota exhausted (http 429)", **meta) from exc
                if attempt < total - 1:
                    delay = _retry_delay(attempt, retry_after)
                    log.warning(
                        "model rate limited (http 429), retry %s/%s in %.1fs",
                        attempt + 1, total - 1, delay,
                    )
                    time.sleep(delay)
                    continue
                log.warning(
                    "model rate limited after %s attempt(s) (http 429): %s",
                    total, _brief_detail(detail),
                )
                raise LLMError("model rate limited (http 429)", **meta) from exc
            last_error = f"model http {code}: {detail[:400]}"
            if code in (400, 401, 403, 404):
                raise LLMError(last_error, status=code, retry_after=retry_after) from exc
            if attempt < total - 1:
                delay = _retry_delay(attempt, retry_after)
                log.warning(
                    "model http %s, retry %s/%s in %.1fs",
                    code, attempt + 1, total - 1, delay,
                )
                time.sleep(delay)
                continue
            raise LLMError(last_error, status=code, retry_after=retry_after) from exc
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as exc:
            last_error = f"model error: {str(exc)[:300]}"
            if attempt < total - 1:
                delay = _retry_delay(attempt)
                log.warning(
                    "model transport error, retry %s/%s in %.1fs: %s",
                    attempt + 1, total - 1, delay, str(exc)[:160],
                )
                time.sleep(delay)
                continue
            raise LLMError(last_error) from exc
    raise LLMError(last_error or "model request failed")


def parse_response(payload, allow_content_tools=True):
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
        arg_parse_error = ""
        if isinstance(raw_args, str):
            stripped_args = raw_args.strip()
            if not stripped_args:
                args = {}
            else:
                parsed = _extract_json(stripped_args)
                if parsed is None:
                    args = {}
                    arg_parse_error = f"invalid JSON arguments for {name}: {stripped_args[:160]}"
                else:
                    args = parsed
        elif isinstance(raw_args, dict):
            args = raw_args
        else:
            args = {}
        if name:
            entry = {
                "id": str(call.get("id") or f"call_{uuid.uuid4().hex[:12]}"),
                "name": name,
                "arguments": args,
                "_parsed": False,
            }
            if arg_parse_error:
                entry["_arg_parse_error"] = arg_parse_error
            tool_calls.append(entry)
    if allow_content_tools and not tool_calls and content:
        parsed_calls = _parse_content_tool(content) or _parse_dsml_tool_calls(content)
        if parsed_calls:
            tool_calls = parsed_calls
            content = ""
    finish_reason = choices[0].get("finish_reason")
    has_reasoning = bool(message.get("reasoning_content") or message.get("reasoning"))
    return {
        "content": content,
        "tool_calls": tool_calls,
        "finish_reason": finish_reason,
        "reasoning_truncated": bool(not content and not tool_calls and finish_reason == "length" and has_reasoning),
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
        "content": text[:8000],
    }
