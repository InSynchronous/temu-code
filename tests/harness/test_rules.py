#!/usr/bin/env python3
"""Unit tests for harness refusal rules and heartbeat state."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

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
from sources.discord import cache_image, raster_ext  # noqa: E402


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
                replygen.generate({"thread_name": "Friend5", "text": "yo", "recent": "[]"})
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
