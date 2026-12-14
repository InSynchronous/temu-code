#!/usr/bin/env python3
"""Unit tests for agent policy, recovery, and schedule parsing."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMP = Path(tempfile.mkdtemp(prefix="agent-unit-"))
os.environ["DISPATCH_HOME"] = str(TEMP / "dispatch")
os.environ["DISPATCH_AGENT_TOKEN"] = "unit-token"
sys.path.insert(0, str(ROOT))

from agent import config, db, policy, scheduler  # noqa: E402
from agent.util import iso, now, parse_when  # noqa: E402


class UnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP, ignore_errors=True)

    def test_policy_tiers(self):
        self.assertEqual(policy.evaluate("dispatch_status", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("remember", {"content": "x"}, {})["action"], "allow")
        self.assertEqual(
            policy.evaluate("remember", {"content": "x"}, {"untrusted_tool_results": True})["action"],
            "approve",
        )
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "friend2"}, {})["action"], "deny")
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "Friend5"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("coding_merge", {"job_id": 1}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("coding_start", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("mcp__none__tool", {}, {})["action"], "approve")
        self.assertIn("send Friend5", policy.summarize("dispatch_send_dm", {"thread_name": "Friend5", "text": "yo"}))

    def test_schedule_parser(self):
        base = now()
        nxt = scheduler.next_run("every 10m", after=base)
        self.assertAlmostEqual((nxt - base).total_seconds(), 600, delta=1)
        nxt = scheduler.next_run("hourly", after=base)
        self.assertGreater(nxt, base)
        nxt = scheduler.next_run("daily 09:30", after=base)
        local = nxt.astimezone()
        self.assertEqual((local.hour, local.minute), (9, 30))
        nxt = scheduler.next_run("weekdays 09:00", after=base)
        self.assertLess(nxt.astimezone().weekday(), 5)
        nxt = scheduler.next_run("weekly mon 08:00", after=base)
        self.assertEqual(nxt.astimezone().weekday(), 0)
        tuesday = base.replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=(1 - base.weekday()) % 7 or 7)
        nxt = scheduler.next_run("0 9 * * 1", after=tuesday)
        self.assertEqual(nxt.astimezone().weekday(), 0)
        self.assertEqual((nxt.astimezone().hour, nxt.astimezone().minute), (9, 0))
        self.assertGreater(nxt, tuesday + timedelta(days=4))
        with self.assertRaises(ValueError):
            scheduler.next_run("nonsense", after=base)

    def test_parse_when(self):
        base = now()
        got = parse_when("in 10m")
        self.assertAlmostEqual((got - base).total_seconds(), 600, delta=2)
        self.assertIsNotNone(parse_when(delay_seconds=5))
        self.assertIsNone(parse_when("not a time"))

    def test_recover_interrupted(self):
        msg_id = db.add_message("webchat:main", "owner", "test", external_id="unit-recover")
        run_id = db.create_run("recover me", trigger_message_id=msg_id)
        db.update_run(run_id, status="running", transcript=[{"role": "user", "content": "recover me"}], pending={"approval_id": "ap_missing"})
        job = db.create_job("coding", {"repo": "/tmp/nope"})
        db.update_job(job["id"], status="running")
        out_id = db.enqueue_outbox("telegram", "telegram:1", "hello", "unit-outbox-1")["id"]
        db.update_outbox(out_id, status="sending")
        db.recover_interrupted()
        run = db.get_run_row(run_id)
        self.assertEqual(run["status"], "queued")
        self.assertEqual(run["error"], "recovered after restart")
        self.assertEqual(db.get_job(job["id"])["status"], "queued")
        # outbox is not exposed by get helper; check via raw connection
        with db.conn() as conn:
            row = conn.execute("select status, error from outbox where id = ?", (out_id,)).fetchone()
        self.assertEqual(row["status"], "error")
        self.assertIn("uncertain", row["error"])

    def test_approval_hash_and_expiry(self):
        approval = db.create_approval(None, None, "dispatch_send_dm", {"thread_id": "t", "text": "hi"}, "R2", "send", 30)
        self.assertEqual(approval["status"], "pending")
        self.assertEqual(len(approval["payload_hash"]), 64)
        resolved = db.resolve_approval(approval["id"], "approve")
        self.assertEqual(resolved["status"], "approved")
        # A second resolve does not change an already-decided approval.
        again = db.resolve_approval(approval["id"], "deny")
        self.assertEqual(again["status"], "approved")
        short = db.create_approval(None, None, "tool", {}, "R2", "x", 0)
        with db.conn() as conn:
            conn.execute("update approvals set expires_at = ? where id = ?", (iso(now() - timedelta(seconds=5)), short["id"]))
        self.assertGreaterEqual(db.expire_approvals(), 1)
        self.assertEqual(db.get_approval(ident=short["id"])["status"], "expired")


if __name__ == "__main__":
    unittest.main(verbosity=2)
