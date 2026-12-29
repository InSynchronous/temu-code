#!/usr/bin/env python3
"""Unit tests for harness refusal rules and heartbeat state."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
TEMP = Path(tempfile.mkdtemp(prefix="rules-test-"))
os.environ["HARNESS_DB"] = str(TEMP / "harness.db")
os.environ["HARNESS_LOG_DIR"] = str(TEMP / "logs")
os.environ["HARNESS_PID"] = str(TEMP / "harness.pid")
sys.path.insert(0, str(ROOT / "harness"))

import reply as replygen  # noqa: E402
import run  # noqa: E402
import store  # noqa: E402
import triage  # noqa: E402
from sources.discord import DiscordSource, cache_image, raster_ext  # noqa: E402


class _NoPlaywrightPage:
    def __init__(self):
        self.evaluated = False

    def set_default_timeout(self, _ms):
        pass

    def evaluate(self, *_args, **_kwargs):
        self.evaluated = True
        raise AssertionError("typing must not call Playwright from a worker thread")


class _StubContext:
    def __init__(self, page):
        self.pages = [page]


class _TypingResponse:
    status = 204

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class RuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        store.init()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP, ignore_errors=True)

    def test_refusal_false_positives(self):
        for text in (
            "no way that's crazy",
            "no problem",
            "i have no idea",
            "busy week lol",
            "my finals are next week",
            "no u",
            "can't wait to see it",
            "lol yeah",
        ):
            self.assertFalse(run.is_refusal(text), text)

    def test_explicit_refusals(self):
        for text in (
            "nah",
            "no",
            "no thanks",
            "nah i'm good",
            "can't today",
            "i'm good",
            "maybe later",
            "not today",
            "busy",
            "finals",
            "nah maybe later",
            "sorry i can't",
        ):
            self.assertTrue(run.is_refusal(text), text)

    def test_human_active_in_thread_blocks_preflight(self):
        now = datetime.now(timezone.utc)
        thread_id = "fake:human-active-test"
        try:
            store.save_thread_messages([{
                "id": "human-active-1",
                "thread_id": thread_id,
                "thread_name": "Roger",
                "author_id": "me",
                "author": "You",
                "text": "yo im here",
                "ts": now.isoformat(),
                "is_me": True,
                "is_ai": False,
            }])
            recent = [
                {"who": "me", "text": "yo im here", "ts": now.isoformat(), "ai": False},
                {"who": "Roger", "text": "can you call me?", "ts": now.isoformat(), "ai": False},
            ]
            row = {
                "id": "discord:active-important",
                "platform": "discord",
                "thread_id": thread_id,
                "thread_name": "Roger",
                "sender": "Roger",
                "text": "can you call me?",
                "ts": now.isoformat(),
                "recent": json.dumps(recent),
                "is_group": False,
            }
            self.assertTrue(run.human_active_in_thread(thread_id, recent))
            self.assertEqual(run.preflight(row), "you're in the thread")
            old = (now - timedelta(minutes=20)).isoformat()
            self.assertFalse(run.human_active_in_thread("fake:nobody-here", [
                {"who": "me", "text": "old", "ts": old, "ai": False},
            ]))
        finally:
            with store.conn() as db:
                db.execute("delete from thread_messages where thread_id = ?", (thread_id,))

    def test_raster_media_validation(self):
        self.assertEqual(raster_ext(b"\x89PNG\r\n\x1a\nrest"), ".png")
        self.assertEqual(raster_ext(b"\xff\xd8\xffrest"), ".jpg")
        self.assertEqual(raster_ext(b"GIF89arest"), ".gif")
        self.assertEqual(raster_ext(b"RIFF0000WEBPrest"), ".webp")
        self.assertEqual(raster_ext(b"<svg xmlns='http://www.w3.org/2000/svg'/>"), "")
        self.assertEqual(cache_image({"type": "image/svg+xml", "url": "https://x/a.svg", "id": "a"}), "")

    def test_model_failure_raises_instead_of_silent_empty(self):
        original = triage.post

        def fail(_body):
            raise RuntimeError("model down")

        triage.post = fail
        try:
            with self.assertRaises(RuntimeError):
                replygen.generate({"thread_name": "Roger", "text": "yo", "recent": "[]"})
        finally:
            triage.post = original

    def test_conn_closes_after_context(self):
        with store.conn() as db:
            handle = db
        with self.assertRaises(sqlite3.ProgrammingError):
            handle.execute("select 1")

    def test_backfill_context_insert_placeholders(self):
        with store.conn() as db:
            db.execute(
                "insert or ignore into messages (id, platform, thread_id, thread_name, sender, sender_id, text, ts, recent)"
                " values (?,?,?,?,?,?,?,?,?)",
                ("discord:ctx-test", "discord", "discord:ctx-thread", "Ctx",
                 "them", "", "hello", "2026-12-14T01:00:00+00:00",
                 json.dumps([{"who": "them", "text": "old line",
                              "ts": "2026-12-14T00:00:00+00:00"}])))
        self.assertGreaterEqual(store.backfill_context(), 0)

    def test_commit_poll_saves_messages_before_cursor(self):
        message = {
            "id": "test:commit-1",
            "platform": "test",
            "thread_id": "test:1",
            "thread_name": "Tester",
            "sender": "Tester",
            "text": "hello",
            "ts": "2026-12-14T00:00:00+00:00",
        }
        run.commit_poll({"messages": [message], "cursors": {"test:cursor": "7"}})
        self.assertIsNotNone(store.message_by_id("test:commit-1"))
        self.assertEqual(store.get_state("test:cursor"), "7")

    def test_heartbeat_written(self):
        record = run.publish_heartbeat(
            state="polling",
            source="discord",
            last_poll_ok_at="2026-12-14T00:00:00+00:00",
            error_streak=0,
            last_error="",
        )
        stored = json.loads(store.get_state("harness:heartbeat"))
        self.assertEqual(stored["pid"], os.getpid())
        self.assertEqual(stored["at"], record["at"])
        self.assertEqual(stored["state"], "polling")
        self.assertEqual(stored["source_state"], "polling")
        self.assertEqual(stored["source"], "discord")
        self.assertEqual(stored["error_streak"], 0)

    def test_discord_typing_posts_from_worker_thread_without_page(self):
        page = _NoPlaywrightPage()
        source = DiscordSource(_StubContext(page))
        source._token = "user-token"
        seen = {}

        def fake_urlopen(req, timeout=None):
            seen["url"] = req.full_url
            seen["method"] = req.get_method()
            seen["headers"] = {k.lower(): v for k, v in req.header_items()}
            seen["timeout"] = timeout
            return _TypingResponse()

        result = {}

        def call():
            try:
                result["value"] = source.typing("discord:123456789")
            except Exception as exc:  # noqa: BLE001
                result["error"] = exc

        with mock.patch("sources.discord.urllib.request.urlopen", fake_urlopen):
            worker = threading.Thread(target=call)
            worker.start()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertNotIn("error", result)
        self.assertEqual(result["value"], {"ok": True, "status": 204})
        self.assertFalse(page.evaluated)
        self.assertEqual(
            seen["url"], "https://discord.com/api/v9/channels/123456789/typing"
        )
        self.assertEqual(seen["method"], "POST")
        self.assertEqual(seen["headers"]["authorization"], "user-token")
        self.assertIn("Mozilla/5.0", seen["headers"]["user-agent"])
        self.assertEqual(seen["timeout"], 2.0)

    def test_discord_typing_401_clears_token(self):
        source = DiscordSource(_StubContext(_NoPlaywrightPage()))
        source._token = "expired-token"

        def fail(req, timeout=None):
            raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

        with mock.patch("sources.discord.urllib.request.urlopen", fail):
            result = source.typing("discord:42")
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 401)
        self.assertIsNone(source._token)

    def test_typing_indicator_pings_until_stopped(self):
        calls = []
        two_pings = threading.Event()

        class Source:
            def typing(self, thread_id):
                calls.append(thread_id)
                if len(calls) >= 2:
                    two_pings.set()

        with run.typing_indicator(Source(), "discord:1", interval=0.02):
            self.assertTrue(two_pings.wait(1.0))
        count = len(calls)
        time.sleep(0.08)
        self.assertEqual(len(calls), count)
        self.assertGreaterEqual(count, 2)
        self.assertTrue(all(thread_id == "discord:1" for thread_id in calls))


if __name__ == "__main__":
    unittest.main(verbosity=2)
