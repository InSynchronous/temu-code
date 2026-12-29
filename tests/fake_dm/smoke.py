#!/usr/bin/env python3
"""Process-level smoke test for the DM harness.

Starts a fake DM service, a fake OpenAI-compatible model, the real dashboard,
and the real harness loop against a temp SQLite database. No Discord, no live
model, no Playwright.

Run:
    harness/.venv/bin/python tests/fake_dm/smoke.py

Exit code is non-zero if any scenario fails.
"""

import argparse
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "harness"
FAKE = ROOT / "tests" / "fake_dm"
LANES = ("roger", "mynameisegg", "tomatofu", "pivonka", "imnotthatsmart")


def harness_python():
    candidate = HARNESS / ".venv" / "bin" / "python"
    return str(candidate) if candidate.exists() else sys.executable


def iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for(fn, timeout=20, interval=0.1, what="condition", procs=()):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        for name, proc in procs:
            if proc.poll() is not None:
                raise RuntimeError(f"{name} exited with code {proc.returncode}")
        try:
            value = fn()
        except (urllib.error.URLError, TimeoutError, ConnectionError, sqlite3.Error, OSError) as exc:
            last = exc
        except Exception as exc:  # noqa: BLE001
            last = exc
        else:
            if value:
                return value
        time.sleep(interval)
    detail = f"; last error: {last}" if last else ""
    raise AssertionError(f"timeout after {timeout}s waiting for {what}{detail}")


def http_json(method, url, payload=None, timeout=20):
    data = None
    headers = {"Accept": "application/json"}
    if method.upper() == "POST":
        headers["Content-Type"] = "application/json"
    if payload is not None:
        data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)


class Check:
    def __init__(self):
        self.results = []
        self.notes = []

    def __call__(self, name, condition, detail=""):
        if not condition:
            raise AssertionError(f"{name}: {detail}" if detail else name)

    def note(self, text):
        self.notes.append(text)
        print(f"NOTE  {text}")

    def record(self, status, name, detail=""):
        self.results.append((status, name, detail))
        print(f"{status:4}  {name}" + (f"  -- {detail}" if detail else ""))

    def scenario(self, name, fn, ctx):
        print(f"\n-- {name}")
        try:
            fn(ctx, self)
        except Exception as exc:  # noqa: BLE001
            self.record("FAIL", name, f"{type(exc).__name__}: {exc}")
            traceback.print_exc(limit=4)
        else:
            self.record("PASS", name)

    def failed(self):
        return [item for item in self.results if item[0] == "FAIL"]


class Service:
    def __init__(self, name, proc, handle, port, log):
        self.name = name
        self.proc = proc
        self.handle = handle
        self.port = port
        self.log = log

    def stop(self):
        if self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                try:
                    self.proc.kill()
                except OSError:
                    pass
        try:
            self.handle.close()
        except OSError:
            pass


class Context:
    def __init__(self, temp, keep):
        self.temp = temp
        self.keep = keep
        self.db = temp / "harness.db"
        self.logs = temp / "logs"
        self.bin = temp / "bin"
        self.notify_log = temp / "notifications.log"
        self.dm = None
        self.model = None
        self.dashboard = None
        self.harness = None
        self.dashboard_url = ""
        self.dm_url = ""
        self.model_url = ""
        self.store = None

    def procs(self):
        return [
            (item.name, item.proc) for item in
            (self.harness, self.dashboard, self.model, self.dm) if item
        ]

    def services(self):
        return [item for item in (self.harness, self.dashboard, self.model, self.dm) if item]


def start_service(ctx, name, cmd, env):
    log = ctx.temp / f"{name}.log"
    handle = log.open("w")
    proc = subprocess.Popen(
        cmd, cwd=str(ROOT), env=env, stdout=handle, stderr=subprocess.STDOUT, text=True,
    )
    port_file = ctx.temp / f"{name}.port"
    if "--port-file" in cmd:
        wait_for(
            lambda: port_file.exists() and port_file.read_text().strip(),
            timeout=15, what=f"{name} port file", procs=[(name, proc)],
        )
    port = int(port_file.read_text().strip()) if port_file.exists() else 0
    service = Service(name, proc, handle, port, log)
    wait_for(
        lambda: http_json("GET", f"http://127.0.0.1:{port}/health").get("ok"),
        timeout=15, what=f"{name} health", procs=[(name, proc)],
    )
    return service


def tail(path, lines=80):
    try:
        rows = Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return []
    return rows[-lines:]


def event_count(ctx, name):
    path = ctx.logs / "events.jsonl"
    if not path.exists():
        return 0
    return sum(1 for line in path.read_text(errors="replace").splitlines() if f'"event": "{name}"' in line)


class Api:
    def __init__(self, ctx):
        self.ctx = ctx

    def __call__(self, method, path, payload=None, timeout=25):
        return http_json(method, f"{self.ctx.dashboard_url}{path}", payload, timeout=timeout)


def dm_get(ctx, path):
    return http_json("GET", f"{ctx.dm_url}{path}")


def dm_post(ctx, path, payload):
    return http_json("POST", f"{ctx.dm_url}{path}", payload)


def dm_inject(ctx, slug, text, ts=None, reply_to=None):
    payload = {"thread_id": slug, "text": text}
    if ts:
        payload["ts"] = ts
    if reply_to:
        payload["reply_to"] = reply_to
    return dm_post(ctx, "/control/incoming", payload)["message"]


