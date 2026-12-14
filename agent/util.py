"""Small shared helpers for the agent runtime."""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone


def now():
    return datetime.now(timezone.utc)


def iso(value=None):
    if value is None:
        return now().isoformat()
    if isinstance(value, str):
        return value
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.isoformat()
    return str(value)


def parse_iso(value):
    if not value:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_when(text=None, delay_seconds=None):
    """Parse ISO, 'in 10m', 'in 2 hours', or a numeric delay into UTC."""
    if delay_seconds is not None and str(delay_seconds).strip() != "":
        return now() + timedelta(seconds=float(delay_seconds))
    raw = (text or "").strip()
    if not raw:
        return None
    lowered = raw.lower()
    match = re.fullmatch(r"in\s+(\d+(?:\.\d+)?)\s*(s|sec|secs|second|seconds|m|min|mins|minute|minutes|h|hr|hrs|hour|hours|d|day|days)", lowered)
    if match:
        amount = float(match.group(1))
        unit = match.group(2)
        if unit.startswith("s"):
            return now() + timedelta(seconds=amount)
        if unit.startswith("m"):
            return now() + timedelta(minutes=amount)
        if unit.startswith("h"):
            return now() + timedelta(hours=amount)
        return now() + timedelta(days=amount)
    parsed = parse_iso(raw)
    if parsed:
        return parsed
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%I:%M %p", "%I%p"):
        try:
            local = datetime.strptime(raw, fmt).replace(tzinfo=datetime.now().astimezone().tzinfo)
            if fmt in ("%I:%M %p", "%I%p"):
                local = local.replace(year=now().year, month=now().month, day=now().day)
                if local < datetime.now().astimezone():
                    local += timedelta(days=1)
            return local.astimezone(timezone.utc)
        except ValueError:
            continue
    return None


def json_load(value, fallback):
    if value is None or value == "":
        return fallback
    if isinstance(value, (dict, list)):
        return value
    try:
        parsed = json.loads(value)
        return parsed if parsed is not None else fallback
    except (TypeError, ValueError):
        return fallback


def json_dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def new_code(length=4):
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    return "".join(secrets.choice(alphabet) for _ in range(length))
