#!/usr/bin/env python3
"""Local DM triage harness.

Reads Discord and fake DMs through one source adapter at a time, triages every
message that is not a duplicate, group, or closer, and sends a macOS
notification for important ones. With --send it can answer casual messages in
an enabled lane. It never marks a thread read and never opens a thread in the
UI.

Human pacing: 75-210 seconds between polls, a 20% chance to skip, long breaks,
and quiet hours. No fixed cadence.
"""

import argparse
import json
import logging
import os
import random
import re
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ModuleNotFoundError:  # fake-only runs do not need a browser
    sync_playwright = None

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import logsetup
import notify
import reply as replygen
import store
import triage
from sources import BrowserSessionLost, is_closed_error
from sources.discord import DiscordSource
from sources.fake import FakeSource
from sources.instagram import InstagramSource

PROFILES = HERE / "profiles"


def pid_path():
    return Path(os.environ.get("HARNESS_PID") or (logsetup.logdir() / "harness.pid"))


log = logging.getLogger("harness")
REPLY_PLATFORMS = {"discord", "fake"}
HEARTBEAT = {
    "state": "starting",
    "source": "",
    "last_poll_ok_at": "",
    "last_error": "",
    "last_error_at": "",
    "error_streak": 0,
    "browser_restarts": 0,
    "retry_at": "",
}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def utc_at(timestamp):
    return datetime.fromtimestamp(timestamp, tz=timezone.utc).isoformat()


def publish_heartbeat(**fields):
    """Write the loop state the dashboard reads for honest health."""
    HEARTBEAT.update(fields)
    record = {
        "pid": os.getpid(),
        "at": utc_now(),
        **HEARTBEAT,
        "source_state": HEARTBEAT.get("state") or "",
    }
    try:
        store.set_state("harness:heartbeat", json.dumps(record))
    except Exception:  # noqa: BLE001
        pass
    return record


def load_env():
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def setting(name, default):
    return os.environ.get(name, default)


def launch(pw, name):
    PROFILES.joinpath(name).mkdir(parents=True, exist_ok=True)
    return pw.chromium.launch_persistent_context(
        str(PROFILES / name),
        headless=False,
        viewport={"width": 1280, "height": 900},
        locale="en-US",
    )


def logged_in(source):
    try:
        return source.logged_in()
    except BrowserSessionLost:
        raise
    except Exception:
        return False


def primary_source(sources):
    """Prefer Discord when it is loaded, otherwise use the only source."""
    sources = [source for source in (sources or []) if source]
    for source in sources:
        if source.name == "discord":
            return source
    return sources[0] if sources else None


def source_for_thread(sources, thread_id):
    prefix = str(thread_id or "").split(":", 1)[0]
    for source in sources or []:
        if source.name == prefix and callable(getattr(source, "send", None)):
            return source
    if prefix == "fake":
        return None
    fallback = primary_source(sources)
    if not fallback or fallback.name == "fake":
        return None
    return fallback if callable(getattr(fallback, "send", None)) else None


def wait_login(sources, timeout=600):
    for source in sources:
        source.start()
    start = time.time()
    last_report = 0
    while time.time() - start < timeout:
        states = {source.name: logged_in(source) for source in sources}
        if time.time() - last_report > 25 or all(states.values()):
            log.info("login: " + " ".join(f"{name}={'yes' if ok else 'no'}" for name, ok in states.items()))
            last_report = time.time()
        if all(states.values()):
            logsetup.event("login", **states)
            return True
        time.sleep(6)
    log.warning("login timed out after %s seconds", timeout)
    return False


def commit_poll(result):
    """Persist polled messages before advancing source cursors."""
    for message in result.get("messages", []):
        store.add_message(message)
    for key, value in (result.get("cursors") or {}).items():
        store.set_state(key, value)
    recipients = result.get("channel_recipients")
    if isinstance(recipients, dict) and recipients:
        store.save_channel_recipients(recipients)


PRESENCE_SOURCES = []
_PRESENCE_LAST = 0.0
_PRESENCE_LAST_ERROR = ""
PRESENCE_STATUSES = {"online", "idle", "dnd", "offline"}


def presence_interval():
    try:
        value = float(setting("HARNESS_PRESENCE_INTERVAL", "20"))
    except ValueError:
        value = 20.0
    return max(0.05, value)


def presence_source(sources):
    sources = [source for source in (sources or []) if source]
    for source in sources:
        if getattr(source, "name", "") == "discord" and callable(getattr(source, "presence", None)):
            return source
    for source in sources:
        if callable(getattr(source, "presence", None)):
            return source
    return None


def _safe_presences(raw):
    items = []
    if not isinstance(raw, list):
        return items
    for entry in raw[:500]:
        if not isinstance(entry, dict):
            continue
        pid = str(entry.get("id") or entry.get("user_id") or "").strip()[:80]
        status = str(entry.get("status") or "offline").strip().lower()
        if status not in PRESENCE_STATUSES:
            status = "offline"
        name = str(
            entry.get("name") or entry.get("global_name") or entry.get("username") or pid or "unknown"
        ).strip()[:120]
        activities = entry.get("activities") if isinstance(entry.get("activities"), list) else []
        client_status = entry.get("client_status") if isinstance(entry.get("client_status"), dict) else {}
        item = {
            "id": pid,
            "username": str(entry.get("username") or "")[:80],
            "global_name": str(entry.get("global_name") or "")[:120],
            "name": name,
            "nickname": str(entry.get("nickname") or "")[:120],
            "status": status,
            "activities": [str(activity)[:100] for activity in activities[:4] if activity],
            "client_status": {
                str(key)[:16]: str(value)[:16] for key, value in client_status.items()
            },
            "updated_at": str(entry.get("updated_at") or utc_now()),
        }
        thread_id = str(entry.get("thread_id") or "").strip()[:120]
        if thread_id:
            item["thread_id"] = thread_id
        items.append(item)
    return items