def dm_human(ctx, slug, text):
    return dm_post(ctx, "/control/outgoing", {
        "thread_id": slug, "text": text, "ai": False, "author": "You",
    })["message"]


def dm_outbox(ctx, slug=None):
    query = f"?{urlencode({'thread_id': slug})}" if slug else ""
    return dm_get(ctx, f"/control/outbox{query}")["items"]


def ai_outbox(ctx, slug):
    return [item for item in dm_outbox(ctx, slug) if item.get("ai")]


def wait_outbox(ctx, slug, minimum=1, contains=None, timeout=25):
    def check():
        items = ai_outbox(ctx, slug)
        if len(items) < minimum:
            return None
        if contains and not any(contains in (item.get("text") or "") for item in items):
            return None
        return items
    return wait_for(check, timeout=timeout, what=f"{slug} outbox >= {minimum}", procs=ctx.procs())


def db_rows(ctx, sql, args=()):
    conn = sqlite3.connect(ctx.db, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, args)]
    finally:
        conn.close()


def db_one(ctx, sql, args=()):
    rows = db_rows(ctx, sql, args)
    return rows[0] if rows else None


def wait_db(ctx, sql, args=(), what="database row", timeout=25):
    return wait_for(lambda: db_one(ctx, sql, args), timeout=timeout, what=what,
                    procs=ctx.procs())


def wait_db_match(ctx, sql, args=(), predicate=lambda row: True, what="database row", timeout=25):
    def check():
        row = db_one(ctx, sql, args)
        return row if row and predicate(row) else None
    return wait_for(check, timeout=timeout, what=what, procs=ctx.procs())


def wait_decision(ctx, raw_id, timeout=25):
    return wait_db(
        ctx,
        "select * from decisions where message_id = ?",
        (f"fake:{raw_id}",),
        what=f"decision for {raw_id}",
        timeout=timeout,
    )


def wait_thread_message(ctx, raw_id, timeout=25):
    return wait_db(
        ctx,
        "select * from thread_messages where id = ?",
        (raw_id,),
        what=f"thread message {raw_id}",
        timeout=timeout,
    )


def notify_rows(ctx):
    path = ctx.notify_log
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(errors="replace").splitlines():
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def wait_notify(ctx, text, timeout=25):
    def check():
        rows = [row for row in notify_rows(ctx) if text[:40] in (row.get("body") or "")]
        return rows or None
    return wait_for(check, timeout=timeout, what=f"notification for {text[:30]!r}",
                    procs=ctx.procs())


def assert_notified(ctx, raw_id, text, thread_label=""):
    message_id = f"fake:{raw_id}"
    decision = wait_decision(ctx, raw_id)
    assert decision["priority"] == "important", decision
    assert decision["notify"] == 1, decision
    assert not (decision.get("reason") or "").startswith("not analyzed:"), decision
    assert decision.get("model") != "preflight", decision
    row = wait_db(
        ctx,
        "select * from notifications where message_id = ?",
        (message_id,),
        what=f"notification row for {raw_id}",
    )
    if thread_label:
        assert thread_label in (row.get("body") or ""), row
    logs = wait_notify(ctx, text)
    return decision, row, logs


def fixture_thread(ctx, slug, name, rows):
    """rows: [(who, text, minutes_ago)], who is 'them' or 'me'."""
    dm_post(ctx, "/control/thread", {"id": slug, "name": name})
    base = datetime.now(timezone.utc)
    batch = []
    for index, (who, text, minutes) in enumerate(rows, 1):
        batch.append({
            "id": f"fixture-{slug}-{index}",
            "thread_id": f"fake:{slug}",
            "thread_name": name,
            "author_id": "me" if who == "me" else f"u:{slug}",
            "author": "You" if who == "me" else name,
            "text": text,
            "ts": iso(base - timedelta(minutes=minutes)),
            "is_me": who == "me",
            "is_ai": False,
        })
    ctx.store.save_thread_messages(batch)


def reset_controls(ctx, api):
    api("POST", "/api/pause", {"paused": False})
    for lane in LANES:
        api("POST", "/api/lane", {"lane": lane, "enabled": True})
    api("POST", "/api/personas/activate", {"key": "ahsan"})


def ensure_lane(ctx, api, lane, enabled):
    item = api("POST", "/api/lane", {"lane": lane, "enabled": enabled})
    assert item["enabled"] is enabled, item


def wait_alive(ctx):
    for name, proc in ctx.procs():
        if proc.poll() is not None:
            raise AssertionError(f"{name} exited with code {proc.returncode}")


def scenario_casual(ctx, reporter):
    thread = "roger"
    before = len(ai_outbox(ctx, thread))
    message = dm_inject(ctx, thread, "lol that clip was insane")
    items = wait_outbox(ctx, thread, minimum=before + 1)
    assert items[-1]["text"] == "lol yeah", f"unexpected reply {items[-1]['text']!r}"
    decision = wait_decision(ctx, message["id"])
    assert decision["priority"] == "casual", decision


def scenario_question(ctx, reporter):
    thread = "mynameisegg"
    thread_id = f"fake:{thread}"
    turned = Api(ctx)("POST", "/api/thread", {"thread_id": thread_id, "ai": True})
    assert turned["ai"] is True, turned
    before = len(ai_outbox(ctx, thread))
    message = dm_inject(ctx, thread, "did you finish the ps5 thing?")
    items = wait_outbox(ctx, thread, minimum=before + 1)
    assert items[-1]["text"] == "yeah probably", f"unexpected reply {items[-1]['text']!r}"
    decision = wait_decision(ctx, message["id"])
    assert decision["priority"] == "casual", decision


def scenario_important(ctx, reporter):
    thread = "tomatofu"
    before = len(ai_outbox(ctx, thread))
    text = "can you pick me up at 8? [important]"
    message = dm_inject(ctx, thread, text)
    decision, notified, logs = assert_notified(ctx, message["id"], text)
    assert "question for you" not in (decision["reason"] or ""), decision
    time.sleep(2)
    assert len(ai_outbox(ctx, thread)) == before, "important question got a reply"
    replied = db_one(ctx, "select * from replies where incoming_id = ?", (f"fake:{message['id']}",))
    assert not replied, replied


def scenario_direct_reply(ctx, reporter):
    api = Api(ctx)
    thread = "direct-reply"
    thread_id = f"fake:{thread}"
    reset_controls(ctx, api)
    fixture_thread(ctx, thread, "Roger Direct", [
        ("them", "yo", 200), ("me", "sup", 195),
    ])
    human = dm_human(ctx, thread, "yo im here")
    wait_db_match(
        ctx,
        "select paused, source from thread_controls where thread_id = ?",
        (thread_id,),
        predicate=lambda row: row["paused"] == 1 and row["source"] == "human",
        what="direct reply thread paused",
    )
    text = "can you call me back? [important]"
    message = dm_inject(ctx, thread, text, reply_to=human["id"])
    stored = wait_db(
        ctx,
        "select reply_to_me, reply_to_author from messages where id = ?",
        (f"fake:{message['id']}",),
        what="direct reply metadata",
    )
    assert stored["reply_to_me"] == 1, stored
    decision = wait_decision(ctx, message["id"])
    assert decision["priority"] == "casual", decision
    assert decision.get("model") == "preflight", decision
    assert "you're in the thread" in (decision.get("reason") or ""), decision
    notified = db_one(ctx, "select * from notifications where message_id = ?", (f"fake:{message['id']}",))
    assert not notified, notified
    time.sleep(2)
    assert not ai_outbox(ctx, thread), "direct reply got an auto-reply"
    replied = db_one(ctx, "select * from replies where incoming_id = ?", (f"fake:{message['id']}",))
    assert not replied, replied


def scenario_important_lane_off(ctx, reporter):
    api = Api(ctx)
    thread = "lane-off-important"
    thread_id = f"fake:{thread}"
    reset_controls(ctx, api)
    fixture_thread(ctx, thread, "Tomatofu Lane", [
        ("them", "yo", 210), ("me", "sup", 205),
    ])
    ensure_lane(ctx, api, "tomatofu", False)
    try:
        before = len(ai_outbox(ctx, thread))
        text = "can you bring the charger? [important]"
        message = dm_inject(ctx, thread, text)
        decision, notified, logs = assert_notified(ctx, message["id"], text)
        assert "lane off" not in (decision["reason"] or ""), decision
        time.sleep(2)
        assert len(ai_outbox(ctx, thread)) == before, "lane-off important message got a reply"
        replied = db_one(ctx, "select * from replies where incoming_id = ?",
                         (f"fake:{message['id']}",))
        assert not replied, replied
    finally:
        ensure_lane(ctx, api, "tomatofu", True)


def scenario_lane_gate(ctx, reporter):
    api = Api(ctx)
    thread = "tomatofu"
    ensure_lane(ctx, api, "tomatofu", False)
    before = len(ai_outbox(ctx, thread))
    blocked = dm_inject(ctx, thread, "that was tuff")
    wait_decision(ctx, blocked["id"])
    time.sleep(2)
    assert len(ai_outbox(ctx, thread)) == before, "disarmed lane still replied"
    ensure_lane(ctx, api, "tomatofu", True)
    sent = dm_inject(ctx, thread, "ok that was actually tuff")
    items = wait_outbox(ctx, thread, minimum=before + 1)
    assert items[-1]["text"] == "lol yeah", items[-1]
    wait_decision(ctx, sent["id"])


def scenario_human_pause(ctx, reporter):
    api = Api(ctx)
    thread = "pivonka"
    thread_id = f"fake:{thread}"
    reset_controls(ctx, api)
    hyper = api("POST", "/api/hyper", {
        "thread_id": thread_id, "enabled": True,
        "max_turns": 4, "max_minutes": 10, "max_followups": 0, "followup_seconds": 60,
    })["hyper"]
    assert hyper["enabled"] is True, hyper
    before = len(ai_outbox(ctx, thread))
    dm_inject(ctx, thread, "yo")
    wait_outbox(ctx, thread, minimum=before + 1, contains="hyper:ok")
    wait_db(ctx, "select hyper_turns from thread_controls where thread_id = ? and hyper = 1",
            (thread_id,), what="first hyper turn")
    snapshot = len(ai_outbox(ctx, thread))
    dm_human(ctx, thread, "yo im here")
    paused = wait_db_match(
        ctx,
        "select paused, source, hyper from thread_controls where thread_id = ?",
        (thread_id,),
        predicate=lambda row: row["paused"] == 1 and row["source"] == "human" and row["hyper"] == 0,
        what="human pause",
    )
    assert paused["paused"] == 1 and paused["source"] == "human", paused
    assert paused["hyper"] == 0, paused
    time.sleep(2)
    assert len(ai_outbox(ctx, thread)) == snapshot, "AI sent after a human message"