def refresh_presence(sources=None, force=False):
    """Snapshot presence from the active source and persist it for the UI and agent."""
    global _PRESENCE_LAST, _PRESENCE_LAST_ERROR
    selected = sources if sources is not None else PRESENCE_SOURCES
    source = presence_source(selected)
    if not source:
        return None
    now = time.time()
    if not force and now - _PRESENCE_LAST < presence_interval():
        return None
    _PRESENCE_LAST = now
    try:
        previous = store.presence_snapshot() or {}
    except Exception:  # noqa: BLE001
        previous = {}
    previous_items = previous.get("presences") if isinstance(previous.get("presences"), list) else []
    try:
        snapshot = source.presence()
    except Exception as exc:  # noqa: BLE001
        message = str(exc)
        if message != _PRESENCE_LAST_ERROR:
            log.warning("presence refresh failed: %s", message[:160])
            _PRESENCE_LAST_ERROR = message
        snapshot = {
            "ok": False,
            "status": "error",
            "source": getattr(source, "name", ""),
            "error": message[:200],
            "presences": [],
        }
    else:
        _PRESENCE_LAST_ERROR = ""
    if not isinstance(snapshot, dict):
        snapshot = {
            "ok": False,
            "status": "error",
            "source": getattr(source, "name", ""),
            "error": "bad presence result",
            "presences": [],
        }
    ok = bool(snapshot.get("ok"))
    items = _safe_presences(snapshot.get("presences"))
    if not ok and previous_items:
        items = previous_items
    now_iso = utc_now()
    record = {
        "ok": ok,
        "status": "ok" if ok else "error",
        "source": str(snapshot.get("source") or getattr(source, "name", "") or ""),
        "error": "" if ok else str(snapshot.get("error") or "presence error")[:200],
        "updated_at": now_iso,
        "collected_at": now_iso,
        "presences": items,
    }
    try:
        store.save_presence(record)
    except Exception as exc:  # noqa: BLE001
        log.warning("presence save failed: %s", str(exc)[:120])
    return record


def presence_tick(sources=None):
    try:
        return refresh_presence(sources)
    except Exception as exc:  # noqa: BLE001
        log.debug("presence tick failed: %s", str(exc)[:120])
        return None


def parse_time(value):
    if not value:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except ValueError:
        return 0.0


def paused():
    return store.get_state("control:paused") == "1"


def poll_requested():
    at = store.get_state("dashboard:poll")
    if not at:
        return False
    try:
        return time.time() - parse_time(at) < 60
    except TypeError:
        return False


def nap(seconds, interrupt=True):
    """Sleep in short steps so pause and explicit poll requests take effect quickly."""
    end = time.time() + seconds
    while time.time() < end:
        if paused():
            return True
        if poll_requested():
            return False
        presence_tick()
        time.sleep(min(5, max(0.0, end - time.time())))
    return False


WHOLE_REFUSAL_RE = re.compile(
    r"^(?:oh\s+|nah\s+|no\s+)?(?:thanks|thank you|thx)"
    r"(?:\s+(?:man|bro|dude|tho))?[.!?]*$"
    r"|^(?:nah|nope|no)(?:\s+(?:thanks|thank you|thx|sorry))?"
    r"(?:\s+(?:man|bro|dude))?[.!?]*$"
    r"|^(?:maybe\s+later|not\s+today|(?:i'?m|im)\s+good|"
    r"(?:i'?ll|ill)\s+pass|(?:i\s+)?(?:can'?t|cant|won'?t|wont))"
    r"(?:\s+(?:today|tonight|rn|right now|sorry|man|bro|dude))?[.!?]*$"
    r"|^(?:sorry[, ]+)?(?:i'?m\s+|im\s+|kinda\s+|really\s+)?"
    r"(?:busy|finals)(?:\s+(?:rn|right now|today|tonight|this week))?"
    r"(?:\s+(?:sorry|man|bro))?[.!?]*$",
    re.I,
)
LEADING_REFUSAL_RE = re.compile(
    r"^(?:nah|nope|no(?!\s+(?:way|problem|idea|worries|u\b|you\b))|"
    r"sorry|i'?m\s+good|im\s+good|i'?ll\s+pass|ill\s+pass|"
    r"can'?t|cant|won'?t|wont|not\s+today|maybe\s+later)\b",
    re.I,
)
CANNOT_WAIT_RE = re.compile(r"^(?:i\s+)?can'?t\s+wait\b", re.I)


def is_refusal(text):
    raw = (text or "").strip()
    if not raw:
        return False
    if WHOLE_REFUSAL_RE.match(raw):
        return True
    if CANNOT_WAIT_RE.match(raw):
        return False
    if LEADING_REFUSAL_RE.match(raw) and len(raw.split()) <= 12:
        return True
    return False


def clear_declined_goal(row):
    text = row.get("text") or ""
    if not is_refusal(text):
        return False
    goal = store.standing_goal(row["thread_id"])
    if not goal or goal.get("status") != "active" or not goal.get("enabled"):
        return False
    context = store.goal_context(row["thread_id"])
    if not context or not context.get("proactive_id"):
        return False
    store.complete_goal(row["thread_id"], "declined")
    log.info("GOAL DECLINED %s", row.get("thread_name"))
    logsetup.event("goal_declined", thread_id=row["thread_id"],
                   thread=row.get("thread_name"), text=text[:200])
    return True


PLAN_RE = re.compile(
    r"\b(you|u|we)\s+(coming|comin|free|down|around|available|good)\b"
    r"|\b(are|can|could|would|will|do|did|does|have|has|should|were)\s+(you|u)\b"
    r"|\b(havent|haven't|didnt|didn't|dont|don't|arent|aren't|wont|won't)\s+(you|u)\b"
    r"|\b(who|what|when|where|why|how)\b[^?]{0,60}\b(you|u|your)\b"
    r"|\bwhen are you\b|\bwhat time\b|\bwhere are you\b"
)