def scenario_hyper_limit(ctx, reporter):
    api = Api(ctx)
    thread = "hyperlimit"
    thread_id = f"fake:{thread}"
    reset_controls(ctx, api)
    fixture_thread(ctx, thread, "Tomatofu Hyper", [
        ("them", "yo", 190), ("me", "sup", 185), ("them", "nm u", 180),
    ])
    hyper = api("POST", "/api/hyper", {
        "thread_id": thread_id, "enabled": True,
        "max_turns": 2, "max_minutes": 10, "max_followups": 0, "followup_seconds": 60,
    })["hyper"]
    assert hyper["enabled"] is True, hyper
    before = len(ai_outbox(ctx, thread))
    dm_inject(ctx, thread, "yo")
    wait_outbox(ctx, thread, minimum=before + 1, contains="hyper:ok")
    dm_inject(ctx, thread, "yoo")
    wait_outbox(ctx, thread, minimum=before + 2, contains="hyper:ok")
    stopped = wait_db_match(
        ctx,
        "select hyper from thread_controls where thread_id = ?",
        (thread_id,),
        predicate=lambda row: row["hyper"] == 0,
        what="hyper limit stop",
    )
    assert stopped["hyper"] == 0, stopped


def scenario_goal(ctx, reporter):
    api = Api(ctx)
    thread = "goal-roger"
    thread_id = f"fake:{thread}"
    reset_controls(ctx, api)
    fixture_thread(ctx, thread, "Roger Goal", [
        ("them", "yo", 190), ("me", "sup", 185), ("them", "nm u", 180),
    ])
    goal = "invite roger to the museum saturday"
    planned = api("POST", "/api/proactive/plan", {
        "thread_id": thread_id, "goal": goal, "mode": "watch",
        "queue": True, "force": True,
    })
    item = planned["item"]
    assert item and item["status"] == "queued", item
    assert "museum" in (item.get("plan") or "").lower(), item
    assert planned["standing"]["status"] == "active", planned.get("standing")

    opener = wait_outbox(ctx, thread, minimum=1, contains="u around")
    assert opener[-1]["text"] == "u around", opener[-1]
    sent = wait_db_match(ctx, "select * from proactive where id = ?", (item["id"],),
                         predicate=lambda row: row["status"] == "sent",
                         what="proactive sent")
    assert sent["status"] == "sent", sent
    assert sent["step"] == 0, f"opener should not consume a plan step: {sent}"

    dm_inject(ctx, thread, "yeah whats up")
    replies = wait_outbox(ctx, thread, minimum=2, contains="goalctx:invite_roger")
    assert "goalctx:invite_roger" in replies[-1]["text"], replies[-1]
    after_reply = wait_db_match(
        ctx, "select step from proactive where id = ?", (item["id"],),
        predicate=lambda row: row["step"] >= 1, what="goal step advanced after reply",
    )
    assert after_reply["step"] == 1, after_reply

    done = api("POST", "/api/standing", {"thread_id": thread_id, "done": True})
    assert done.get("item") is None, done
    standing = api("GET", "/api/standing")["items"]
    assert not any(row["thread_id"] == thread_id for row in standing), standing
    row = db_one(ctx, "select status, done_reason from standing_goals where thread_id = ?",
                 (thread_id,))
    assert row["status"] == "cleared", row


def scenario_hold_force(ctx, reporter):
    api = Api(ctx)
    thread = "goal-nimish"
    thread_id = f"fake:{thread}"
    reset_controls(ctx, api)
    fixture_thread(ctx, thread, "Nimish Hold", [
        ("them", "yo", 200), ("me", "sup", 195), ("them", "nm u", 190),
    ])
    old = (datetime.now(timezone.utc) - timedelta(minutes=30))
    message = dm_inject(ctx, thread, "im around if u need me", ts=iso(old))
    wait_thread_message(ctx, message["id"])
    wait_decision(ctx, message["id"])

    planned = api("POST", "/api/proactive/plan", {
        "thread_id": thread_id, "goal": "ask nimish about the frc budget",
        "mode": "watch", "queue": True, "force": True,
    })
    item = planned["item"]
    assert item and item["status"] == "queued", item
    before = len(ai_outbox(ctx, thread))
    held = wait_db_match(
        ctx,
        "select status, error, force_send from proactive where id = ?",
        (item["id"],),
        predicate=lambda row: row["status"] == "queued" and row["error"] == "thread active",
        what="queued opener held",
    )
    assert held["status"] == "queued", held
    assert held["error"] == "thread active", held
    time.sleep(2)
    assert len(ai_outbox(ctx, thread)) == before, "opener sent into an active thread"

    forced = api("POST", "/api/proactive/send", {"id": item["id"]})
    assert forced["item"]["force_send"] is True, forced
    wait_outbox(ctx, thread, minimum=1, contains="u around")

    cleared = api("POST", "/api/standing", {"thread_id": thread_id, "delete": True})
    assert cleared.get("item") is None, cleared
    row = db_one(ctx, "select status, enabled from standing_goals where thread_id = ?",
                 (thread_id,))
    assert row["status"] == "cleared" and row["enabled"] == 0, row


def scenario_global_pause(ctx, reporter):
    api = Api(ctx)
    thread = "roger"
    reset_controls(ctx, api)
    before_events = event_count(ctx, "paused")
    api("POST", "/api/pause", {"paused": True})
    wait_for(lambda: event_count(ctx, "paused") > before_events, timeout=15,
             what="harness pause event", procs=ctx.procs())
    before = len(ai_outbox(ctx, thread))
    dm_inject(ctx, thread, "im back")
    time.sleep(3)
    assert len(ai_outbox(ctx, thread)) == before, "reply sent while globally paused"

    before_events = event_count(ctx, "resumed")
    api("POST", "/api/pause", {"paused": False})
    wait_for(lambda: event_count(ctx, "resumed") > before_events, timeout=15,
             what="harness resume event", procs=ctx.procs())
    items = wait_outbox(ctx, thread, minimum=before + 1)
    assert items[-1]["text"] == "lol yeah", items[-1]


def scenario_voice(ctx, reporter):
    api = Api(ctx)
    thread = "roger"
    reset_controls(ctx, api)
    saved = api("POST", "/api/personas/save", {
        "name": "Test Voice",
        "card": "Keep it terse and dry. Never explain yourself.",
        "traits": "dry, terse",
        "activate": True,
    })
    assert saved["active"]["key"] == "test_voice", saved
    before = len(ai_outbox(ctx, thread))
    dm_inject(ctx, thread, "check this out")
    items = wait_outbox(ctx, thread, minimum=before + 1, contains="voice:test_voice")
    assert items[-1]["text"] == "voice:test_voice", items[-1]

    preview = api("POST", "/api/personas/preview", {
        "key": "test_voice", "message": "hey",
    })
    assert preview["lines"] and "voice:test_voice" in preview["lines"][0], preview

    sample = "\n".join([
        "yo", "that was tuff", "im down", "what time", "lol fr",
        "no way", "ok bet", "see u there",
    ])
    scan = api("POST", "/api/personas/scan", {"source": "text", "text": sample, "name": "Draft Voice"})
    assert scan["messages"] == 8, scan
    draft = api("POST", "/api/personas/draft", {
        "source": "text", "text": sample, "name": "Draft Voice",
    })
    assert "Draft Voice" in draft["card"], draft
    lane = api("POST", "/api/lane/analyze", {"thread_id": f"fake:{thread}", "name": "Roger"})
    assert lane["traits"], lane

    requests = http_json("GET", f"{ctx.model_url}/control/requests")["items"]
    assert any("Test Voice" in row.get("prompt", "") for row in requests), "voice missing from prompt"
    api("POST", "/api/personas/activate", {"key": "ahsan"})


def scenario_presence(ctx, reporter):
    api = Api(ctx)
    reset_controls(ctx, api)
    dm_post(ctx, "/control/presence", {
        "thread_id": "roger", "user_id": "u:roger", "name": "Roger",
        "username": "roger", "status": "online", "activities": ["VS Code"],
    })
    dm_post(ctx, "/control/presence", {
        "thread_id": "tomatofu", "user_id": "u:tomatofu", "name": "Tomatofu",
        "username": "tomatofu", "status": "dnd", "activities": ["Spotify"],
    })

    def dashboard_presence():
        data = http_json("GET", f"{ctx.dashboard_url}/api/presence")
        roger = next((item for item in data.get("items") or [] if item.get("name") == "Roger"), None)
        if data.get("ok") and roger and roger.get("status") == "online":
            return data
        return None

    data = wait_for(dashboard_presence, timeout=20, what="dashboard presence online", procs=ctx.procs())
    assert data["stale"] is False, data
    assert data["counts"]["online"] >= 1, data["counts"]
    roger = next(item for item in data["items"] if item.get("name") == "Roger")
    assert roger["activities"] == ["VS Code"], roger
    status = http_json("GET", f"{ctx.dashboard_url}/api/status")
    assert status["presence"]["counts"]["online"] >= 1, status.get("presence")

    def thread_presence():
        items = http_json("GET", f"{ctx.dashboard_url}/api/threads")["items"]
        thread = next((item for item in items if item.get("name") == "Roger"), None)
        if thread and (thread.get("presence") or {}).get("status") == "online":
            return thread
        return None

    thread = wait_for(thread_presence, timeout=20, what="thread presence online", procs=ctx.procs())
    assert thread["presence"]["activities"] == ["VS Code"], thread["presence"]

    dm_post(ctx, "/control/presence", {
        "thread_id": "roger", "user_id": "u:roger", "name": "Roger",
        "status": "idle", "activities": [],
    })

    def roger_idle():
        items = http_json("GET", f"{ctx.dashboard_url}/api/presence")["items"]
        roger = next((item for item in items if item.get("name") == "Roger"), None)
        if roger and roger.get("status") == "idle":
            return roger
        return None

    idle = wait_for(roger_idle, timeout=20, what="presence status update", procs=ctx.procs())
    assert idle["activities"] == [], idle