def human_active_in_thread(thread_id, recent=None):
    """True when Ahsan sent a human message in this thread inside the hands-off window."""
    window = float(setting("HARNESS_REPLY_HANDS_OFF", "600"))
    latest = store.latest_human_message_ts(thread_id)
    when = parse_time(latest) if latest else None
    if when and time.time() - when < window:
        return True
    for item in reversed(recent or []):
        if item.get("who") != "me" or item.get("ai"):
            continue
        when = parse_time(item.get("ts"))
        return bool(when and time.time() - when < window)
    return False


def block_reason(row, recent, hyper=False, override=False):
    ai_parent = bool(row.get("reply_to_ai"))
    if not ai_parent and len(recent) >= 2 and recent[-2].get("ai"):
        ai_parent = True
    ai_recent = ai_parent or any(item.get("ai") for item in recent[-5:])
    explicit = bool(hyper or override)
    if row.get("reply_to_me") and not ai_parent and not explicit:
        return "reply to you"
    if not explicit and human_active_in_thread(row["thread_id"], recent):
        return "you're in the thread"
    text = (row.get("text") or "").strip()
    if (
        not ai_parent
        and not explicit
        and setting("HARNESS_REPLY_SKIP_QUESTIONS", "1") not in ("0", "false", "no")
    ):
        if "?" in text or PLAN_RE.search(text.lower()):
            return "question for you"
    return None


def stop_reason(row):
    keys = [row["thread_id"], store.episode_key(row["thread_id"], row.get("ts"))]
    msg_ts = parse_time(row.get("ts"))
    for key in keys:
        if not key or not store.thread_paused(key):
            continue
        if store.paused_source(key) == "human":
            return "human active"
        since = store.paused_since(key)
        if since and msg_ts and msg_ts > since:
            store.set_thread_paused(key, False)
            log.info("auto-reopened %s after a new message", key)
            logsetup.event("auto_reopen", thread=row.get("thread_name"), key=key)
            continue
        return "thread stopped"
    return None


def skip_reply(row, reason, note=""):
    detail = f" {note}" if note else ""
    log.info("reply skip: %s%s (%s)", reason, detail, row["id"])
    logsetup.event("reply_skip", message_id=row["id"], reason=reason)
    store.save_skip(row["id"], row.get("thread_id"), reason)


@contextmanager
def typing_indicator(source, thread_id, enabled=True, interval=7.0):
    """Show the DM typing indicator while a reply is generated."""
    typing = getattr(source, "typing", None)
    if not enabled or not callable(typing):
        yield
        return
    stop = threading.Event()

    def keep_typing():
        while not stop.is_set():
            try:
                typing(thread_id)
            except Exception as exc:  # noqa: BLE001
                log.debug("typing ping failed: %s", str(exc)[:120])
            stop.wait(interval)

    worker = threading.Thread(target=keep_typing, daemon=True)
    worker.start()
    try:
        yield
    finally:
        stop.set()
        worker.join(timeout=3)