def scenario_outbound(ctx, reporter):
    api = Api(ctx)
    thread = "roger"
    reset_controls(ctx, api)
    before = len(ai_outbox(ctx, thread))
    payload = {
        "thread_id": f"fake:{thread}",
        "message": "approved outbound hello",
        "approval_id": "approval-smoke-1",
        "idempotency_key": "smoke-outbound-1",
    }
    first = api("POST", "/api/outbound", payload)["item"]
    assert first["status"] == "queued", first
    assert first["thread_name"] == "Roger", first
    assert first["force"] is False, first
    repeat = api("POST", "/api/outbound", payload)["item"]
    assert repeat["id"] == first["id"], repeat
    assert repeat["message"] == "approved outbound hello", repeat
    assert db_one(
        ctx,
        "select count(*) as n from outbound_messages where idempotency_key = ?",
        ("smoke-outbound-1",),
    )["n"] == 1
    items = wait_outbox(ctx, thread, minimum=before + 1, contains="approved outbound hello")
    assert items[-1]["text"] == "approved outbound hello", items[-1]
    sent = wait_db_match(
        ctx,
        "select * from outbound_messages where id = ?",
        (first["id"],),
        predicate=lambda row: row["status"] == "sent",
        what="outbound sent",
    )
    assert sent["external_id"], sent
    reply = wait_db(
        ctx,
        "select * from replies where incoming_id = ?",
        (f"outbound:{first['id']}",),
        what="outbound reply row",
    )
    assert reply["status"] == "sent", reply
    assert reply["text"] == "approved outbound hello", reply
    listed = api("GET", "/api/outbound?limit=5")["items"]
    assert any(item["id"] == first["id"] and item["status"] == "sent" for item in listed), listed

    piv_before = len(ai_outbox(ctx, "pivonka"))
    sensitive = api("POST", "/api/outbound", {
        "thread_id": "fake:pivonka",
        "message": "approved pivonka hello",
        "approval_id": "approval-smoke-pivonka",
        "idempotency_key": "smoke-outbound-pivonka",
        "force": True,
    })["item"]
    wait_db_match(
        ctx,
        "select * from outbound_messages where id = ?",
        (sensitive["id"],),
        predicate=lambda row: row["status"] == "sent",
        what="approved sensitive-lane outbound",
    )
    wait_outbox(ctx, "pivonka", minimum=piv_before + 1, contains="approved pivonka hello")

    fixture_thread(ctx, "pausedout", "Paused Out", [
        ("them", "hello", 180),
    ])
    api("POST", "/api/thread", {"thread_id": "fake:pausedout", "paused": True})
    paused_item = api("POST", "/api/outbound", {
        "thread_id": "fake:pausedout",
        "thread_name": "Paused Out",
        "message": "paused should deny",
        "approval_id": "approval-smoke-paused",
        "idempotency_key": "smoke-outbound-paused",
    })["item"]
    wait_db_match(
        ctx,
        "select * from outbound_messages where id = ?",
        (paused_item["id"],),
        predicate=lambda row: row["status"] == "error" and row["error"] == "thread paused",
        what="paused outbound denied",
    )
    assert len(ai_outbox(ctx, "pausedout")) == 0, "paused thread sent outbound without force"


SCENARIOS = [
    ("casual friend message gets a reply", scenario_casual),
    ("direct question gets a reply when AI is on", scenario_question),
    ("important question is triaged and held", scenario_important),
    ("active human thread suppresses triage and notify", scenario_direct_reply),
    ("important message in a lane-off thread is triaged and held", scenario_important_lane_off),
    ("lane arm/disarm gates replies", scenario_lane_gate),
    ("human message pauses AI and stops hyper", scenario_human_pause),
    ("hyper stops at the turn limit", scenario_hyper_limit),
    ("goal plans, queues, opens, and carries context", scenario_goal),
    ("queued opener holds while active, send now forces", scenario_hold_force),
    ("global pause stops sends and resume works", scenario_global_pause),
    ("voice switch changes the reply prompt", scenario_voice),
    ("discord presence reaches the dashboard and threads", scenario_presence),
    ("approved outbound sends and guards hold", scenario_outbound),
]


def seed_initial(ctx):
    fixture_thread(ctx, "roger", "Roger", [
        ("them", "yo", 240), ("me", "sup", 235), ("them", "nm u", 230),
    ])
    fixture_thread(ctx, "mynameisegg", "MyNameIsEgg", [
        ("them", "did u see the thing", 300), ("me", "yeah", 295),
    ])
    fixture_thread(ctx, "tomatofu", "Tomatofu", [
        ("them", "yo", 260), ("me", "sup", 255),
    ])
    fixture_thread(ctx, "pivonka", "pivonka", [
        ("them", "yo", 220), ("me", "sup", 215),
    ])