def maybe_reply(row, source, send, force=False):
    if not source or row.get("platform") not in REPLY_PLATFORMS:
        return
    if paused():
        skip_reply(row, "paused")
        return
    if row.get("is_group"):
        return
    episode = store.episode_key(row["thread_id"], row.get("ts"))
    hyper = store.thread_hyper(row["thread_id"])
    hyper_on = bool(hyper.get("enabled"))
    explicit = bool(
        store.thread_ai_enabled(row["thread_id"])
        or store.thread_ai_enabled(episode)
    )
    if not (
        replygen.reply_enabled(row.get("thread_name"))
        or store.thread_ai_enabled(row["thread_id"])
        or store.thread_ai_enabled(episode)
        or hyper_on
    ):
        return
    stop = stop_reason(row)
    if stop:
        skip_reply(row, stop)
        return
    if store.already_replied(row["id"]):
        return
    try:
        recent = json.loads(row.get("recent") or "[]")
    except ValueError:
        recent = []
    if hyper_on:
        rows = store.recent_thread_messages(row["thread_id"], 20)
        if rows:
            recent = [
                {
                    "who": "me" if item.get("is_me") else "them",
                    "ai": bool(item.get("is_ai")),
                    "text": item.get("text") or "",
                    "ts": item.get("ts") or "",
                }
                for item in rows
                if (item.get("text") or "").strip()
            ]
    if recent and recent[-1].get("who") == "me" and not recent[-1].get("ai") and not force:
        skip_reply(row, "user replied")
        return
    reason = block_reason(row, recent, hyper=hyper_on, override=explicit or force)
    if reason:
        skip_reply(row, reason)
        return
    if (
        recent
        and (recent[-1].get("text") or "").strip() != (row.get("text") or "").strip()
        and not force
    ):
        skip_reply(row, "superseded")
        return
    text = row.get("text") or ""
    if "http://" in text or "https://" in text:
        if setting("HARNESS_REPLY_LINKS", "1") in ("0", "false", "no"):
            skip_reply(row, "links disabled")
            return
    age = time.time() - parse_time(row.get("ts"))
    if age > float(setting("HARNESS_REPLY_MAX_AGE", "300")) and not force:
        skip_reply(row, "stale", f"{age:.0f}s")
        return
    last = store.last_reply(row["thread_id"])
    gap = float(setting("HARNESS_HYPER_MIN_GAP", "2")) if hyper_on else float(
        setting("HARNESS_REPLY_MIN_GAP", "20")
    )
    if last and time.time() - parse_time(last) < gap and not force:
        skip_reply(row, "thread gap")
        return
    if hyper_on:
        if store.replies_last_hour(row["thread_id"]) >= int(
            setting("HARNESS_HYPER_MAX_HOUR", "60")
        ) and not force:
            skip_reply(row, "hyper cap")
            return
    elif store.replies_last_hour(row["thread_id"]) >= int(
        setting("HARNESS_REPLY_MAX_HOUR", "12")
    ) and not force:
        skip_reply(row, "hourly cap")
        return

    with typing_indicator(source, row["thread_id"], enabled=send):
        clear_declined_goal(row)
        goal_ctx = store.goal_context(row["thread_id"])
        try:
            messages = replygen.generate(
                row,
                goal=goal_ctx,
                hyper=hyper_on,
            )
        except Exception as exc:  # noqa: BLE001
            log.error("reply generation failed for %s: %s",
                      row.get("thread_name"), str(exc)[:160])
            logsetup.event("reply_error", message_id=row["id"],
                           platform=row["platform"], thread=row.get("thread_name"),
                           error=str(exc)[:200])
            store.save_skip(row["id"], row["thread_id"], "model error")
            return False
        if not messages:
            return False
        if send:
            if paused():
                logsetup.event("reply_cancelled", message_id=row["id"],
                               thread=row.get("thread_name"), reason="paused")
                return
            if store.thread_paused(row["thread_id"]) or store.thread_paused(episode):
                logsetup.event("reply_cancelled", message_id=row["id"],
                               thread=row.get("thread_name"), reason="paused")
                return
            if not (
                replygen.reply_enabled(row.get("thread_name"))
                or store.thread_ai_enabled(row["thread_id"])
                or store.thread_ai_enabled(episode)
                or store.thread_hyper(row["thread_id"]).get("enabled")
            ):
                logsetup.event("reply_cancelled", message_id=row["id"],
                               thread=row.get("thread_name"), reason="ai off")
                return
            latest = store.latest_thread_message(row["thread_id"])
            if latest and parse_time(latest.get("ts")) > parse_time(row.get("ts")):
                logsetup.event("reply_cancelled", message_id=row["id"],
                               thread=row.get("thread_name"), reason="newer message")
                skip_reply(row, "superseded")
                return
            if store.already_replied(row["id"]):
                return
        joined = "\n".join(messages)
        log.info("DRAFT %s: %s", row["thread_name"], joined)
        logsetup.event("draft", message_id=row["id"], platform=row["platform"],
                       thread=row["thread_name"], text=joined)
        if not send:
            return

        if hyper_on:
            delay_min = float(setting("HARNESS_HYPER_DELAY_MIN", "0.8"))
            delay_max = float(setting("HARNESS_HYPER_DELAY_MAX", "1.8"))
        else:
            delay_min = float(setting("HARNESS_REPLY_DELAY_MIN", "1"))
            delay_max = float(setting("HARNESS_REPLY_DELAY_MAX", "4"))
        time.sleep(random.uniform(delay_min, delay_max))

    if paused():
        logsetup.event("reply_cancelled", message_id=row["id"],
                       thread=row.get("thread_name"), reason="paused")
        return False
    if store.thread_paused(row["thread_id"]) or store.thread_paused(episode):
        logsetup.event("reply_cancelled", message_id=row["id"],
                       thread=row.get("thread_name"), reason="paused")
        return False
    if not (
        replygen.reply_enabled(row.get("thread_name"))
        or store.thread_ai_enabled(row["thread_id"])
        or store.thread_ai_enabled(episode)
        or store.thread_hyper(row["thread_id"]).get("enabled")
    ):
        logsetup.event("reply_cancelled", message_id=row["id"],
                       thread=row.get("thread_name"), reason="ai off")
        return False
    latest = store.latest_thread_message(row["thread_id"])
    if latest and parse_time(latest.get("ts")) > parse_time(row.get("ts")):
        skip_reply(row, "superseded")
        return False

    reply_to = None
    if setting("HARNESS_REPLY_QUOTE", "1") not in ("0", "false", "no"):
        has_media = bool(row.get("media")) and row.get("media") != "{}"
        if time.time() - parse_time(row.get("ts")) > 90 or has_media:
            reply_to = str(row["id"]).split(":", 1)[-1]

    sent = []
    for index, text in enumerate(messages):
        try:
            result = source.send(row["thread_id"], text, reply_to=reply_to)
        except BrowserSessionLost as exc:
            log.error("send lost browser: %s", str(exc)[:180])
            logsetup.event("send_failed", message_id=row["id"], status="closed",
                           error=str(exc)[:200])
            store.save_reply(row["id"], row["thread_id"], joined, "error", ",".join(sent))
            raise
        reply_to = None
        if not result.get("ok"):
            log.error("send failed: %s %s", result.get("status"), result.get("error"))
            logsetup.event("send_failed", message_id=row["id"], status=result.get("status"),
                           error=result.get("error"))
            status = "sent" if sent else "error"
            store.save_reply(row["id"], row["thread_id"], joined, status, ",".join(sent))
            return False
        sent.append(str(result.get("id") or ""))
        store.add_sent_message(row["thread_id"], row.get("thread_name"), result.get("id"), text)
        if index + 1 < len(messages):
            try:
                typ = getattr(source, "typing", None)
                if callable(typ):
                    typ(row["thread_id"])
            except Exception:  # noqa: BLE001
                pass
            pause = (0.45, 1.1) if hyper_on else (0.9, 2.2)
            time.sleep(random.uniform(*pause))
    store.save_reply(row["id"], row["thread_id"], joined, "sent", ",".join(sent))
    log.info("SENT %s: %s", row["thread_name"], joined)
    logsetup.event("sent", message_id=row["id"], platform=row["platform"],
                   thread=row["thread_name"], text=joined, sent_ids=sent)
    if goal_ctx and goal_ctx.get("proactive_id"):
        store.advance_goal_step(goal_ctx["proactive_id"])
    if hyper_on:
        store.set_hot(row["thread_id"])
        turn = store.increment_hyper_turn(row["thread_id"])
        logsetup.event(
            "hyper_turn",
            thread_id=row["thread_id"],
            thread=row["thread_name"],
            turns=turn["turns"],
            ended=turn["ended"],
        )
        if turn["ended"]:
            log.info("HYPER ENDED %s at %s turns", row["thread_name"], turn["turns"])
    return True


def process_forced_replies(sources, send):
    """Answer the newest incoming message after an explicit resume."""
    if not sources or not send or paused():
        return 0
    sent = 0
    for item in store.pending_forced_replies():
        thread_id = item["thread_id"]
        source = source_for_thread(sources, thread_id)
        if not source:
            continue
        row = store.message_by_id(item["message_id"])
        latest = store.latest_incoming_message(thread_id)
        if latest and (not row or parse_time(latest.get("ts")) > parse_time(row.get("ts"))):
            row = latest
        if not row:
            store.clear_forced_reply(thread_id)
            continue
        if store.already_replied(row["id"]):
            store.clear_forced_reply(thread_id)
            continue
        log.info("FORCED REPLY %s: %s", row.get("thread_name"), (row.get("text") or "")[:70])
        logsetup.event("forced_reply", thread_id=thread_id,
                       thread=row.get("thread_name"), text=(row.get("text") or "")[:200])
        if maybe_reply(row, source, send, force=True):
            sent += 1
        store.clear_forced_reply(thread_id)
    return sent


def preflight(row):
    """Return a reason only when this message should not be triaged at all.

    Reply-only gates (lane off, pause, questions, direct replies, stale, gap,
    cap) run in maybe_reply. They must not suppress notification.
    """
    if row.get("platform") not in REPLY_PLATFORMS:
        return "not a reply platform"
    if row.get("is_group"):
        return "group thread"
    clear_declined_goal(row)
    if store.already_replied(row["id"]):
        return "already replied"
    try:
        recent = json.loads(row.get("recent") or "[]")
    except ValueError:
        recent = []
    if recent and recent[-1].get("who") == "me" and not recent[-1].get("ai"):
        return "user replied"
    if recent and (recent[-1].get("text") or "").strip() != (row.get("text") or "").strip():
        return "superseded"
    if human_active_in_thread(row["thread_id"], recent):
        return "you're in the thread"
    if replygen.is_closer(row.get("text") or ""):
        hyper = store.thread_hyper(row["thread_id"])
        if hyper.get("enabled"):
            store.stop_hyper(row["thread_id"], "closer")
        return "closer"
    return None


def process_pending(no_notify=False, send=False, sources=None, limit=6):
    rows = store.undecided(limit)
    for row in rows:
        reason = preflight(row)
        if reason:
            decision = {"priority": "casual", "notify": False, "reason": f"not analyzed: {reason}"}
            store.save_decision(row["id"], decision, "preflight")
            store.save_skip(row["id"], row["thread_id"], reason)
            log.info("SKIP %s %s: %s [%s]", row["platform"],
                     row["thread_name"] or row["thread_id"], (row["text"] or "")[:70], reason)
            logsetup.event("preflight", message_id=row["id"], platform=row["platform"],
                           thread=row["thread_name"], reason=reason)
            continue
        decision = triage.classify(row)
        store.save_decision(row["id"], decision, triage.MODEL)
        tag = "IMPORTANT" if decision["priority"] == "important" else decision["priority"].upper()
        log.info("%s %s %s: %s [%s]", tag, row["platform"], row["thread_name"] or row["thread_id"],
                 (row["text"] or "")[:70], decision["reason"][:60])
        logsetup.event("decision", message_id=row["id"], platform=row["platform"],
                       thread=row["thread_name"], sender=row["sender"],
                       text=(row["text"] or "")[:200], priority=decision["priority"],
                       reason=decision["reason"], notify=decision["notify"])
        source = next((s for s in (sources or []) if s.name == row["platform"]), None)
        if decision["priority"] == "important":
            if decision["notify"] and not no_notify and not store.already_notified(row["id"]):
                title = f"{row['platform']} · {row['thread_name'] or 'DM'}"
                body = f"{row['sender']}: {(row['text'] or '')[:110]}"
                notify.send(title, decision["reason"], body)
                store.mark_notified(row["id"], title, body)
        elif decision["priority"] == "casual":
            maybe_reply(row, source, send)
    return len(rows)


def send_proactive(sources, send):
    if not sources or not send or paused() or quiet_now():
        return 0
    for row in store.queued_proactive(2):
        source = source_for_thread(sources, row["thread_id"])
        if not source:
            continue
        if store.thread_paused(row["episode_id"]) or store.thread_paused(row["thread_id"]):
            store.set_proactive_status(row["id"], "cancelled", error="thread stopped")
            continue
        goal = store.standing_goal(row["thread_id"])
        if not goal or goal.get("status") != "active" or not goal.get("enabled"):
            store.set_proactive_status(row["id"], "cancelled", error="goal cleared")
            continue
        if (row.get("goal") or "") != (goal.get("goal") or ""):
            store.set_proactive_status(row["id"], "cancelled", error="goal changed")
            continue
        if not (
            replygen.reply_enabled(row["thread_name"])
            or store.thread_ai_enabled(row["thread_id"])
            or store.thread_ai_enabled(row["episode_id"])
        ):
            store.set_proactive_status(row["id"], "cancelled", error="lane off")
            continue
        created = parse_time(row["created_at"])
        if created and time.time() - created > 86400:
            store.set_proactive_status(row["id"], "cancelled", error="plan expired")
            continue
        latest = store.latest_thread_message(row["thread_id"])
        last = latest.get("ts") if latest else None
        if last and parse_time(last) > created:
            store.set_proactive_status(row["id"], "cancelled", error="conversation moved")
            continue
        quiet_min = float(setting("HARNESS_PROACTIVE_MIN_QUIET_MIN", "60"))
        if (
            not row.get("force_send")
            and last
            and time.time() - parse_time(last) < quiet_min * 60
        ):
            store.set_proactive_status(row["id"], "queued", error="thread active")
            log.info("PROACTIVE WAITING %s: thread active", row["thread_name"])
            logsetup.event("proactive_waiting", id=row["id"], thread=row["thread_name"],
                           reason="thread active")
            continue
        result = source.send(row["thread_id"], row["message"])
        if not result.get("ok"):
            store.set_proactive_status(row["id"], "error", error=str(result.get("error") or "send failed"))
            log.error("proactive send failed: %s", result.get("error"))
            logsetup.event("proactive_failed", id=row["id"], error=result.get("error"))
            continue
        sent_id = str(result.get("id") or "")
        store.set_proactive_status(row["id"], "sent", sent_id=sent_id)
        store.add_sent_message(row["thread_id"], row["thread_name"], sent_id, row["message"])
        store.save_reply(f"proactive:{row['id']}", row["thread_id"], row["message"], "sent", sent_id)
        log.info("PROACTIVE SENT %s: %s", row["thread_name"], row["message"])
        logsetup.event("proactive_sent", id=row["id"], thread=row["thread_name"], text=row["message"])
        if setting("HARNESS_GOAL_HYPER", "1") not in ("0", "false", "no"):
            goal = store.standing_goal(row["thread_id"])
            if goal and goal.get("status") == "active" and goal.get("enabled"):
                store.set_thread_hyper(row["thread_id"], True, 24, 30, 6, 60)
                store.set_hot(row["thread_id"])
                log.info("HYPER START %s after goal opener", row["thread_name"])
                logsetup.event("hyper_started", thread_id=row["thread_id"],
                               thread=row["thread_name"], reason="goal opener")
        return 1
    return 0