def test_env(ctx, dashboard_port=0):
    env = os.environ.copy()
    env.update({
        "HARNESS_DB": str(ctx.db),
        "HARNESS_LOG_DIR": str(ctx.logs),
        "HARNESS_PID": str(ctx.logs / "harness.pid"),
        "HARNESS_MODEL_URL": f"{ctx.model_url}/v1/chat/completions",
        "HARNESS_MODEL_KEY": "local",
        "HARNESS_FAKE_DM_URL": ctx.dm_url,
        "HARNESS_PLATFORMS": "fake",
        "HARNESS_REPLY_LANES": ",".join(LANES),
        "HARNESS_NOTIFY_DRY": "1",
        "HARNESS_NOTIFY_LOG": str(ctx.notify_log),
        "HARNESS_LOG_LEVEL": "INFO",
        "HARNESS_LOGIN_WAIT": "5",
        "HARNESS_QUIET_START": "0",
        "HARNESS_QUIET_END": "0",
        "HARNESS_ACTIVE_INTERVAL_MIN": "0.25",
        "HARNESS_ACTIVE_INTERVAL_MAX": "0.5",
        "HARNESS_ACTIVE_WINDOW": "900",
        "HARNESS_HYPER_INTERVAL_MIN": "0.2",
        "HARNESS_HYPER_INTERVAL_MAX": "0.4",
        "HARNESS_REPLY_DELAY_MIN": "0.01",
        "HARNESS_REPLY_DELAY_MAX": "0.05",
        "HARNESS_HYPER_DELAY_MIN": "0.01",
        "HARNESS_HYPER_DELAY_MAX": "0.05",
        "HARNESS_REPLY_MIN_GAP": "0",
        "HARNESS_HYPER_MIN_GAP": "0",
        "HARNESS_REPLY_MAX_AGE": "300",
        "HARNESS_REPLY_HANDS_OFF": "600",
        "HARNESS_REPLY_SKIP_QUESTIONS": "1",
        "HARNESS_REPLY_LINKS": "0",
        "HARNESS_PROACTIVE_MIN_QUIET_MIN": "60",
        "HARNESS_PROACTIVE_DORMANT_HOURS": "6",
        "HARNESS_PROACTIVE_STANDING_HOURS": "6",
        "HARNESS_PROACTIVE_HOURS_START": "0",
        "HARNESS_PROACTIVE_HOURS_END": "24",
        "HARNESS_GOAL_HYPER": "0",
        "HARNESS_OUTBOUND_QUEUE": "1",
        "HARNESS_PRESENCE_INTERVAL": "0.2",
        "HARNESS_PRESENCE_STALE_SECONDS": "60",
        "HARNESS_THREAD_GAP": "90",
        "HARNESS_HYPER_MAX_HOUR": "60",
        "HARNESS_REPLY_MAX_HOUR": "24",
        "DASHBOARD_HOST": "127.0.0.1",
        "DASHBOARD_PORT": str(dashboard_port),
        "PYTHONUNBUFFERED": "1",
        "PATH": f"{ctx.bin}:{env.get('PATH', '')}",
    })
    agent_db = ctx.temp / "agent.db"
    conn = sqlite3.connect(agent_db, timeout=10)
    try:
        conn.execute(
            "create table if not exists approvals (id text primary key, status text not null, tool text not null, args text not null)"
        )
        for approval_id, thread_id, text in (
            ("approval-smoke-1", "fake:roger", "approved outbound hello"),
            ("approval-smoke-pivonka", "fake:pivonka", "approved pivonka hello"),
            ("approval-smoke-paused", "fake:pausedout", "paused should deny"),
        ):
            conn.execute(
                "insert or replace into approvals (id, status, tool, args) values (?,?,?,?)",
                (
                    approval_id,
                    "approved",
                    "dispatch_send_dm",
                    json.dumps({"thread_id": thread_id, "text": text}, separators=(",", ":")),
                ),
            )
        conn.commit()
    finally:
        conn.close()
    env["DISPATCH_AGENT_DB"] = str(agent_db)
    return env