def hyper_followup(sources, send):
    """Send one short nudge when the other person goes quiet in hyper."""
    if not sources or not send or paused():
        return 0
    thread = store.hyper_thread()
    if not thread:
        return 0
    source = source_for_thread(sources, thread)
    if not source:
        return 0
    hyper = store.thread_hyper(thread)
    if not hyper.get("enabled") or hyper.get("turns", 0) <= 0:
        return 0
    if hyper.get("followups", 0) >= hyper.get("max_followups", 2):
        return 0
    last = store.latest_thread_message(thread)
    if not last or not last.get("is_ai"):
        return 0
    last_ai = hyper.get("last_ai_at") or store.last_reply(thread)
    last_ai_ts = parse_time(last_ai)
    if not last_ai_ts:
        return 0
    idle = time.time() - last_ai_ts
    wait = float(hyper.get("followup_seconds", 60)) * (
        int(hyper.get("followups") or 0) + 1
    )
    if idle < wait:
        return 0

    recent = [
        {
            "who": "me" if row.get("is_me") else "them",
            "ai": bool(row.get("is_ai")),
            "text": row.get("text") or "",
            "ts": row.get("ts") or "",
        }
        for row in store.recent_thread_messages(thread, 20)
        if (row.get("text") or "").strip()
    ]
    name = last.get("thread_name") or ""
    row = {
        "thread_name": name,
        "text": "",
        "recent": json.dumps(recent),
    }
    goal_ctx = store.goal_context(thread)
    with typing_indicator(source, thread):
        try:
            messages = replygen.generate(
                row, goal=goal_ctx, hyper=True, followup=True
            )
        except Exception as exc:  # noqa: BLE001
            log.warning("hyper follow-up generation failed: %s", str(exc)[:160])
            return 0
        text = (messages or [""])[0].strip()
        if not text:
            return 0
        time.sleep(random.uniform(0.6, 1.4))
    result = source.send(thread, text)
    if not result.get("ok"):
        log.error("hyper follow-up send failed: %s %s",
                  result.get("status"), result.get("error"))
        logsetup.event("hyper_followup_failed", thread_id=thread,
                       thread=name, error=str(result.get("error") or "send failed"))
        return 0
    store.add_sent_message(thread, name, result.get("id"), text)
    marker = f"hyper-followup:{thread}:{int(time.time())}"
    store.save_reply(marker, thread, text, "sent", str(result.get("id") or ""))
    if goal_ctx and goal_ctx.get("proactive_id"):
        store.advance_goal_step(goal_ctx["proactive_id"])
    turn = store.increment_hyper_followup(thread)
    log.info("HYPER FOLLOW-UP %s: %s", name, text)
    logsetup.event(
        "hyper_followup", thread_id=thread, thread=name, text=text,
        turns=turn["turns"], followups=turn["followups"], ended=turn["ended"],
    )
    if turn["ended"]:
        log.info("HYPER ENDED %s at %s turns", name, turn["turns"])
    return 1


def outbound_queue_enabled():
    raw = setting("HARNESS_OUTBOUND_QUEUE", "0")
    return str(raw).strip().lower() not in ("0", "false", "no", "")


def fail_outbound(row, error):
    error = str(error or "send failed")[:500]
    store.set_outbound_error(row["id"], error)
    log.warning("OUTBOUND FAILED %s: %s", row.get("thread_name") or row.get("thread_id"), error)
    logsetup.event(
        "outbound_failed",
        id=row["id"],
        thread_id=row.get("thread_id") or "",
        thread=row.get("thread_name") or "",
        approval_id=row.get("approval_id") or "",
        error=error[:300],
    )


def send_outbound(sources, send):
    """Send at most one approved outbound message from the queue."""
    if not outbound_queue_enabled():
        return 0
    if not send or paused():
        return 0
    for _ in range(50):
        pending = store.pending_outbound(1)
        if not pending:
            return 0
        row = pending[0]
        row_id = row["id"]
        thread_id = row["thread_id"]
        thread_name = store.thread_name_for(thread_id)
        if not thread_name:
            fail_outbound(row, "unknown thread")
            continue
        if store.thread_is_group(thread_id, thread_name):
            fail_outbound(row, "group thread")
            continue
        approval_id = str(row.get("approval_id") or "").strip()
        if store.thread_paused(thread_id):
            if not (row.get("force") and approval_id):
                fail_outbound(row, "thread paused")
                continue
        approval_ok, approval_reason = store.verify_agent_approval(
            approval_id, thread_id, row["message"]
        )
        if not approval_ok:
            fail_outbound(row, f"approval invalid: {approval_reason}")
            continue
        source = source_for_thread(sources, thread_id)
        if not source:
            fail_outbound(row, "no source")
            continue
        if not store.set_outbound_sending(row_id):
            continue
        message = row["message"]
        try:
            result = source.send(thread_id, message)
        except Exception as exc:  # noqa: BLE001
            fail_outbound(row, str(exc) or "send failed")
            return 0
        if not isinstance(result, dict):
            result = {"ok": False, "error": "send returned invalid result"}
        if not result.get("ok"):
            error = result.get("error") or result.get("status") or "send failed"
            fail_outbound(row, str(error))
            return 0
        sent_id = str(result.get("id") or "")
        store.set_outbound_sent(row_id, sent_id)
        store.add_sent_message(thread_id, thread_name, sent_id, message)
        store.save_reply(f"outbound:{row_id}", thread_id, message, "sent", sent_id)
        log.info("OUTBOUND SENT %s: %s", thread_name or thread_id, message)
        logsetup.event(
            "outbound_sent",
            id=row_id,
            thread_id=thread_id,
            thread=thread_name,
            approval_id=str(row.get("approval_id") or ""),
            external_id=sent_id,
            text=message,
        )
        return 1
    return 0


def active_conversation():
    try:
        if store.hyper_thread():
            return True
        if store.recent_ai_reply(int(setting("HARNESS_ACTIVE_WINDOW", "600"))):
            return True
        if store.hot_thread():
            return True
        seen = store.get_state("dashboard:thread")
        if seen:
            return time.time() - parse_time(seen) < 120
    except Exception:
        return False
    return False


def quiet_now():
    try:
        start = float(setting("HARNESS_QUIET_START", "1"))
        end = float(setting("HARNESS_QUIET_END", "7.5"))
    except ValueError:
        return False
    hour = datetime.now().hour + datetime.now().minute / 60
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


def run_sources(sources, args):
    global PRESENCE_SOURCES
    if not sources:
        log.error("no sources selected")
        return
    PRESENCE_SOURCES = list(sources)
    names = ", ".join(source.name for source in sources)
    if args.login:
        log.info("log into %s in the open window(s); waiting up to 10 minutes", names)
        publish_heartbeat(state="login")
        log.info("login complete" if wait_login(sources) else "login not complete")
        return

    publish_heartbeat(state="login")
    if not wait_login(sources, timeout=int(setting("HARNESS_LOGIN_WAIT", "600"))):
        log.warning("login still needed; leave the window(s) open and run again")
        publish_heartbeat(state="login_needed", last_error="login needed", last_error_at=utc_now())
        return

    refresh_presence(sources, force=True)

    if args.once:
        for source in sources:
            publish_heartbeat(state="polling", source=source.name)
            result = source.poll()
            commit_poll(result)
            log.info("%s: %s new", source.name, len(result.get("messages", [])))
            logsetup.event("poll", source=source.name, new=len(result.get("messages", [])), mode="once")
            publish_heartbeat(state="polling", source=source.name, last_poll_ok_at=utc_now(),
                              last_error="", last_error_at="", error_streak=0, retry_at="")
        process_forced_replies(sources, args.send)
        process_pending(args.no_notify, args.send, sources)
        send_proactive(sources, args.send)
        send_outbound(sources, args.send)
        log.info("stats %s", json.dumps(store.stats()))
        return

    last_break = time.time()
    backoff_until = 0
    was_paused = False
    was_fast = False
    login_failures = {}
    while True:
        presence_tick()
        if paused():
            if not was_paused:
                log.info("paused via dashboard")
                logsetup.event("paused", source="dashboard")
                publish_heartbeat(state="paused", retry_at="")
            was_paused = True
            time.sleep(5)
            continue
        if was_paused:
            log.info("resumed from dashboard pause")
            logsetup.event("resumed", source="dashboard")
            publish_heartbeat(state="polling")
            was_paused = False
        poll_now = poll_requested()
        if time.time() < backoff_until and not poll_now:
            publish_heartbeat(state="backoff", retry_at=utc_at(backoff_until))
            nap(30)
            continue
        if quiet_now() and not store.hyper_thread() and not poll_now:
            publish_heartbeat(state="quiet", retry_at=utc_at(time.time() + 240))
            nap(240, interrupt=False)
            continue
        source = random.choice(sources)
        try:
            publish_heartbeat(state="polling", source=source.name, retry_at="")
            if poll_now:
                store.set_state("dashboard:poll", "")
            result = source.poll()
            if not result.get("login"):
                streak = int(HEARTBEAT.get("error_streak") or 0) + 1
                failures = login_failures.get(source.name, 0) + 1
                login_failures[source.name] = failures
                log.warning("%s: login needed (%s)", source.name, failures)
                publish_heartbeat(state="degraded", source=source.name,
                                  last_error=f"{source.name}: login needed",
                                  last_error_at=utc_now(), error_streak=streak,
                                  retry_at=utc_at(time.time() + 60))
                if hasattr(source, "page") and failures >= 3:
                    raise BrowserSessionLost(f"{source.name}: login or session lost")
                nap(60, interrupt=False)
                continue
            login_failures.pop(source.name, None)
            new = result.get("messages", [])
            commit_poll(result)
            if new:
                log.info("%s: %s new", source.name, len(new))
            logsetup.event("poll", source=source.name, new=len(new))
            publish_heartbeat(state="polling", source=source.name,
                              last_poll_ok_at=utc_now(), last_error="",
                              last_error_at="", error_streak=0, retry_at="")
            process_forced_replies(sources, args.send)
            process_pending(args.no_notify, args.send, sources)
            send_proactive(sources, args.send)
            hyper_followup(sources, args.send)
            send_outbound(sources, args.send)
        except BrowserSessionLost:
            raise
        except Exception as exc:  # noqa: BLE001
            if is_closed_error(exc):
                raise BrowserSessionLost(str(exc)) from exc
            text = str(exc)
            streak = int(HEARTBEAT.get("error_streak") or 0) + 1
            log.exception("%s: error %s", source.name, text[:180])
            logsetup.event("error", source=source.name, error=text[:300])
            if "429" in text or "403" in text:
                minutes = random.uniform(30, 75)
                backoff_until = time.time() + minutes * 60
                publish_heartbeat(state="backoff", source=source.name,
                                  last_error=text[:300], last_error_at=utc_now(),
                                  error_streak=streak, retry_at=utc_at(backoff_until))
                log.warning("backoff %.0f min", minutes)
            else:
                wait = random.uniform(45, 90)
                publish_heartbeat(state="backoff", source=source.name,
                                  last_error=text[:300], last_error_at=utc_now(),
                                  error_streak=streak, retry_at=utc_at(time.time() + wait))
                nap(wait, interrupt=False)

        for ended in store.expire_hyper_sessions():
            log.info("HYPER ENDED %s (limit)", ended)
            logsetup.event("hyper_ended", thread_id=ended, reason="limit")
        fast = active_conversation()
        if fast != was_fast:
            log.info("poll mode: %s", "active conversation" if fast else "normal")
            was_fast = fast
        if not fast and time.time() - last_break > random.uniform(3000, 6000):
            pause = random.uniform(360, 1080)
            log.info("long break %.0f min", pause / 60)
            publish_heartbeat(state="break", retry_at=utc_at(time.time() + pause))
            nap(pause)
            last_break = time.time()
            continue

        if fast and store.hyper_thread():
            delay = random.uniform(
                float(setting("HARNESS_HYPER_INTERVAL_MIN", "2")),
                float(setting("HARNESS_HYPER_INTERVAL_MAX", "4")),
            )
        elif fast:
            delay = random.uniform(
                float(setting("HARNESS_ACTIVE_INTERVAL_MIN", "3")),
                float(setting("HARNESS_ACTIVE_INTERVAL_MAX", "6")),
            )
        else:
            delay = random.uniform(args.interval_min, args.interval_max)
            if random.random() < 0.2:
                delay += random.uniform(30, 90)
        publish_heartbeat(state="sleeping", retry_at=utc_at(time.time() + delay))
        nap(delay)