def dump_state(ctx):
    print("\n=== failure context ===")
    for name in ("harness", "dashboard", "model", "dm"):
        rows = tail(ctx.temp / f"{name}.log", 100)
        if rows:
            print(f"\n--- {name}.log ---")
            for row in rows[-60:]:
                print(row)
    events = tail(ctx.logs / "events.jsonl", 60)
    if events:
        print("\n--- events.jsonl ---")
        for row in events[-40:]:
            print(row)
    notify = tail(ctx.notify_log, 30)
    if notify:
        print("\n--- notifications.log ---")
        for row in notify[-20:]:
            print(row)
    try:
        state = dm_get(ctx, "/control/state")
        print("\n--- fake dm state ---")
        print(json.dumps({
            "threads": state.get("threads"),
            "outbox": state.get("outbox"),
            "head": state.get("head"),
        }, indent=2)[:8000])
    except Exception as exc:  # noqa: BLE001
        print(f"fake dm state unavailable: {exc}")
    try:
        rows = db_rows(ctx, "select message_id, priority, reason from decisions order by created_at desc limit 20")
        print("\n--- recent decisions ---")
        print(json.dumps(rows, indent=2)[:4000])
        rows = db_rows(ctx, "select incoming_id, text, status, sent_id from replies order by created_at desc limit 20")
        print("\n--- recent replies ---")
        print(json.dumps(rows, indent=2)[:4000])
        rows = db_rows(ctx, "select message_id, title, body from notifications order by sent_at desc limit 20")
        print("\n--- notifications ---")
        print(json.dumps(rows, indent=2)[:4000])
        rows = db_rows(ctx, "select id, thread_id, goal, status, error, force_send from proactive order by id desc limit 10")
        print("\n--- proactive rows ---")
        print(json.dumps(rows, indent=2)[:4000])
    except sqlite3.Error as exc:
        print(f"database dump failed: {exc}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="keep the temp directory")
    args = parser.parse_args()

    temp = Path(tempfile.mkdtemp(prefix="fake-dm-smoke-"))
    (temp / "logs").mkdir()
    (temp / "bin").mkdir()
    python = harness_python()
    ctx = Context(temp, args.keep)
    reporter = Check()
    env = os.environ.copy()
    env["HARNESS_DB"] = str(ctx.db)
    env["HARNESS_LOG_DIR"] = str(ctx.logs)
    env["HARNESS_PID"] = str(ctx.logs / "harness.pid")
    sys.path.insert(0, str(HARNESS))
    os.environ["HARNESS_DB"] = str(ctx.db)
    os.environ["HARNESS_LOG_DIR"] = str(ctx.logs)
    import store  # noqa: PLC0415
    ctx.store = store
    store.init()

    # Keep macOS notifications out of a local test run even if osascript exists.
    shim = ctx.bin / "osascript"
    shim.write_text("#!/bin/sh\nexit 0\n")
    shim.chmod(0o755)

    try:
        ctx.dm = start_service(ctx, "dm", [
            sys.executable, str(FAKE / "dm_server.py"),
            "--port", "0", "--port-file", str(ctx.temp / "dm.port"),
        ], env)
        ctx.dm_url = f"http://127.0.0.1:{ctx.dm.port}"
        ctx.model = start_service(ctx, "model", [
            sys.executable, str(FAKE / "model_server.py"),
            "--port", "0", "--port-file", str(ctx.temp / "model.port"),
        ], env)
        ctx.model_url = f"http://127.0.0.1:{ctx.model.port}"
        seed_initial(ctx)

        dashboard_env = test_env(ctx, free_port())
        port_file = ctx.temp / "dashboard.port"
        port_file.write_text(dashboard_env["DASHBOARD_PORT"])
        dashboard_log = ctx.temp / "dashboard.log"
        handle = dashboard_log.open("w")
        dashboard_proc = subprocess.Popen(
            [python, str(ROOT / "dashboard" / "server.py")],
            cwd=str(ROOT), env=dashboard_env, stdout=handle, stderr=subprocess.STDOUT,
        )
        ctx.dashboard = Service("dashboard", dashboard_proc, handle,
                                int(dashboard_env["DASHBOARD_PORT"]), dashboard_log)
        ctx.dashboard_url = f"http://127.0.0.1:{ctx.dashboard.port}"
        wait_for(
            lambda: http_json("GET", f"{ctx.dashboard_url}/api/status").get("database"),
            timeout=20, what="dashboard status", procs=ctx.procs(),
        )
        # Pin the harness in active-conversation pacing. Without this the
        # normal loop can take its 30-90s human break, which is not the thing
        # this suite is testing.
        http_json("GET", f"{ctx.dashboard_url}/api/thread/{quote('fake:roger')}")

        harness_env = test_env(ctx, ctx.dashboard.port)
        harness_log = ctx.temp / "harness.log"
        handle = harness_log.open("w")
        harness_proc = subprocess.Popen(
            [
                python, str(HARNESS / "run.py"),
                "--platforms", "fake", "--send",
                "--interval-min", "0.4", "--interval-max", "0.8",
            ],
            cwd=str(ROOT), env=harness_env, stdout=handle, stderr=subprocess.STDOUT,
        )
        ctx.harness = Service("harness", harness_proc, handle, 0, harness_log)
        wait_for(
            lambda: (ctx.logs / "harness.pid").exists()
            and (ctx.logs / "harness.pid").read_text().strip() == str(harness_proc.pid),
            timeout=20, what="harness pid file", procs=ctx.procs(),
        )
        wait_for(
            lambda: any(
                '"event": "startup"' in line
                for line in (ctx.logs / "events.jsonl").read_text().splitlines()
            ) if (ctx.logs / "events.jsonl").exists()
            and (ctx.logs / "events.jsonl").read_text().strip() else False,
            timeout=20, what="harness startup event", procs=ctx.procs(),
        )
        wait_for(
            lambda: http_json("GET", f"{ctx.dashboard_url}/api/status").get("running"),
            timeout=15, what="harness running in dashboard", procs=ctx.procs(),
        )

        print("fake dm:  ", ctx.dm_url)
        print("fake model:", ctx.model_url)
        print("dashboard:", ctx.dashboard_url)
        print("database: ", ctx.db)
        print("logs:     ", ctx.logs)

        for name, fn in SCENARIOS:
            wait_alive(ctx)
            reporter.scenario(name, fn, ctx)

    except Exception as exc:  # noqa: BLE001
        reporter.record("FAIL", "setup", f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
    finally:
        if reporter.failed():
            dump_state(ctx)
        for service in ctx.services():
            service.stop()

    failed = reporter.failed()
    print("\n=== smoke report ===")
    for status, name, detail in reporter.results:
        print(f"{status:4}  {name}" + (f"  -- {detail}" if detail else ""))
    for note in reporter.notes:
        print(f"NOTE  {note}")
    if failed:
        print(f"\n{len(failed)} scenario(s) failed")
        print(f"temp dir kept at {ctx.temp}")
        return 1
    print(f"\nall {len(reporter.results)} scenarios passed")
    if args.keep:
        print(f"temp dir kept at {ctx.temp}")
    else:
        shutil.rmtree(ctx.temp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