@contextmanager
def browser_sources(wanted, args, fake):
    with sync_playwright() as pw:
        insta_ctx = discord_ctx = None
        try:
            insta_ctx = launch(pw, "instagram") if "instagram" in wanted else None
            discord_ctx = launch(pw, "discord") if "discord" in wanted else None
            insta = InstagramSource(insta_ctx, args.lookback) if insta_ctx else None
            discord = DiscordSource(discord_ctx, args.lookback) if discord_ctx else None
            yield [source for source in (insta, discord, fake) if source]
        finally:
            for ctx in (insta_ctx, discord_ctx):
                if not ctx:
                    continue
                try:
                    ctx.close()
                except Exception:
                    pass


def run_browser_loop(open_sources, args, runner=run_sources, sleep=time.sleep):
    delay = 2
    while True:
        started = time.time()
        try:
            with open_sources() as sources:
                runner(sources, args)
            return
        except Exception as exc:  # noqa: BLE001
            if not isinstance(exc, BrowserSessionLost) and not is_closed_error(exc):
                raise
            if time.time() - started > 300:
                delay = 2
            restarts = int(HEARTBEAT.get("browser_restarts") or 0) + 1
            streak = int(HEARTBEAT.get("error_streak") or 0) + 1
            log.error("browser session lost: %s; relaunching in %ss", str(exc)[:180], delay)
            logsetup.event("browser_restart", error=str(exc)[:300], delay=delay)
            publish_heartbeat(state="recovering", source="browser",
                              browser_restarts=restarts, error_streak=streak,
                              last_error=str(exc)[:300], last_error_at=utc_now(),
                              retry_at=utc_at(time.time() + delay))
            sleep(delay)
            delay = min(delay * 2, 60)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true", help="open the selected profiles and wait for login")
    ap.add_argument("--once", action="store_true", help="poll the selected sources once, classify, exit")
    ap.add_argument("--platforms", default=setting("HARNESS_PLATFORMS", "discord"),
                    help="comma-separated sources: discord,instagram,fake (default: discord)")
    ap.add_argument("--no-notify", action="store_true")
    ap.add_argument("--send", action="store_true", help="actually send casual replies; default dry-run")
    ap.add_argument("--interval-min", type=float, default=75)
    ap.add_argument("--interval-max", type=float, default=210)
    ap.add_argument("--lookback", type=int, default=30, help="minutes to backfill on first run")
    ap.add_argument("--log-level", default=setting("HARNESS_LOG_LEVEL", "INFO"))
    args = ap.parse_args()

    load_env()
    logsetup.setup(args.log_level)
    store.init()
    recovered = store.recover_outbound_sending()
    if recovered:
        log.info("outbound: marked %s interrupted sending row(s) error", recovered)
        logsetup.event("outbound_recovered", count=recovered)
    pidfile = pid_path()
    pidfile.parent.mkdir(parents=True, exist_ok=True)
    pidfile.write_text(str(os.getpid()))
    publish_heartbeat(state="starting")
    lanes = sorted(replygen.allowed_lanes())
    store.set_state("reply:lanes", ",".join(lanes))
    log.info("reply lanes: %s", ", ".join(lanes) or "none")

    wanted = {part.strip() for part in args.platforms.replace(" ", ",").split(",") if part.strip()}
    if not wanted:
        wanted = {"discord"}
    log.info("startup platforms=%s send=%s lookback=%smin quiet=%s-%s", ",".join(sorted(wanted)),
             args.send, args.lookback, setting("HARNESS_QUIET_START", "1"), setting("HARNESS_QUIET_END", "7.5"))
    logsetup.event("startup", platforms=sorted(wanted), send=args.send, lookback=args.lookback,
                   quiet_start=setting("HARNESS_QUIET_START", "1"),
                   quiet_end=setting("HARNESS_QUIET_END", "7.5"))

    fake = FakeSource(args.lookback) if "fake" in wanted else None
    browser = bool(wanted & {"discord", "instagram"})
    try:
        if not browser:
            if not fake:
                log.error("no sources selected")
                return
            run_sources([fake], args)
            return
        if sync_playwright is None:
            log.error("playwright is not installed; use --platforms fake for local tests")
            return
        open_sources = lambda: browser_sources(wanted, args, fake)
        run_browser_loop(open_sources, args)
    finally:
        try:
            pid_path().unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    main()
