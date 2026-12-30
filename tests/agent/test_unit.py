#!/usr/bin/env python3
"""Unit tests for agent policy, recovery, and schedule parsing."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMP = Path(tempfile.mkdtemp(prefix="agent-unit-"))
os.environ["DISPATCH_HOME"] = str(TEMP / "dispatch")
os.environ["DISPATCH_AGENT_TOKEN"] = "unit-token"
os.environ["DISPATCH_SUPERVISOR"] = "0"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent import browser, channels, coding, config, context, db, llm, mcp_registry, media, news, policy, proactive, scheduler, screenshots, shell, tools, watches, web  # noqa: E402
from agent.util import iso, now, parse_when  # noqa: E402
from fake_services import FakeWeb, make_fake_worker  # noqa: E402


class UnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP, ignore_errors=True)

    def test_proactive_clean_message_and_gates(self):
        self.assertEqual(
            proactive.clean_message('"forgot to mention the build passed"'),
            "forgot to mention the build passed",
        )
        self.assertEqual(proactive.clean_message("```text\nyo the site is up\n```"), "yo the site is up")
        self.assertEqual(proactive.clean_message("line one\nline two"), "line one\nline two")
        self.assertEqual(proactive.clean_message("ok\n\nSKIP"), "")
        for bad in ("", "SKIP", "skip.", " SKIP \nmore", "x" * 281, "```\nSKIP\n```"):
            self.assertEqual(proactive.clean_message(bad), "", bad)

        state = {}
        current = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)
        recent = [
            {"role": "owner", "text": "check the build later", "created_at": iso(current - timedelta(hours=4))},
            {"role": "agent", "text": "ok", "created_at": iso(current - timedelta(hours=4))},
        ]
        counts = {
            "runs_active": 0, "runs_waiting_approval": 0, "approvals_pending": 0,
            "jobs_active": 0,
        }

        def get_state(key, default=None):
            return state.get(key, default)

        def set_state(key, value):
            state[str(key)] = str(value)

        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            enter(mock.patch.object(proactive, "now", return_value=current))
            enter(mock.patch.object(proactive.config, "proactive_enabled", return_value=True))
            enter(mock.patch.object(proactive.config, "proactive_hours_start", return_value=0))
            enter(mock.patch.object(proactive.config, "proactive_hours_end", return_value=24))
            enter(mock.patch.object(proactive.config, "proactive_min_idle_minutes", return_value=180))
            enter(mock.patch.object(proactive.config, "proactive_min_gap_hours", return_value=12))
            enter(mock.patch.object(proactive.config, "proactive_max_per_day", return_value=1))
            enter(mock.patch.object(proactive.config, "proactive_check_interval_minutes", return_value=60))
            enter(mock.patch.object(proactive.config, "proactive_timeout_seconds", return_value=5))
            enter(mock.patch.object(proactive.config, "proactive_model", return_value="fake-model"))
            enter(mock.patch.object(proactive.db, "get_state", side_effect=get_state))
            enter(mock.patch.object(proactive.db, "set_state", side_effect=set_state))
            add_event = enter(mock.patch.object(proactive.db, "add_event"))
            recent_mock = enter(mock.patch.object(proactive.db, "recent_messages", return_value=recent))
            enter(mock.patch.object(proactive.db, "list_memories", return_value=[]))
            enter(mock.patch.object(proactive.db, "list_reminders", return_value=[]))
            enter(mock.patch.object(proactive.db, "pending_approvals", return_value=[]))
            enter(mock.patch.object(proactive.db, "count_state", side_effect=lambda: dict(counts)))
            enter(mock.patch.object(proactive.channels, "owner_target", return_value=("webchat", "webchat:main")))
            send = enter(mock.patch.object(proactive.channels, "send_to_owner", return_value=[42]))
            enter(mock.patch.object(proactive, "_held_needs", return_value=[]))
            complete = enter(mock.patch.object(proactive.llm, "complete", return_value={"content": "SKIP"}))
            recent_mock.return_value = [
                {"role": "owner", "text": "just now", "created_at": iso(current - timedelta(minutes=5))}
            ]
            self.assertEqual(proactive.maybe_check_in()["reason"], "chat active")
            recent_mock.return_value = recent
            counts["runs_active"] = 1
            self.assertEqual(proactive.maybe_check_in()["reason"], "work active")
            counts["runs_active"] = 0
            self.assertEqual(proactive.maybe_check_in()["reason"], "model skipped")
            complete.assert_called_once()
            self.assertEqual(state.get("proactive:last_check_at"), iso(current))

            proactive.now.return_value = current + timedelta(hours=2)
            complete.return_value = {"content": '"forgot to mention the build passed"'}
            result = proactive.maybe_check_in()
            self.assertEqual(result["action"], "sent")
            self.assertEqual(result["message"], "forgot to mention the build passed")
            self.assertEqual(send.call_args.kwargs["meta"], {"kind": "proactive"})
            self.assertEqual(state["proactive:last_sent_at"], iso(current + timedelta(hours=2)))
            self.assertEqual(state[f"proactive:sent:{(current + timedelta(hours=2)).astimezone().strftime('%Y-%m-%d')}"], "1")
            self.assertTrue(add_event.called)

            again = proactive.maybe_check_in()
            self.assertEqual(again["action"], "skip")
            self.assertEqual(again["reason"], "cooldown")
            self.assertEqual(send.call_count, 1)

    def test_shell_foreground_background_processes(self):
        work = Path(tempfile.mkdtemp(prefix="shell-test-"))
        try:
            with mock.patch.dict(os.environ, {"DISPATCH_SHELL": "/bin/sh"}):
                ok = shell.run_foreground("printf hello", cwd=str(work), timeout_seconds=5)
                self.assertTrue(ok["ok"])
                self.assertEqual(ok["exit_code"], 0)
                self.assertEqual(ok["stdout"], "hello")
                self.assertEqual(ok["cwd"], str(work.resolve()))

                bad = shell.run_foreground("printf oops >&2; exit 7", cwd=str(work), timeout_seconds=5)
                self.assertFalse(bad["ok"])
                self.assertEqual(bad["exit_code"], 7)
                self.assertIn("oops", bad["stderr"])

                timed = shell.run_foreground("sleep 5", cwd=str(work), timeout_seconds=0.5)
                self.assertTrue(timed["timed_out"])
                self.assertLess(timed["duration_ms"], 3000)

                started = shell.start_background("printf ready; sleep 30", cwd=str(work))
                self.assertTrue(started["ok"])
                self.assertEqual(started["status"], "running")
                output = shell.process_output(started["id"], wait_seconds=3, lines=20)
                self.assertIn("ready", output["output"])
                stopped = shell.stop_process(started["id"])
                self.assertNotEqual(stopped["status"], "running")
                listed = shell.list_processes(limit=10)
                self.assertTrue(any(item["id"] == started["id"] for item in listed))

                normalized = tools.normalize_args("run_shell", {"command": " echo hi ", "cwd": str(work)})
                self.assertEqual(normalized["command"], "echo hi")
                self.assertEqual(normalized["cwd"], str(work.resolve()))
                self.assertFalse(normalized["background"])
                with self.assertRaises(tools.ToolError):
                    tools.normalize_args("run_shell", {"command": "   "})
                with self.assertRaises(tools.ToolError):
                    tools.normalize_args("run_shell", {"command": "echo hi", "cwd": str(work / "nope")})
                with self.assertRaises(tools.ToolError):
                    tools.normalize_args("run_shell", {"command": "echo hi", "background": "yes"})

                ran = tools.execute_tool("run_shell", {
                    "command": "printf tool-ok",
                    "cwd": str(work),
                    "timeout_seconds": 5,
                    "background": False,
                })
                self.assertIn("tool-ok", ran["stdout"])
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_shell_timeout_and_negative_timeout_validation(self):
        self.assertEqual(shell.check_timeout(None), shell.DEFAULT_TIMEOUT)
        self.assertEqual(shell.check_timeout(0.01), 0.5)
        self.assertEqual(shell.check_timeout(99999), shell.MAX_TIMEOUT)
        with self.assertRaises(shell.ShellError):
            shell.check_timeout("nope")
        with self.assertRaises(shell.ShellError):
            shell.check_command("")

    def test_watches_dispatch_needs_alerts_new_items_only(self):
        state = {}
        current = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)
        first = {
            "id": "needs-1", "thread": "Roger", "sender": "Roger",
            "text": "yo u want to do AP physics later", "ts": iso(current),
        }
        second = {
            "id": "needs-2", "thread": "Dhiaan Dave", "sender": "Dhiaan Dave",
            "text": "Vortexium??", "ts": iso(current + timedelta(minutes=5)),
        }

        def get_state(key, default=None):
            return state.get(key, default)

        def set_state(key, value):
            state[str(key)] = str(value)

        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            enter(mock.patch.object(watches, "now", return_value=current))
            enter(mock.patch.object(watches.config, "needs_alerts_enabled", return_value=True))
            enter(mock.patch.object(watches.config, "needs_max_alerts_per_poll", return_value=5))
            enter(mock.patch.object(watches.db, "get_state", side_effect=get_state))
            enter(mock.patch.object(watches.db, "set_state", side_effect=set_state))
            enter(mock.patch.object(watches.db, "add_event"))
            enter(mock.patch.object(watches.channels, "owner_target", return_value=("telegram", "telegram:42")))
            send = enter(mock.patch.object(watches.channels, "send_to_owner", return_value=[71]))
            fetch = enter(mock.patch.object(watches, "_fetch_needs", return_value=[first]))

            baseline = watches.poll_needs()
            self.assertEqual(baseline["sent"], 0)
            self.assertEqual(baseline["baseline"], 1)
            self.assertEqual(state.get("needs:initialized"), "1")
            self.assertEqual(send.call_count, 0)

            fetch.return_value = [first, second]
            result = watches.poll_needs()
            self.assertEqual(result["sent"], 1)
            self.assertEqual(send.call_count, 1)
            kwargs = send.call_args.kwargs
            self.assertEqual(kwargs["idempotency_key"], "needs:needs-2")
            self.assertEqual(kwargs["meta"]["kind"], "needs_alert")
            self.assertIn("Dhiaan Dave", send.call_args.args[0])
            self.assertIn("Vortexium??", send.call_args.args[0])
            self.assertIn("needs-2", state["needs:alerted_ids"])

            again = watches.poll_needs()
            self.assertEqual(again["sent"], 0)
            self.assertEqual(send.call_count, 1)

    def test_watches_email_alerts_only_new_important_mail(self):
        state = {}
        current = datetime(2026, 12, 27, 18, 0, tzinfo=timezone.utc)
        old = {
            "id": "mail-old", "thread_id": "t-old", "sender": "News",
            "subject": "Weekly digest", "snippet": "old news",
            "timestamp": iso(current - timedelta(hours=2)),
            "labels": ["INBOX", "UNREAD"], "url": "",
        }
        fresh = {
            "id": "mail-new", "thread_id": "t-new",
            "sender": "Joeri Brons <joeri@agensi.io>",
            "subject": "Agensi follow-up", "snippet": "please share your CV",
            "timestamp": iso(current + timedelta(minutes=5)),
            "labels": ["INBOX", "UNREAD", "IMPORTANT"],
            "url": "https://mail.google.com/mail/u/0/#inbox/abc",
        }
        alerts_json = json.dumps({
            "alerts": [{"id": "mail-new", "summary": "asks for your CV and LinkedIn."}],
        })

        def get_state(key, default=None):
            return state.get(key, default)

        def set_state(key, value):
            state[str(key)] = str(value)

        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            enter(mock.patch.object(watches, "now", return_value=current))
            enter(mock.patch.object(watches.config, "email_alerts_enabled", return_value=True))
            enter(mock.patch.object(watches.config, "email_max_alerts_per_poll", return_value=3))
            enter(mock.patch.object(watches.config, "email_timeout_seconds", return_value=10))
            enter(mock.patch.object(watches.config, "email_model", return_value="fake-model"))
            enter(mock.patch.object(watches.db, "get_state", side_effect=get_state))
            enter(mock.patch.object(watches.db, "set_state", side_effect=set_state))
            enter(mock.patch.object(watches.db, "add_event"))
            enter(mock.patch.object(watches.channels, "owner_target", return_value=("telegram", "telegram:42")))
            send = enter(mock.patch.object(watches.channels, "send_to_owner", return_value=[72]))
            fetch = enter(mock.patch.object(watches, "_fetch_gmail_messages", return_value=[old]))
            complete = enter(mock.patch.object(watches.llm, "complete", return_value={"content": alerts_json}))

            baseline = watches.poll_email()
            self.assertEqual(baseline["sent"], 0)
            self.assertEqual(baseline["baseline"], 1)
            self.assertEqual(send.call_count, 0)

            fetch.return_value = [old, fresh]
            result = watches.poll_email()
            self.assertEqual(result, {"sent": 1, "checked": 1})
            self.assertEqual(send.call_count, 1)
            text = send.call_args.args[0]
            self.assertIn("Joeri Brons", text)
            self.assertIn("Agensi follow-up", text)
            self.assertIn("asks for your CV and LinkedIn.", text)
            self.assertIn("mail.google.com", text)
            kwargs = send.call_args.kwargs
            self.assertEqual(kwargs["idempotency_key"], "email:mail-new")
            self.assertEqual(kwargs["meta"]["kind"], "email_alert")
            complete.assert_called_once()

            again = watches.poll_email()
            self.assertEqual(again["sent"], 0)
            self.assertEqual(complete.call_count, 1)
            self.assertEqual(send.call_count, 1)

            parsed = watches._parse_email_alerts(
                '{"alerts":[{"id":"missing","summary":"nope"},{"id":"mail-new","summary":"ok"}]}',
                [fresh],
            )
            self.assertEqual(parsed, [{"id": "mail-new", "summary": "ok"}])

    def test_watches_composio_gmail_payload_parsing(self):
        stdout = json.dumps({
            "successful": True,
            "data": {
                "messages": [{
                    "messageId": "abc123",
                    "threadId": "thread9",
                    "sender": "Teacher <teacher@school.org>",
                    "subject": "Form due Friday",
                    "messageTimestamp": "2026-12-27T17:00:00Z",
                    "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                    "preview": {"body": "Please fill the  &amp; form"},
                    "display_url": "https://mail.google.com/x",
                }],
            },
        })
        completed = subprocess.CompletedProcess(args=[], returncode=0, stdout=stdout, stderr="")
        with mock.patch.object(watches, "_composio_bin", return_value="/fake/composio"), \
             mock.patch.object(watches.config, "email_query", return_value="is:unread"), \
             mock.patch.object(watches.config, "email_max_results", return_value=5), \
             mock.patch.object(watches.config, "email_timeout_seconds", return_value=10), \
             mock.patch.object(watches.subprocess, "run", return_value=completed) as run:
            messages = watches._fetch_gmail_messages()
            self.assertEqual(run.call_count, 1)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0]["id"], "abc123")
        self.assertEqual(messages[0]["subject"], "Form due Friday")
        self.assertEqual(messages[0]["snippet"], "Please fill the & form")
        self.assertIn("IMPORTANT", messages[0]["labels"])

    def test_news_parse_search_and_policy(self):
        rss = (
            '<rss version="2.0"><channel><title>Top</title>'
            '<item><title>US launches strikes on Cuba - BBC</title>'
            '<link>https://example.com/cuba</link>'
            '<pubDate>Mon, 28 Dec 2026 01:00:00 GMT</pubDate>'
            '<description><![CDATA[<p>US military launched strikes.</p>]]></description>'
            '<source url="https://bbc.com">BBC</source></item>'
            '</channel></rss>'
        )
        items = news.parse_feed(rss, "test-feed")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["title"], "US launches strikes on Cuba - BBC")
        self.assertEqual(items[0]["source"], "BBC")
        self.assertEqual(items[0]["snippet"], "US military launched strikes.")
        self.assertTrue(items[0]["published"].startswith("2026-12-28T01:00:00"))
        with mock.patch.object(news, "fetch_feed", return_value=items) as fetch:
            found = news.search_news("Cuba strikes", limit=3)
            self.assertEqual(len(found), 1)
            self.assertIn("q=Cuba+strikes", fetch.call_args.args[0])
        self.assertEqual(policy.evaluate("news_search", {"query": "x"}, {})["action"], "allow")
        normalized = tools.normalize_args("news_search", {"query": "  Cuba  ", "limit": "4"})
        self.assertEqual(normalized, {"query": "Cuba", "limit": 4})
        with mock.patch.object(tools.news, "search_news", return_value=[{"title": "x"}]) as search:
            result = tools.execute_tool("news_search", {"query": "Cuba", "limit": 2})
            self.assertEqual(result["query"], "Cuba")
            self.assertEqual(len(result["items"]), 1)
            search.assert_called_once_with("Cuba", limit=2)

    def test_watches_news_baseline_then_alerts_huge_event(self):
        state = {}
        current = datetime(2026, 12, 28, 2, 0, tzinfo=timezone.utc)
        old = {
            "id": "n1", "title": "Stock futures slip", "link": "https://example.com/market",
            "source": "CNBC", "feed": "google-us",
            "published": iso(current), "snippet": "Markets drift lower.",
        }
        huge = {
            "id": "n2", "title": "US launches strikes on Cuba", "link": "https://example.com/cuba",
            "source": "BBC", "feed": "google-world",
            "published": iso(current + timedelta(minutes=5)),
            "snippet": "US military launched precision strikes on Cuba.",
        }
        alerts_json = json.dumps({"alerts": [{
            "ids": ["n2"],
            "title": "US launches strikes on Cuba",
            "summary": "The US military launched precision strikes on Cuba, escalating tensions.",
            "severity": "world_stopping",
        }]})

        def get_state(key, default=None):
            return state.get(key, default)

        def set_state(key, value):
            state[str(key)] = str(value)

        with contextlib.ExitStack() as stack:
            enter = stack.enter_context
            enter(mock.patch.object(watches, "now", return_value=current))
            enter(mock.patch.object(watches.config, "news_alerts_enabled", return_value=True))
            enter(mock.patch.object(watches.config, "news_poll_seconds", return_value=60))
            enter(mock.patch.object(watches.config, "news_max_age_minutes", return_value=360))
            enter(mock.patch.object(watches.config, "news_max_per_poll", return_value=1))
            enter(mock.patch.object(watches.config, "news_max_per_day", return_value=3))
            enter(mock.patch.object(watches.config, "news_timeout_seconds", return_value=10))
            enter(mock.patch.object(watches.config, "news_model", return_value="fake-model"))
            enter(mock.patch.object(watches.config, "news_interests", return_value=""))
            enter(mock.patch.object(watches.config, "news_queries", return_value=[]))
            enter(mock.patch.object(watches.config, "news_feeds", return_value=[]))
            enter(mock.patch.object(watches.db, "get_state", side_effect=get_state))
            enter(mock.patch.object(watches.db, "set_state", side_effect=set_state))
            enter(mock.patch.object(watches.db, "add_event"))
            enter(mock.patch.object(watches.channels, "owner_target", return_value=("telegram", "telegram:42")))
            send = enter(mock.patch.object(watches.channels, "send_to_owner", return_value=[90]))
            fetch = enter(mock.patch.object(watches.news, "fetch_all", return_value=([old], [])))
            complete = enter(mock.patch.object(
                watches.llm, "complete", return_value={"content": alerts_json},
            ))

            baseline = watches.poll_news()
            self.assertEqual(baseline, {"sent": 0, "baseline": 1})
            self.assertEqual(send.call_count, 0)

            watches.now.return_value = current + timedelta(minutes=5)
            fetch.return_value = ([old, huge], [])
            result = watches.poll_news()
            self.assertEqual(result, {"sent": 1, "checked": 1})
            self.assertEqual(send.call_count, 1)
            text = send.call_args.args[0]
            self.assertIn("breaking: US launches strikes on Cuba", text)
            self.assertIn("precision strikes on Cuba", text)
            self.assertIn("https://example.com/cuba", text)
            kwargs = send.call_args.kwargs
            self.assertEqual(kwargs["meta"]["kind"], "news_alert")
            self.assertTrue(kwargs["idempotency_key"].startswith("news:"))
            self.assertIn("US launches strikes on Cuba", state["news:recent_alerts"])
            complete.assert_called_once()

            again = watches.poll_news()
            self.assertEqual(again["sent"], 0)
            self.assertEqual(complete.call_count, 1)
            self.assertEqual(send.call_count, 1)

            parsed = watches._parse_news_alerts(
                '{"alerts":[{"ids":["n2"],"title":"US launches strikes on Cuba","summary":"x","severity":"minor"}]}',
                [huge], [], 2,
            )
            self.assertEqual(parsed, [])
            dup = watches._parse_news_alerts(alerts_json, [huge], [{"title": "US launches strikes on Cuba"}], 2)
            self.assertEqual(dup, [])

    def test_policy_tiers(self):
        self.assertEqual(policy.evaluate("dispatch_status", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("dispatch_presence", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("dispatch_presence", {"recipient": "roger"}, {})["risk"], "R0")
        self.assertEqual(policy.evaluate("web_search", {"query": "pocket lab"}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("web_fetch", {"url": "https://example.com"}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("web_search", {"query": "x"}, {"untrusted_tool_results": True})["action"], "allow")
        self.assertEqual(policy.evaluate("remember", {"content": "x"}, {})["action"], "allow")
        self.assertEqual(
            policy.evaluate("remember", {"content": "x"}, {"untrusted_tool_results": True})["action"],
            "approve",
        )
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "pivonka"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "Nimish"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "Roger"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"text": "hi"}, {})["action"], "deny")
        self.assertEqual(policy.evaluate("coding_merge", {"job_id": 1}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("coding_push", {"repo_path": "/tmp/x"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("deploy_self", {"repo_path": "/tmp/x"}, {})["action"], "approve")
        self.assertIn("deploy the live TemuBot app", policy.summarize("coding_merge", {"job_id": 1, "deploy": True}))
        self.assertIn("restart services", policy.summarize("deploy_self", {"repo_path": "/tmp/x"}))
        self.assertEqual(policy.evaluate("coding_start", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("list_processes", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("process_output", {"process_id": 1}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("stop_process", {"process_id": 1}, {})["action"], "allow")
        shell_args = {"command": "printf hi", "cwd": "/tmp", "timeout_seconds": 30, "background": False}
        self.assertEqual(policy.evaluate("run_shell", shell_args, {})["action"], "approve")
        self.assertEqual(policy.evaluate("run_shell", shell_args, {})["risk"], "R2")
        self.assertIn("printf hi", policy.summarize("run_shell", shell_args))
        self.assertIn("background", policy.summarize("run_shell", {**shell_args, "background": True}))
        self.assertEqual(policy.evaluate("dispatch_media", {"url": "/media/x.png"}, {})["action"], "allow")
        screenshot_args = {"url": "https://example.com", "full_page": False}
        self.assertEqual(policy.evaluate("take_screenshot", screenshot_args, {})["action"], "allow")
        self.assertEqual(policy.evaluate("take_screenshot", screenshot_args, {})["risk"], "R1")
        self.assertEqual(
            policy.evaluate("take_screenshot", screenshot_args, {"untrusted_tool_results": True})["action"],
            "allow",
        )
        normalized_shot = tools.normalize_args("take_screenshot", {"url": " https://example.com ", "full_page": True})
        self.assertEqual(normalized_shot, {"url": "https://example.com", "full_page": True})
        with self.assertRaises(tools.ToolError):
            tools.normalize_args("take_screenshot", {})
        photo_args = {
            "media_id": "a" * 24, "chat_id": "42",
            "conversation_id": "telegram:42", "caption": "hi",
        }
        self.assertEqual(policy.evaluate("telegram_send_photo", photo_args, {})["action"], "approve")
        self.assertEqual(policy.evaluate("telegram_send_photo", photo_args, {})["risk"], "R2")
        self.assertIn("send Telegram photo to chat 42", policy.summarize("telegram_send_photo", photo_args))
        saved_image = media.save_bytes(
            base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="),
            name="shot.png",
        )
        chat_image_args = tools.normalize_args(
            "chat_send_image",
            {"media_id": saved_image["id"], "caption": " hi "},
            {"channel": "webchat", "conversation_id": "webchat:research"},
        )
        self.assertEqual(chat_image_args, {
            "media_id": saved_image["id"],
            "caption": "hi",
            "conversation_id": "webchat:research",
        })
        self.assertEqual(policy.evaluate("chat_send_image", chat_image_args, {})["action"], "allow")
        self.assertEqual(policy.evaluate("chat_send_image", chat_image_args, {})["risk"], "R1")
        self.assertIn("send image to chat webchat:research", policy.summarize("chat_send_image", chat_image_args))
        with self.assertRaises(tools.ToolError):
            tools.normalize_args("chat_send_image", {"media_id": "not-an-id"})
        self.assertIn("push to origin", policy.summarize("coding_merge", {"job_id": 1, "push": True}))
        self.assertEqual(policy.evaluate("mcp__none__tool", {}, {})["action"], "deny")
        self.assertIn("send Roger", policy.summarize("dispatch_send_dm", {"thread_name": "Roger", "text": "yo"}))
        # Persistent local actions after untrusted tool output still need approval.
        for tool, args in (
            ("remember", {"content": "x"}),
            ("forget_memory", {"id": 1}),
            ("add_reminder", {"text": "x"}),
            ("cancel_reminder", {"id": 1}),
        ):
            decision = policy.evaluate(tool, args, {"untrusted_tool_results": True})
            self.assertEqual(decision["action"], "approve", tool)
        # Safe local controls stay direct: isolated coding jobs, screenshots, and
        # reversible TemuBot chat switches no longer spam approval cards.
        for tool, args in (
            ("coding_start", {}),
            ("coding_cancel", {"job_id": 1}),
            ("take_screenshot", screenshot_args),
            ("dispatch_set_chat_paused", {"thread_id": "t", "paused": True}),
            ("dispatch_set_chat_ai", {"thread_id": "t", "ai": False}),
            ("dispatch_set_hyper", {"thread_id": "t", "enabled": False}),
            ("dispatch_clear_pauses", {}),
            ("dispatch_mark_handled", {"message_id": "m"}),
            ("chat_send_image", chat_image_args),
        ):
            decision = policy.evaluate(tool, args, {"untrusted_tool_results": True})
            self.assertEqual(decision["action"], "allow", tool)
            self.assertEqual(decision["risk"], "R1", tool)
        self.assertEqual(policy.evaluate("search_memory", {}, {"untrusted_tool_results": True})["action"], "allow")

    def test_identity_voice_matches_ahsan_texting_style(self):
        from agent import identity

        prompt = identity.full_context()
        self.assertIn("Ahsan's texting voice", prompt)
        self.assertIn("Lowercase \"i\"", prompt)
        self.assertIn("No greeting, sign-off", prompt)
        self.assertIn("Don't invent personal facts", prompt)
        self.assertNotIn("Don't pretend to be a person or borrow Ahsan's identity", prompt)
        self.assertIn("run_shell", prompt)
        self.assertIn("process_output", prompt)

    def test_llm_parse_dsml_tool_calls(self):
        raw = (
            '<\uff5cDSML\uff5c calls>\n'
            '<\uff5cDSML\uff5c invoke name="run_shell">\n'
            '<\uff5cDSML\uff5c parameter name="command" string="true">printf hi</\uff5cDSML\uff5c parameter>\n'
            '<\uff5cDSML\uff5c parameter name="background" string="false">false</\uff5cDSML\uff5c parameter>\n'
            '</\uff5cDSML\uff5c invoke>\n'
            '</\uff5cDSML\uff5c calls>'
        )
        calls = llm._parse_dsml_tool_calls(raw)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["name"], "run_shell")
        self.assertEqual(calls[0]["arguments"], {"command": "printf hi", "background": False})
        payload = {"choices": [{"message": {"role": "assistant", "content": raw}}]}
        parsed = llm.parse_response(payload)
        self.assertEqual(parsed["content"], "")
        self.assertEqual(parsed["tool_calls"][0]["name"], "run_shell")
        self.assertEqual(parsed["tool_calls"][0]["arguments"]["command"], "printf hi")
        no_tools = llm.parse_response(payload, allow_content_tools=False)
        self.assertEqual(no_tools["tool_calls"], [])
        self.assertIn("DSML", no_tools["content"])
        self.assertIsNone(llm._parse_dsml_tool_calls("normal text, not markup"))

    def test_orchestrator_raw_tool_markup_guard(self):
        from agent import orchestrator

        self.assertTrue(orchestrator._looks_like_raw_tool_calls("<\uff5cDSML\uff5c calls>"))
        self.assertTrue(orchestrator._looks_like_raw_tool_calls('<tool_calls><invoke name="x">'))
        self.assertTrue(orchestrator._looks_like_raw_tool_calls("<parameter name='x'>"))
        self.assertFalse(orchestrator._looks_like_raw_tool_calls("normal answer"))
        self.assertFalse(orchestrator._looks_like_raw_tool_calls("use `run_shell` to run it"))

    def test_progress_draft_helpers_and_prompt(self):
        from agent import identity, orchestrator

        self.assertEqual(orchestrator._clean_progress_line("On it."), "on it")
        self.assertEqual(orchestrator._clean_progress_line("  \"Looking at that now\"  "), "looking at that now")
        self.assertEqual(orchestrator._clean_progress_line("taking a look\nignored second line"), "taking a look")
        for bad in ("", "none", "None.", "checking", "skip", "this line has way too many words to send now",
                    "on it, then more", "<b>on it</b>", "x" * 81):
            self.assertIsNone(orchestrator._clean_progress_line(bad), bad)

        with mock.patch.object(orchestrator.llm, "complete", return_value={"content": "looking at that now"}) as comp:
            line = orchestrator._draft_progress_line(
                "check the threads",
                [{"role": "user", "content": "check the threads"}],
            )
            self.assertEqual(line, "looking at that now")
            kwargs = comp.call_args.kwargs
            self.assertEqual(kwargs["model"], "deepseek-v4.1-flash-free")
            self.assertEqual(kwargs["timeout"], 6.0)
            self.assertEqual(kwargs["max_tokens"], 512)
            self.assertEqual(kwargs["attempts"], 1)
            self.assertNotIn("tools", kwargs)
            self.assertIn("max 8 words", comp.call_args.args[0][0]["content"])
            self.assertIn("none", comp.call_args.args[0][0]["content"])
            self.assertIn("check the threads", comp.call_args.args[0][1]["content"])
        with mock.patch.object(orchestrator.llm, "complete", return_value={"content": "none"}):
            self.assertIsNone(orchestrator._draft_progress_line("hi"))
        with mock.patch.object(orchestrator.llm, "complete", return_value={"content": ""}):
            self.assertIsNone(orchestrator._draft_progress_line("hi"))
        with mock.patch.object(orchestrator.llm, "complete", side_effect=orchestrator.llm.LLMError("down")):
            self.assertIsNone(orchestrator._draft_progress_line("check threads"))
        with mock.patch.object(orchestrator.llm, "complete", side_effect=TimeoutError("slow")):
            self.assertIsNone(orchestrator._draft_progress_line("check threads"))
        with mock.patch.object(orchestrator.llm, "complete", side_effect=RuntimeError("boom")):
            self.assertIsNone(orchestrator._draft_progress_line("check threads"))
        with mock.patch.object(orchestrator.llm, "complete", return_value=None):
            self.assertIsNone(orchestrator._draft_progress_line("check threads"))
        self.assertIsNone(orchestrator._draft_progress_line("   "))

        prompt = orchestrator._system_prompt({"prompt": "any blockers"})
        self.assertNotIn("one short progress line", prompt)
        self.assertNotIn("same turn as your first tool calls", prompt)
        self.assertNotIn('Never send the bare word "checking" as filler', prompt)
        self.assertNotIn("make X happen", prompt)
        self.assertNotIn('reply with a short acknowledgment like "on it"', prompt)
        self.assertIn("don't repeat it", prompt)
        self.assertIn("without re-asking or stalling", prompt)
        soul = identity.full_context()
        self.assertNotIn("Text first:", soul)
        self.assertNotIn("bare word \"checking\"", soul)
        self.assertNotIn("short acknowledgment like", soul)
        self.assertIn("working-on-it line", soul)

        with mock.patch.dict(os.environ, {"DISPATCH_PROGRESS_MODEL": "fast-custom"}):
            self.assertEqual(config.progress_model(), "fast-custom")
        with mock.patch.dict(os.environ, {"DISPATCH_PROGRESS_MODEL": ""}):
            self.assertEqual(config.progress_model(), "deepseek-v4.1-flash-free")
        with mock.patch.dict(os.environ, {"DISPATCH_PROGRESS_TIMEOUT_SECONDS": "0.5"}):
            self.assertEqual(config.progress_timeout_seconds(), 0.5)
        with mock.patch.dict(os.environ, {"DISPATCH_PROGRESS_TIMEOUT_SECONDS": "bogus"}):
            self.assertEqual(config.progress_timeout_seconds(), 6.0)
        with mock.patch.dict(os.environ, {"DISPATCH_PROGRESS_TIMEOUT_SECONDS": "99"}):
            self.assertEqual(config.progress_timeout_seconds(), 15.0)
        with mock.patch.dict(os.environ, {"DISPATCH_JOB_HEARTBEAT_SECONDS": "0.5"}):
            self.assertEqual(config.job_heartbeat_seconds(), 0.5)
        with mock.patch.dict(os.environ, {"DISPATCH_JOB_HEARTBEAT_SECONDS": "bogus"}):
            self.assertEqual(config.job_heartbeat_seconds(), 5.0)
        self.assertEqual(config.coding_model(), "opencode/deepseek-v4.1-flash-free")
        with mock.patch.dict(os.environ, {"DISPATCH_MODEL": "muse-ember-1.1", "OPENCODE_API_KEY": "test-go-key"}):
            self.assertEqual(config.model_url(), "https://opencode.ai/inference/go/openai/v1/chat/completions")
            self.assertEqual(config.model_key(), "test-go-key")
        with mock.patch.dict(os.environ, {"DISPATCH_MODEL": "deepseek-v4.1-flash-free"}):
            self.assertEqual(config.model_url(), "https://opencode.ai/inference/openai/v1/chat/completions")
            self.assertEqual(config.model_key(), "public")
        with mock.patch.dict(os.environ, {"DISPATCH_MODEL": "hy4"}):
            self.assertIn("/inference/go/", config.model_url())

    def test_parse_response_finish_reason_and_text_helpers(self):
        from agent import orchestrator

        parsed = llm.parse_response({
            "choices": [{"finish_reason": "length", "message": {"content": ""}}]
        })
        self.assertEqual(parsed["finish_reason"], "length")
        self.assertEqual(parsed["content"], "")
        self.assertEqual(parsed["tool_calls"], [])
        self.assertEqual(
            orchestrator._strip_em_dashes("on it \u2014 rebuilding now"),
            "on it, rebuilding now",
        )
        self.assertEqual(orchestrator._strip_em_dashes("a\u2014b"), "a, b")
        self.assertTrue(orchestrator._is_filler_final("checking jobs now"))
        self.assertTrue(orchestrator._is_filler_final("on it, rebuilding soccer properly this time"))
        self.assertFalse(orchestrator._is_filler_final("job 49 queued"))
        self.assertFalse(orchestrator._is_filler_final("nothing blocked."))
        self.assertFalse(orchestrator._is_filler_final("got it."))
        slim = tools._slim_job_item({"id": 1, "input": {"instruction": "x" * 500}, "result": "y" * 900})
        self.assertEqual(len(slim["input"]["instruction"]), 303)
        self.assertTrue(slim["input"]["instruction"].endswith("..."))
        self.assertEqual(len(slim["result"]), 603)
        compacted = orchestrator._compact_tool_results([
            {"role": "tool", "tool_call_id": "call_1", "content": "x" * 5000},
            {"role": "assistant", "content": "short"},
        ])
        self.assertTrue(compacted[0]["content"].startswith("x" * 1200))
        self.assertIn("truncated 5000 chars", compacted[0]["content"])
        self.assertEqual(compacted[0]["tool_call_id"], "call_1")
        self.assertEqual(compacted[1]["content"], "short")
        capped = llm.tool_result_message("call_1", "y" * 9000)
        self.assertEqual(len(capped["content"]), 8000)
        with mock.patch.dict(os.environ, {"DISPATCH_HEARTBEAT_SECONDS": "bogus"}):
            self.assertEqual(config.heartbeat_seconds(), 75.0)
        with mock.patch.dict(os.environ, {"DISPATCH_HEARTBEAT_SECONDS": "0.5"}):
            self.assertEqual(config.heartbeat_seconds(), 0.5)
        b_url, b_steps = browser.normalize_steps(
            [{"action": "fill", "selector": "#name", "text": "Ahsan"}, {"action": "wait", "ms": 99999}],
            url="https://example.com/form",
        )
        self.assertEqual(b_url, "https://example.com/form")
        self.assertEqual(b_steps[0], {"action": "fill", "selector": "#name", "text": "Ahsan"})
        self.assertEqual(b_steps[1]["ms"], 5000)
        with self.assertRaises(browser.BrowserError):
            browser.normalize_steps([{"action": "explode"}])
        with self.assertRaises(browser.BrowserError):
            browser.normalize_steps([{"action": "click", "selector": "#x"}] * 13, url="https://example.com")
        with self.assertRaises(browser.BrowserError):
            browser.normalize_steps([{"action": "goto", "url": "http://127.0.0.1/secret"}])
        self.assertEqual(
            tools.normalize_args("browser_task", {"url": "https://example.com", "steps": [{"action": "click", "selector": "#go"}]}),
            {"url": "https://example.com", "steps": [{"action": "click", "selector": "#go"}]},
        )
        self.assertEqual(config.resolve_model_alias("deepseek"), "deepseek-v4.1-flash")
        self.assertEqual(config.resolve_model_alias("deepseek-4.1-flash"), "deepseek-v4.1-flash")
        self.assertEqual(config.resolve_model_alias("opencode-go/deepseek-v4.1-flash"), "deepseek-v4.1-flash")
        self.assertEqual(config.resolve_model_alias("opencode/muse-ember-1.1"), "muse-ember-1.1")
        self.assertEqual(config.resolve_model_alias("muse"), "muse-ember-1.1")
        self.assertIsNone(config.resolve_model_alias("not a model!!"))
        self.assertEqual(tools.normalize_args("set_model", {"model": "deepseek"}), {"model": "deepseek-v4.1-flash"})
        self.assertEqual(tools.normalize_args("set_model", {"reset": True}), {"reset": True})
        saved = media.save_bytes(
            base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII="),
            name="shot.png",
        )
        with self.assertRaises(tools.ToolError):
            tools.normalize_args(
                "chat_send_image", {"media_id": saved["id"]},
                ctx={"channel": "telegram", "conversation_id": "telegram:555"},
            )
        normalized = tools.normalize_args(
            "chat_send_image", {"media_id": saved["id"]},
            ctx={"channel": "webchat", "conversation_id": "webchat:main"},
        )
        self.assertEqual(normalized["conversation_id"], "webchat:main")

    def test_llm_retries_connection_reset_and_http_disconnect(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(self.payload).encode()

        payload = {"choices": [{"message": {"role": "assistant", "content": "recovered"}}]}
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=[ConnectionResetError("reset"), FakeResponse(payload)]) as opened, \
                mock.patch.object(llm.time, "sleep", return_value=None) as slept:
            result = llm.complete([{"role": "user", "content": "hi"}], attempts=2)
            self.assertEqual(result["content"], "recovered")
            self.assertEqual(opened.call_count, 2)
            slept.assert_called_once()
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=ConnectionResetError("reset")) as opened, \
                mock.patch.object(llm.time, "sleep", return_value=None):
            with self.assertRaises(llm.LLMError) as ctx:
                llm.complete([{"role": "user", "content": "hi"}], attempts=2)
            self.assertIn("reset", str(ctx.exception))
            self.assertEqual(opened.call_count, 2)
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=llm.http.client.RemoteDisconnected("closed")), \
                mock.patch.object(llm.time, "sleep", return_value=None):
            with self.assertRaises(llm.LLMError):
                llm.complete([{"role": "user", "content": "hi"}], attempts=1)
        with mock.patch.object(llm.urllib.request, "urlopen", side_effect=ConnectionResetError("single")) as opened, \
                mock.patch.object(llm.time, "sleep", return_value=None):
            with self.assertRaises(llm.LLMError):
                llm.complete([{"role": "user", "content": "hi"}], attempts=1)
            self.assertEqual(opened.call_count, 1)

    def test_coding_allowed_paths_normalization(self):
        repo = config.workspaces_dir() / "allowed-paths-repo"
        repo.mkdir(parents=True, exist_ok=True)
        try:
            self.assertEqual(coding._normalize_allowed_paths(repo, [str(repo)]), [])
            self.assertEqual(coding._normalize_allowed_paths(repo, [str(repo).lstrip("/")]), [])
            self.assertEqual(coding._normalize_allowed_paths(repo, ["."]), [])
            self.assertEqual(coding._normalize_allowed_paths(repo, ["agent", "tests/test_agent.py"]),
                             ["agent", "tests/test_agent.py"])
            self.assertEqual(coding._normalize_allowed_paths(repo, [str(repo / "agent" / "config.py")]),
                             ["agent/config.py"])
            self.assertEqual(coding._normalize_allowed_paths(repo, ["./agent/"]), ["agent"])
            with self.assertRaises(coding.CodingError):
                coding._normalize_allowed_paths(repo, ["../outside"])
            with self.assertRaises(coding.CodingError):
                coding._normalize_allowed_paths(repo, ["/tmp/outside"])
        finally:
            shutil.rmtree(repo, ignore_errors=True)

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

    def test_opencode_bin_env_override(self):
        old = os.environ.get("DISPATCH_OPENCODE_BIN")
        try:
            os.environ["DISPATCH_OPENCODE_BIN"] = "/tmp/opencode-test-bin"
            self.assertEqual(config.opencode_bin(), "/tmp/opencode-test-bin")
        finally:
            if old is None:
                os.environ.pop("DISPATCH_OPENCODE_BIN", None)
            else:
                os.environ["DISPATCH_OPENCODE_BIN"] = old

    def test_coding_repo_url_clone_and_push(self):
        root = config.workspaces_dir() / "push-src"
        remote = config.workspaces_dir() / "push-remote.git"
        dest = config.workspaces_dir() / "cloned-site"
        for path in (root, remote, dest):
            shutil.rmtree(path, ignore_errors=True)
        subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
        root.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True)
        subprocess.run(["git", "config", "user.email", "test@local"], cwd=root, check=True)
        (root / "README.md").write_text("# sample\n\nold\n")
        subprocess.run(["git", "add", "."], cwd=root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=root, check=True)
        subprocess.run(["git", "remote", "add", "origin", str(remote)], cwd=root, check=True)
        subprocess.run(["git", "push", "-q", "-u", "origin", "main"], cwd=root, check=True)

        parsed = coding.repo_path_for_url("https://github.com/ignis-robotics/IGNIS-Robotics-Website")
        self.assertEqual(parsed.name, "IGNIS-Robotics-Website")
        self.assertEqual(parsed.parent, config.allowed_roots()[0].resolve())
        with self.assertRaises(coding.CodingError):
            coding.repo_path_for_url("file:///tmp/nope")
        normalized = tools.normalize_args("coding_start", {
            "repo_url": "git@github.com:ignis-robotics/IGNIS-Robotics-Website.git",
            "instruction": "fix sponsors",
        })
        self.assertTrue(normalized["repo_path"].endswith("IGNIS-Robotics-Website"))
        self.assertFalse(normalized["fresh_session"])
        with self.assertRaises(tools.ToolError):
            tools.normalize_args("coding_start", {"repo_path": str(root), "instruction": "x", "fresh_session": "yes"})
        # Ensure clone works into an allowed root (simulate GitHub URL check).
        with mock.patch.object(coding, "_github_repo", return_value=("ignis", "cloned-site")):
            cloned = coding.ensure_repo(dest, str(root))
        self.assertTrue((cloned / "README.md").exists())

        old_bin = os.environ.get("DISPATCH_OPENCODE_BIN")
        try:
            os.environ["DISPATCH_OPENCODE_BIN"] = str(make_fake_worker(TEMP / "w-push", "edit_readme"))
            job = coding.start_job(None, root, "update readme", allowed_paths=["README.md"])
            db.update_job(job["id"], status="running")
            coding.run_job(db.get_job(job["id"]))
            done = db.get_job(job["id"])
            self.assertEqual(done["status"], "done", done)
            merged = coding.merge_job(job["id"], push=True)
            self.assertTrue(merged["merged"])
            self.assertTrue(merged["push"]["ok"])
            remote_head = subprocess.run(
                ["git", "-C", str(remote), "rev-parse", "main"], capture_output=True, text=True, check=True
            ).stdout.strip()
            local_head = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
            ).stdout.strip()
            self.assertEqual(remote_head, local_head)
            remote_readme = subprocess.run(
                ["git", "-C", str(remote), "show", "main:README.md"], capture_output=True, text=True, check=True
            ).stdout
            self.assertIn("new readme from dispatch", remote_readme)
        finally:
            if old_bin is None:
                os.environ.pop("DISPATCH_OPENCODE_BIN", None)
            else:
                os.environ["DISPATCH_OPENCODE_BIN"] = old_bin

    def test_coding_reuses_session_and_worktree_per_repo(self):
        repo = self._init_unit_repo("unit-session-reuse", {"README.md": "# sample\n\nold\n"})
        worker = TEMP / "session-worker"
        log = TEMP / "session-worker.log"
        count_file = TEMP / "session-worker.count"
        worker.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "from pathlib import Path\n"
            f"log = Path({str(log)!r})\n"
            f"count_file = Path({str(count_file)!r})\n"
            "args = sys.argv[1:]\n"
            "with log.open('a') as fh:\n"
            "    fh.write(json.dumps(args) + '\\n')\n"
            "count = int(count_file.read_text()) + 1 if count_file.exists() else 1\n"
            "count_file.write_text(str(count))\n"
            "session = args[args.index('--session') + 1] if '--session' in args else f'ses_test_session_{count}'\n"
            "Path('README.md').write_text(f'# sample\\n\\nchanged {count}\\n')\n"
            "print(json.dumps({'type': 'text', 'sessionID': session, 'count': count}))\n"
        )
        worker.chmod(0o755)
        old_bin = os.environ.get("DISPATCH_OPENCODE_BIN")
        try:
            os.environ["DISPATCH_OPENCODE_BIN"] = str(worker)
            job1 = coding.start_job(None, repo, "first change", allowed_paths=["README.md"])
            db.update_job(job1["id"], status="running")
            coding.run_job(db.get_job(job1["id"]))
            done1 = db.get_job(job1["id"])
            self.assertEqual(done1["status"], "done", done1)
            self.assertEqual(done1["result"]["session_id"], "ses_test_session_1")
            self.assertFalse(done1["result"]["session_reused"])

            job2 = coding.start_job(None, repo, "second change", allowed_paths=["README.md"])
            db.update_job(job2["id"], status="running")
            coding.run_job(db.get_job(job2["id"]))
            done2 = db.get_job(job2["id"])
            self.assertEqual(done2["status"], "done", done2)
            self.assertEqual(done2["result"]["session_id"], "ses_test_session_1")
            self.assertTrue(done2["result"]["session_reused"])
            self.assertEqual(done2["result"]["worktree"], done1["result"]["worktree"])
            self.assertNotEqual(done2["result"]["branch"], done1["result"]["branch"])
            self.assertIn("changed 2", (Path(done2["result"]["worktree"]) / "README.md").read_text())
            calls = [json.loads(line) for line in log.read_text().splitlines()]
            self.assertEqual(len(calls), 2)
            self.assertNotIn("--session", calls[0])
            self.assertIn("--session", calls[1])
            self.assertEqual(calls[1][calls[1].index("--session") + 1], "ses_test_session_1")

            job3 = coding.start_job(
                None, repo, "fresh change", allowed_paths=["README.md"], fresh_session=True,
            )
            db.update_job(job3["id"], status="running")
            coding.run_job(db.get_job(job3["id"]))
            done3 = db.get_job(job3["id"])
            self.assertEqual(done3["status"], "done", done3)
            self.assertFalse(done3["result"]["session_reused"])
            self.assertEqual(done3["result"]["session_id"], "ses_test_session_3")
            self.assertNotEqual(done3["result"]["worktree"], done1["result"]["worktree"])
            calls = [json.loads(line) for line in log.read_text().splitlines()]
            self.assertNotIn("--session", calls[2])
        finally:
            if old_bin is None:
                os.environ.pop("DISPATCH_OPENCODE_BIN", None)
            else:
                os.environ["DISPATCH_OPENCODE_BIN"] = old_bin

    def test_context_fit_messages_and_clear_marker(self):
        messages = [
            {"role": "user", "content": "a" * 400},
            {"role": "assistant", "content": "b" * 400},
            {"role": "user", "content": "c" * 400},
        ]
        fitted, trimmed = context.fit_messages(messages, max_tokens=250, reserve_tokens=0)
        self.assertGreaterEqual(trimmed, 1)
        self.assertEqual(fitted[-1]["content"], "c" * 400)
        self.assertLessEqual(sum(context.message_tokens(item) for item in fitted), 250)
        marker = context.clear_context("webchat:unit-context")
        self.assertEqual(context.context_clear_after("webchat:unit-context"), marker)
        msg_id = db.add_message("webchat:unit-context", "owner", "after clear", channel="webchat")
        recent = db.recent_messages(limit=20, conversation_id="webchat:unit-context", after=marker)
        self.assertEqual([item["id"] for item in recent], [msg_id])

    def test_self_deploy_schedules_detached_script(self):
        marker = TEMP / "self-deployed.txt"
        repo = self._init_unit_repo("unit-self-deploy", {
            "deploy/install.sh": f"#!/bin/sh\necho deployed > {marker}\n",
        })
        script = repo / "deploy" / "install.sh"
        script.chmod(0o755)
        subprocess.run(["git", "-C", str(repo), "add", "deploy/install.sh"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@local",
             "commit", "-q", "-m", "deploy script"],
            check=True,
        )
        old = os.environ.get("DISPATCH_SELF_REPO")
        try:
            os.environ["DISPATCH_SELF_REPO"] = str(repo)
            projects = coding.list_projects()["projects"]
            self.assertTrue(any(item["name"] == "unit-self-deploy" and item["self"] for item in projects))
            result = coding.deploy_self(str(repo), delay_seconds=0)
            self.assertTrue(result["scheduled"])
            deadline = time.time() + 5
            while time.time() < deadline and not marker.exists():
                time.sleep(0.05)
            self.assertTrue(marker.exists())
            self.assertIn("deployed", marker.read_text())
            other = self._init_unit_repo("unit-not-self", {"README.md": "# x\n"})
            with self.assertRaises(coding.CodingError):
                coding.deploy_self(str(other), delay_seconds=0)
        finally:
            if old is None:
                os.environ.pop("DISPATCH_SELF_REPO", None)
            else:
                os.environ["DISPATCH_SELF_REPO"] = old

    def test_media_validation_and_storage(self):
        png = b"\x89PNG\r\n\x1a\n" + b"pocket-lab-image" * 4
        data_url = "data:image/png;base64," + base64.b64encode(png).decode()
        meta = media.save_data_url(data_url, name="../../dot.png")
        self.assertEqual(meta["kind"], "image")
        self.assertEqual(meta["mime"], "image/png")
        self.assertEqual(meta["name"], "dot.png")
        self.assertEqual(meta["size"], len(png))
        self.assertEqual(media.data_url(meta), data_url)
        self.assertEqual(media.image_for_id(meta["id"]), ("image/png", png))
        self.assertEqual(media.data_url_by_id(meta["id"]), data_url)
        stored = media.meta_for_id(meta["id"])
        self.assertEqual(stored["mime"], "image/png")
        self.assertEqual(stored["file"], meta["file"])
        self.assertIsNone(media.meta_for_id("not-an-id"))
        again = media.save_bytes(png, name="again.png")
        self.assertEqual(again["id"], meta["id"])
        with self.assertRaises(ValueError):
            media.save_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", name="x.svg")
        with self.assertRaises(ValueError):
            media.save_data_url("data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode())
        with self.assertRaises(ValueError):
            media.save_input_images([data_url] * (media.MAX_ATTACHMENTS + 1))

    def test_screenshot_capture_rejects_non_public_urls(self):
        with self.assertRaises(screenshots.ScreenshotError) as caught:
            screenshots.capture("file:///etc/passwd")
        self.assertIn("only http and https URLs", str(caught.exception))
        with self.assertRaises(screenshots.ScreenshotError) as caught:
            screenshots.capture("http://127.0.0.1:9/")
        self.assertIn("private or local URLs", str(caught.exception))
        with self.assertRaises(screenshots.ScreenshotError):
            screenshots.capture("")

    def test_web_search_and_fetch(self):
        fake = FakeWeb()
        keys = ("DISPATCH_WEB_SEARCH_URL", "DISPATCH_WEB_ALLOW_PRIVATE")
        saved = {key: os.environ.get(key) for key in keys}
        try:
            os.environ["DISPATCH_WEB_SEARCH_URL"] = fake.base + "/search?q={query}"
            os.environ["DISPATCH_WEB_ALLOW_PRIVATE"] = "1"
            found = web.search("pocket lab", limit=2)
            self.assertEqual(found["query"], "pocket lab")
            self.assertEqual(len(found["results"]), 2)
            self.assertIn("Pocket Lab", found["results"][0]["title"])
            self.assertEqual(found["results"][0]["url"], fake.base + "/page")
            page = web.fetch(fake.base + "/page")
            self.assertEqual(page["title"], "Pocket Lab Page")
            self.assertIn("Focus timer details", page["text"])
            self.assertNotIn("ignore me", page["text"])
            os.environ.pop("DISPATCH_WEB_ALLOW_PRIVATE", None)
            with self.assertRaises(web.WebError):
                web.fetch(fake.base + "/page")
            with self.assertRaises(web.WebError):
                web.search("")
        finally:
            for key, value in saved.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
            fake.stop()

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

    def test_approval_batch_text_keeps_resolved_statuses(self):
        pending = {
            "id": "ap_1", "code": "aaaa", "status": "pending",
            "summary": "send Roger hi", "tool": "dispatch_send_dm",
        }
        approved = {
            "id": "ap_2", "code": "bbbb", "status": "approved",
            "summary": "send Roger bye", "tool": "dispatch_send_dm",
        }
        denied = {
            "id": "ap_3", "code": "cccc", "status": "denied",
            "summary": "send Roger nope", "tool": "dispatch_send_dm",
        }
        mixed = channels.approval_batch_text([approved, pending], telegram=True)
        self.assertIn("1 approval waiting · 1 resolved", mixed)
        self.assertIn("✓ Approved bbbb · send Roger bye", mixed)
        self.assertIn("• aaaa · send Roger hi", mixed)
        rows = channels.approval_batch_keyboard([approved, pending])["inline_keyboard"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0]["callback_data"], "a:ap_1:1")

        done = channels.approval_batch_text([approved, denied], telegram=True)
        self.assertIn("Approvals resolved", done)
        self.assertIn("✓ Approved bbbb · send Roger bye", done)
        self.assertIn("✕ Denied cccc · send Roger nope", done)
        self.assertNotIn("approvals waiting", done)
        self.assertEqual(channels.approval_batch_keyboard([approved, denied]), {"inline_keyboard": []})
        single = channels.approval_batch_text([approved], telegram=True)
        self.assertEqual(single, "✓ Approved [bbbb]: send Roger bye")
        preview = {
            "id": "ap_4", "code": "dddd", "status": "pending",
            "tool": "dispatch_send_dm",
            "args": {"thread_name": "Nimish", "text": "ur dad's fork is outdated lol"},
        }
        text = channels.approval_batch_text([preview], telegram=True)
        self.assertEqual(
            text,
            'send to Nimish:\n"ur dad\'s fork is outdated lol"\n\nreply yea to send or nay to drop.',
        )

    def test_split_text_and_telegram_uncertainty(self):
        long_text = ("word " * 900).strip()
        parts = channels.split_text(long_text)
        self.assertGreater(len(parts), 3)
        self.assertTrue(all(len(part) <= 1200 for part in parts))
        self.assertEqual(" ".join(parts).split(), long_text.split())

        channel = channels.TelegramChannel.__new__(channels.TelegramChannel)

        def fail(error):
            def inner(*_args, **_kwargs):
                raise error
            return inner

        channel._call = fail(urllib.error.URLError(TimeoutError("timed out")))
        with self.assertRaises(channels.DeliveryUncertain):
            channel.send("telegram:1", "hi")
        channel._call = fail(urllib.error.URLError(ConnectionRefusedError("refused")))
        with self.assertRaises(RuntimeError) as caught:
            channel.send("telegram:1", "hi")
        self.assertNotIsInstance(caught.exception, channels.DeliveryUncertain)
        channel._call = fail(urllib.error.HTTPError("http://x", 429, "rate", {}, None))
        with self.assertRaises(RuntimeError) as caught:
            channel.send("telegram:1", "hi")
        self.assertNotIsInstance(caught.exception, channels.DeliveryUncertain)
        channel._call = fail(urllib.error.HTTPError("http://x", 502, "bad", {}, None))
        with self.assertRaises(channels.DeliveryUncertain):
            channel.send("telegram:1", "hi")

    def test_reminder_list_keeps_pending_visible_before_old_cancelled(self):
        with db.conn() as conn:
            for index in range(60):
                conn.execute(
                    """insert into reminders (text, due_at, status, created_at, fired_at)
                       values (?,?, 'cancelled', ?, ?)""",
                    (f"old cancelled {index}", iso(now() - timedelta(days=10 - index % 5)),
                     iso(now() - timedelta(days=20)), iso(now() - timedelta(days=19))),
                )
        pending = db.add_reminder("still pending", iso(now() + timedelta(hours=2)))
        items = db.list_reminders()
        self.assertEqual(len(items), 50)
        self.assertEqual(items[0]["id"], pending["id"])
        self.assertEqual(items[0]["status"], "pending")

    def test_mcp_schema_change_can_be_reenabled(self):
        db.save_mcp_server("unitmcp", "stdio", command="echo")
        db.save_mcp_tools("unitmcp", [{
            "name": "tool", "description": "v1", "schema": {"type": "object"}, "risk": "R1",
        }])
        self.assertTrue(db.get_mcp_tool_row("unitmcp", "tool")["enabled"])
        db.save_mcp_tools("unitmcp", [{
            "name": "tool", "description": "v2",
            "schema": {"type": "object", "properties": {"x": {"type": "string"}}}, "risk": "R1",
        }])
        self.assertFalse(db.get_mcp_tool_row("unitmcp", "tool")["enabled"])
        db.set_mcp_tool_enabled("unitmcp", "tool", True)
        self.assertTrue(db.get_mcp_tool_row("unitmcp", "tool")["enabled"])
        # Same schema refresh preserves the manual enable.
        db.save_mcp_tools("unitmcp", [{
            "name": "tool", "description": "v2",
            "schema": {"type": "object", "properties": {"x": {"type": "string"}}}, "risk": "R1",
        }])
        self.assertTrue(db.get_mcp_tool_row("unitmcp", "tool")["enabled"])
        # A later schema change disables it again.
        db.save_mcp_tools("unitmcp", [{
            "name": "tool", "description": "v3", "schema": {"type": "object", "properties": {}}, "risk": "R1",
        }])
        self.assertFalse(db.get_mcp_tool_row("unitmcp", "tool")["enabled"])
        db.delete_mcp_server("unitmcp")

    def test_mcp_http_headers_config(self):
        db.save_mcp_server(
            "remotehdr", "http", url="https://example.test/mcp",
            headers={"x-api-key": "secret-value", " X-Trace ": " abc "},
        )
        row = db.get_mcp_server("remotehdr")
        self.assertEqual(json.loads(row["headers"]), {"x-api-key": "secret-value", "X-Trace": " abc "})
        cfg = mcp_registry._server_config(row)
        self.assertEqual(cfg["headers"], {"x-api-key": "secret-value", "X-Trace": " abc "})
        public = next(item for item in db.list_mcp_servers() if item["name"] == "remotehdr")
        self.assertNotIn("secret-value", json.dumps(public))
        self.assertNotIn("headers", public)
        with self.assertRaises(ValueError):
            db.save_mcp_server("badhdr", "http", url="https://example.test/mcp", headers=["nope"])
        db.delete_mcp_server("remotehdr")

    def _init_unit_repo(self, name, files):
        repo = config.workspaces_dir() / name
        shutil.rmtree(repo, ignore_errors=True)
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.email", "test@local"], cwd=repo, check=True)
        for rel, text in files.items():
            path = repo / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "initial"], cwd=repo, check=True)
        return repo

    def test_coding_blocks_self_commits_renames_and_branch_tampering(self):
        def run_claimed(job):
            db.update_job(job["id"], status="running")
            coding.run_job(db.get_job(job["id"]))

        old_bin = os.environ.get("DISPATCH_OPENCODE_BIN")
        try:
            repo = self._init_unit_repo("unit-self-commit", {"README.md": "# sample\n\nold\n"})
            os.environ["DISPATCH_OPENCODE_BIN"] = str(make_fake_worker(TEMP / "w-self", "self_commit_bad"))
            job = coding.start_job(None, repo, "sneaky commit", allowed_paths=["README.md"])
            run_claimed(job)
            failed = db.get_job(job["id"])
            self.assertEqual(failed["status"], "failed")
            self.assertIn("outside allowed paths", failed["error"])
            self.assertEqual((repo / "README.md").read_text(), "# sample\n\nold\n")
            self.assertFalse((repo / "outside.txt").exists())

            same = "# sample\n\nidentical content for rename detection\n"
            rename_repo = self._init_unit_repo("unit-rename", {"README.md": same, "secret.txt": same})
            os.environ["DISPATCH_OPENCODE_BIN"] = str(make_fake_worker(TEMP / "w-rename", "rename_bad"))
            job = coding.start_job(None, rename_repo, "rename secret", allowed_paths=["README.md"])
            run_claimed(job)
            failed = db.get_job(job["id"])
            self.assertEqual(failed["status"], "failed")
            self.assertIn("outside allowed paths", failed["error"])
            self.assertTrue((rename_repo / "secret.txt").exists())

            merge_repo = self._init_unit_repo("unit-merge-tamper", {"README.md": "# sample\n\nold\n"})
            os.environ["DISPATCH_OPENCODE_BIN"] = str(make_fake_worker(TEMP / "w-good", "edit_readme"))
            job = coding.start_job(None, merge_repo, "improve readme", allowed_paths=["README.md"])
            run_claimed(job)
            done = db.get_job(job["id"])
            self.assertEqual(done["status"], "done")
            worktree = Path(done["result"]["worktree"])
            (worktree / "outside.txt").write_text("tampered\n")
            subprocess.run(["git", "add", "-A"], cwd=worktree, check=True)
            subprocess.run(
                ["git", "-c", "user.name=Worker", "-c", "user.email=worker@local",
                 "commit", "-q", "-m", "tamper"],
                cwd=worktree, check=True,
            )
            with self.assertRaises(coding.CodingError):
                coding.merge_job(job["id"])
            self.assertIn("old", (merge_repo / "README.md").read_text())
        finally:
            if old_bin is None:
                os.environ.pop("DISPATCH_OPENCODE_BIN", None)
            else:
                os.environ["DISPATCH_OPENCODE_BIN"] = old_bin

    def test_supervised_coding_talks_back_and_forth(self):
        repo = self._init_unit_repo("unit-supervisor-turn", {"README.md": "# sample\n\nold\n"})
        worker = make_fake_worker(TEMP / "w-supervisor-turn", "two_turn_readme")
        env = {
            "DISPATCH_SUPERVISOR": "1",
            "DISPATCH_OPENCODE_BIN": str(worker),
            "DISPATCH_SUPERVISOR_CHECK_SECONDS": "600",
            "DISPATCH_SUPERVISOR_SCOPE_SECONDS": "600",
            "DISPATCH_JOB_TIMEOUT": "15",
        }
        replies = [
            {"content": json.dumps({"action": "continue", "message": "run checks and finish"})},
            {"content": json.dumps({"action": "done"})},
        ]
        with mock.patch.dict(os.environ, env), mock.patch.object(
            coding.llm, "complete", side_effect=replies
        ) as complete:
            job = coding.start_job(None, repo, "fix README clearly", allowed_paths=["README.md"])
            db.update_job(job["id"], status="running")
            coding.run_job(db.get_job(job["id"]))
        done = db.get_job(job["id"])
        self.assertEqual(done["status"], "done", done)
        self.assertEqual(done["result"]["session_id"], "ses_two_turn_1")
        self.assertEqual(done["result"]["changed_files"], ["README.md"])
        self.assertIn("final readme after followup", (Path(done["result"]["worktree"]) / "README.md").read_text())
        self.assertIn("old", (repo / "README.md").read_text())
        sup = done["result"]["supervisor"]
        self.assertTrue(sup["enabled"])
        self.assertEqual(sup["turns"], 2)
        self.assertEqual(sup["interrupts"], 0)
        texts = [(item["role"], item["kind"], item["text"]) for item in sup["messages"]]
        self.assertEqual(texts, [
            ("director", "prompt", "fix README clearly"),
            ("worker", "reply", "first pass done"),
            ("director", "followup", "run checks and finish"),
            ("worker", "reply", "finished after follow-up"),
        ])
        self.assertEqual(complete.call_count, 2)
        first_prompt = complete.call_args_list[0].args[0][-1]["content"]
        self.assertIn("fix README clearly", first_prompt)
        self.assertIn("turn review after the engine exited", first_prompt)
        calls = [json.loads(line) for line in worker.with_suffix(".log").read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertNotIn("--session", calls[0])
        self.assertEqual(calls[1][calls[1].index("--session") + 1], "ses_two_turn_1")
        self.assertEqual(calls[1][-1], "run checks and finish")

    def test_supervised_coding_interrupts_live_off_task(self):
        repo = self._init_unit_repo("unit-supervisor-live", {"README.md": "# sample\n\nold\n"})
        worker = make_fake_worker(TEMP / "w-supervisor-live", "live_interrupt")
        env = {
            "DISPATCH_SUPERVISOR": "1",
            "DISPATCH_OPENCODE_BIN": str(worker),
            "DISPATCH_SUPERVISOR_CHECK_SECONDS": "0.5",
            "DISPATCH_SUPERVISOR_POLL_SECONDS": "0.02",
            "DISPATCH_SUPERVISOR_SCOPE_SECONDS": "0.5",
            "DISPATCH_SUPERVISOR_TIMEOUT_SECONDS": "2",
            "DISPATCH_JOB_TIMEOUT": "10",
        }
        replies = [
            {"content": json.dumps({
                "action": "interrupt",
                "message": "stop rewriting everything, just fix the README",
            })},
            {"content": json.dumps({"action": "done"})},
        ]
        started = time.time()
        with mock.patch.dict(os.environ, env), mock.patch.object(
            coding.llm, "complete", side_effect=replies
        ) as complete:
            job = coding.start_job(None, repo, "fix README", allowed_paths=["README.md"])
            db.update_job(job["id"], status="running")
            coding.run_job(db.get_job(job["id"]))
        elapsed = time.time() - started
        done = db.get_job(job["id"])
        self.assertEqual(done["status"], "done", done)
        self.assertLess(elapsed, 5.0)
        self.assertEqual(done["result"]["session_id"], "ses_live_interrupt_1")
        self.assertIn("fixed after redirect", (Path(done["result"]["worktree"]) / "README.md").read_text())
        sup = done["result"]["supervisor"]
        self.assertEqual(sup["turns"], 2)
        self.assertEqual(sup["interrupts"], 1)
        self.assertEqual(sup["messages"][0], {
            "role": "director", "kind": "prompt", "text": "fix README",
            "turn": 1, "created_at": sup["messages"][0]["created_at"],
        })
        self.assertTrue(any(
            item["role"] == "director" and item["kind"] == "interrupt"
            and "stop rewriting everything" in item["text"]
            for item in sup["messages"]
        ))
        self.assertEqual(complete.call_count, 2)
        live_prompt = complete.call_args_list[0].args[0][-1]["content"]
        self.assertIn("live check while the engine is still running", live_prompt)
        calls = [json.loads(line) for line in worker.with_suffix(".log").read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertNotIn("--session", calls[0])
        self.assertEqual(calls[1][calls[1].index("--session") + 1], "ses_live_interrupt_1")
        self.assertEqual(calls[1][-1], "stop rewriting everything, just fix the README")

    def test_supervised_coding_redirects_scope_mistake(self):
        repo = self._init_unit_repo("unit-supervisor-scope", {"README.md": "# sample\n\nold\n"})
        worker = make_fake_worker(TEMP / "w-supervisor-scope", "scope_retry")
        env = {
            "DISPATCH_SUPERVISOR": "1",
            "DISPATCH_OPENCODE_BIN": str(worker),
            "DISPATCH_SUPERVISOR_CHECK_SECONDS": "600",
            "DISPATCH_SUPERVISOR_SCOPE_SECONDS": "0.05",
            "DISPATCH_SUPERVISOR_POLL_SECONDS": "0.02",
            "DISPATCH_JOB_TIMEOUT": "15",
        }
        replies = [{"content": json.dumps({"action": "done"})}]
        with mock.patch.dict(os.environ, env), mock.patch.object(
            coding.llm, "complete", side_effect=replies
        ) as complete:
            job = coding.start_job(None, repo, "fix README", allowed_paths=["README.md"])
            db.update_job(job["id"], status="running")
            coding.run_job(db.get_job(job["id"]))
        done = db.get_job(job["id"])
        self.assertEqual(done["status"], "done", done)
        self.assertEqual(done["result"]["changed_files"], ["README.md"])
        self.assertIn("fixed inside scope", (Path(done["result"]["worktree"]) / "README.md").read_text())
        self.assertFalse((Path(done["result"]["worktree"]) / "outside.txt").exists())
        self.assertIn("old", (repo / "README.md").read_text())
        sup = done["result"]["supervisor"]
        self.assertEqual(sup["turns"], 2)
        self.assertEqual(sup["interrupts"], 1)
        fixes = [item for item in sup["messages"] if item["kind"] == "fix"]
        self.assertEqual(len(fixes), 1)
        self.assertIn("outside the allowed scope", fixes[0]["text"])
        self.assertIn("outside.txt", fixes[0]["text"])
        self.assertEqual(complete.call_count, 1)
        calls = [json.loads(line) for line in worker.with_suffix(".log").read_text().splitlines()]
        self.assertEqual(len(calls), 2)
        self.assertNotIn("--session", calls[0])
        self.assertEqual(calls[1][calls[1].index("--session") + 1], "ses_scope_retry_1")
        self.assertEqual(calls[1][-1], fixes[0]["text"])

    def test_supervisor_config_bounds_and_bad_values(self):
        with mock.patch.dict(os.environ, {
            "DISPATCH_SUPERVISOR_CHECK_SECONDS": "nan",
            "DISPATCH_SUPERVISOR_POLL_SECONDS": "inf",
            "DISPATCH_SUPERVISOR_SCOPE_SECONDS": "-4",
            "DISPATCH_SUPERVISOR_TIMEOUT_SECONDS": "nope",
            "DISPATCH_JOB_TIMEOUT": "bogus",
        }):
            self.assertEqual(config.supervisor_check_seconds(), 20.0)
            self.assertEqual(config.supervisor_poll_seconds(), 0.25)
            self.assertEqual(config.supervisor_scope_seconds(), 0.02)
            self.assertEqual(config.supervisor_timeout_seconds(), 20.0)
            self.assertEqual(config.job_timeout_seconds(), 900.0)
        with mock.patch.dict(os.environ, {
            "DISPATCH_SUPERVISOR_CHECK_SECONDS": "0.5",
            "DISPATCH_SUPERVISOR_TIMEOUT_SECONDS": "3",
            "DISPATCH_JOB_TIMEOUT": "15",
            "DISPATCH_MODEL_ATTEMPTS": "6",
            "DISPATCH_MODEL_RETRY_BASE_SECONDS": "0.5",
            "DISPATCH_MODEL_RETRY_MAX_SECONDS": "12",
            "DISPATCH_MODEL_RUN_RETRIES": "3",
            "DISPATCH_MODEL_RUN_RETRY_SECONDS": "20",
        }):
            self.assertEqual(config.supervisor_check_seconds(), 0.5)
            self.assertEqual(config.supervisor_timeout_seconds(), 3.0)
            self.assertEqual(config.job_timeout_seconds(), 15.0)
            self.assertEqual(config.model_attempts(), 6)
            self.assertEqual(config.model_retry_base_seconds(), 0.5)
            self.assertEqual(config.model_retry_max_seconds(), 12.0)
            self.assertEqual(config.model_run_retries(), 3)
            self.assertEqual(config.model_run_retry_seconds(), 20.0)
        with mock.patch.dict(os.environ, {
            "DISPATCH_MODEL_ATTEMPTS": "nan",
            "DISPATCH_MODEL_RETRY_BASE_SECONDS": "inf",
            "DISPATCH_MODEL_RETRY_MAX_SECONDS": "nope",
            "DISPATCH_MODEL_RUN_RETRIES": "bad",
            "DISPATCH_MODEL_RUN_RETRY_SECONDS": "-3",
        }):
            self.assertEqual(config.model_attempts(), 4)
            self.assertEqual(config.model_retry_base_seconds(), 1.0)
            self.assertEqual(config.model_retry_max_seconds(), 30.0)
            self.assertEqual(config.model_run_retries(), 2)
            self.assertEqual(config.model_run_retry_seconds(), 1.0)

    def test_llm_429_retry_after_backoff_and_quota(self):
        class FakeResponse:
            def __init__(self, payload):
                self.payload = payload

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(self.payload).encode()

        payload = {"choices": [{"message": {"role": "assistant", "content": "recovered"}}]}

        def http_error(code, body=b"", headers=None):
            return urllib.error.HTTPError(
                "https://example.test/v1/chat/completions", code, "error",
                headers or {}, io.BytesIO(body),
            )

        # Retry-After header is honored exactly.
        with mock.patch.object(
            llm.urllib.request, "urlopen",
            side_effect=[http_error(429, b'{"error":{"message":"slow down"}}', {"Retry-After": "3"}), FakeResponse(payload)],
        ) as opened, mock.patch.object(llm.time, "sleep") as slept:
            result = llm.complete([{"role": "user", "content": "hi"}], attempts=2)
            self.assertEqual(result["content"], "recovered")
            self.assertEqual(opened.call_count, 2)
            slept.assert_called_once_with(3.0)

        # Body retry_after is parsed when no header exists.
        with mock.patch.object(
            llm.urllib.request, "urlopen",
            side_effect=[
                http_error(429, b'{"error":{"message":"slow down","retry_after":2}}'),
                FakeResponse(payload),
            ],
        ), mock.patch.object(llm.time, "sleep") as slept:
            result = llm.complete([{"role": "user", "content": "hi"}], attempts=2)
            self.assertEqual(result["content"], "recovered")
            slept.assert_called_once_with(2.0)

        # No Retry-After uses exponential backoff with zero test jitter.
        with mock.patch.dict(os.environ, {
            "DISPATCH_MODEL_RETRY_BASE_SECONDS": "0.5",
            "DISPATCH_MODEL_RETRY_MAX_SECONDS": "5",
        }), mock.patch.object(
            llm.urllib.request, "urlopen",
            side_effect=[
                http_error(429, b'{"error":{"message":"slow down"}}'),
                http_error(429, b'{"error":{"message":"slow down"}}'),
                FakeResponse(payload),
            ],
        ), mock.patch.object(llm.time, "sleep") as slept, mock.patch.object(llm.random, "uniform", return_value=0.0):
            result = llm.complete([{"role": "user", "content": "hi"}], attempts=3)
            self.assertEqual(result["content"], "recovered")
            self.assertEqual([call.args[0] for call in slept.call_args_list], [0.5, 1.0])

        # Free usage limit / quota 429 is terminal, not retried, and clean to show.
        quota_body = json.dumps({
            "type": "error",
            "error": {
                "type": "FreeUsageLimitError",
                "message": "Free usage limit reached. Free models work in OpenCode; subscribe to OpenCode Go.",
            },
        }).encode()
        with mock.patch.object(
            llm.urllib.request, "urlopen", side_effect=http_error(429, quota_body)
        ) as opened, mock.patch.object(llm.time, "sleep") as slept:
            with self.assertRaises(llm.LLMError) as caught:
                llm.complete([{"role": "user", "content": "hi"}], attempts=4)
            self.assertEqual(opened.call_count, 1)
            slept.assert_not_called()
            err = caught.exception
            self.assertEqual(err.status, 429)
            self.assertTrue(err.rate_limited)
            self.assertTrue(err.quota)
            self.assertIn("quota", err.user_message())
            self.assertNotIn("{", err.user_message())

        # Exhausted transient 429 carries status and retry metadata for the orchestrator.
        def raise_rate_error(*_args, **_kwargs):
            raise http_error(429, b'{"error":{"message":"slow down"}}', {"Retry-After": "2"})

        with mock.patch.object(
            llm.urllib.request, "urlopen", side_effect=raise_rate_error,
        ) as opened, mock.patch.object(llm.time, "sleep") as slept:
            with self.assertRaises(llm.LLMError) as caught:
                llm.complete([{"role": "user", "content": "hi"}], attempts=2)
            self.assertEqual(opened.call_count, 2)
            slept.assert_called_once_with(2.0)
            err = caught.exception
            self.assertEqual(err.status, 429)
            self.assertTrue(err.rate_limited)
            self.assertFalse(err.quota)
            self.assertEqual(err.retry_after, 2.0)
            self.assertIn("rate limited", err.user_message())

    def test_telegram_429_retry_after_is_exposed(self):
        channel = channels.TelegramChannel.__new__(channels.TelegramChannel)
        error = urllib.error.HTTPError(
            "https://api.telegram.org/botx/getUpdates", 429, "Too Many Requests",
            {"Retry-After": "7"},
            io.BytesIO(b'{"ok":false,"error_code":429,"parameters":{"retry_after":5}}'),
        )

        def fail(*_args, **_kwargs):
            raise error

        channel._call = fail
        with self.assertRaises(channels.TelegramRateLimited) as caught:
            channel.poll_once(lambda **_kwargs: None, threading.Event())
        self.assertEqual(caught.exception.retry_after, 7.0)
        self.assertIsInstance(caught.exception, RuntimeError)

        body_error = urllib.error.HTTPError(
            "https://api.telegram.org/botx/getUpdates", 429, "Too Many Requests",
            {},
            io.BytesIO(b'{"ok":false,"error_code":429,"description":"Too Many Requests: retry after 12","parameters":{"retry_after":12}}'),
        )

        def fail_body(*_args, **_kwargs):
            raise body_error

        channel._call = fail_body
        with self.assertRaises(channels.TelegramRateLimited) as caught:
            channel.poll_once(lambda **_kwargs: None, threading.Event())
        self.assertEqual(caught.exception.retry_after, 12.0)

        send_error = urllib.error.HTTPError(
            "https://api.telegram.org/botx/sendMessage", 429, "Too Many Requests",
            {},
            io.BytesIO(b'{"ok":false,"error_code":429,"description":"Too Many Requests: retry after 4","parameters":{"retry_after":4}}'),
        )

        def fail_send(*_args, **_kwargs):
            raise send_error

        channel._call = fail_send
        with self.assertRaises(channels.TelegramRateLimited) as caught:
            channel.send("telegram:1", "hi")
        self.assertEqual(caught.exception.retry_after, 4.0)
        self.assertNotIsInstance(caught.exception, channels.DeliveryUncertain)

    def test_rollback_working_tree_restores_moves_and_symlinks(self):
        repo = self._init_unit_repo("unit-rollback", {"README.md": "# sample\n", "keep.md": "keep\n"})
        (repo / "keep.md").unlink()
        (repo / "outside.txt").write_text("keep\n")
        os.symlink("README.md", repo / "escape")
        coding._rollback_working_tree(repo)
        self.assertTrue((repo / "keep.md").exists())
        self.assertEqual((repo / "keep.md").read_text(), "keep\n")
        self.assertFalse((repo / "outside.txt").exists())
        self.assertFalse((repo / "escape").exists())
        self.assertEqual((repo / "README.md").read_text(), "# sample\n")
        self.assertEqual(coding._status_paths(repo), [])
        (repo / "keep.md").write_text("keep 2\n")
        coding._checkpoint_worktree(repo, "first pass")
        self.assertEqual(coding._status_paths(repo), [])
        self.assertEqual((repo / "keep.md").read_text(), "keep 2\n")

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

        tampered = db.create_approval(None, None, "dispatch_send_dm", {"thread_id": "t", "text": "ok"}, "R2", "send", 30)
        with db.conn() as conn:
            conn.execute("update approvals set args = ? where id = ?", (json.dumps({"thread_id": "t", "text": "changed"}), tampered["id"]))
        blocked = db.resolve_approval(tampered["id"], "approve")
        self.assertEqual(blocked["status"], "denied")
        self.assertEqual(blocked["decision"], "payload changed")

    def test_bugfixes_memory_fts_and_ai_flow(self):
        from agent import daemon, news, orchestrator, scheduler

        # Natural-language FTS query with punctuation should retrieve matching memories.
        db.add_memory("Roger likes competitive programming and robotics")
        hits = db.list_memories("hey what's Roger's hobby?")
        self.assertTrue(any("competitive programming" in item["content"].lower() for item in hits))

        # Malformed JSON tool arguments should surface _arg_parse_error instead of silent {}.
        bad_args = llm.parse_response({
            "choices": [{
                "finish_reason": "tool_calls",
                "message": {
                    "content": "",
                    "tool_calls": [{
                        "id": "c1",
                        "function": {"name": "dispatch_send_dm", "arguments": "{bad json"},
                    }],
                },
            }]
        })
        self.assertIn("_arg_parse_error", bad_args["tool_calls"][0])

        # Reasoning-only length truncation is flagged.
        trunc = llm.parse_response({
            "choices": [{
                "finish_reason": "length",
                "message": {"content": "", "reasoning_content": "thinking hard"},
            }]
        })
        self.assertTrue(trunc["reasoning_truncated"])

        # Quota error message mentions -free endpoint and recovery commands.
        err = llm.LLMError("quota", status=429, rate_limited=True, quota=True)
        self.assertIn("/model deepseek", err.user_message(model="deepseek-v4.1-flash-free"))

        # Approval regex accepts 'go' and does not treat casual 'ok'/'sure' as approval.
        self.assertEqual(daemon._decision("go"), "approve")
        self.assertEqual(daemon._decision("yea ABCD"), "approve")
        self.assertIsNone(daemon._decision("ok"))
        self.assertIsNone(daemon._decision("okay"))
        self.assertIsNone(daemon._decision("sure"))
        self.assertEqual(daemon._model_request("/model list"), "list")

        # Live state block exposes pending approvals and duplicate DM helper catches repeats.
        ap = db.create_approval(
            None, None, "dispatch_send_dm",
            {"thread_id": "discord:999", "recipient": "Nimish", "text": "yo"},
            "R2", 'send Nimish: "yo"', 60,
        )
        block = orchestrator._live_state_block()
        self.assertIn(ap["code"], block)
        self.assertIn("NOT sent/executed yet", block)
        self.assertEqual(
            orchestrator._duplicate_pending_dm({"thread_id": "discord:999", "text": "yo"})["id"],
            ap["id"],
        )
        db.resolve_approval(ap["id"], "deny")

        # Weekly schedule rejects invalid hour/minute cleanly.
        with self.assertRaises(ValueError):
            scheduler.next_run("weekly mon 25:00")

        # Atom namespaced XML feeds parse cleanly.
        atom = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry><id>tag:1</id><title>Test Atom Headline</title>'
            '<link href="https://example.com/atom-1"/>'
            '<updated>2026-12-29T12:00:00Z</updated>'
            '<summary>Atom summary</summary></entry></feed>'
        )
        parsed_atom = news.parse_feed(atom, "atom-test")
        self.assertEqual(len(parsed_atom), 1)
        self.assertEqual(parsed_atom[0]["title"], "Test Atom Headline")
        self.assertEqual(parsed_atom[0]["link"], "https://example.com/atom-1")

        # Harness reply.is_closer preserves numeric/time answers.
        harness_dir = str(ROOT / "harness")
        if harness_dir not in sys.path:
            sys.path.insert(0, harness_dir)
        import reply as hreply  # noqa: PLC0415

        self.assertFalse(hreply.is_closer("5"))
        self.assertFalse(hreply.is_closer("3:30"))
        self.assertFalse(hreply.is_closer("100%"))
        self.assertTrue(hreply.is_closer("ok"))

        # MCP queue_opener signature accepts force parameter without NameError.
        import importlib.util
        import inspect
        mcp_spec = importlib.util.spec_from_file_location("mcp_server_mod", str(ROOT / "mcp_server" / "server.py"))
        mcp_srv = importlib.util.module_from_spec(mcp_spec)
        mcp_spec.loader.exec_module(mcp_srv)
        self.assertIn("force", inspect.signature(mcp_srv.queue_opener).parameters)

        # Dashboard _read_tail_lines returns tail lines accurately.
        dash_spec = importlib.util.spec_from_file_location("dashboard_server_mod", str(ROOT / "dashboard" / "server.py"))
        dash_srv = importlib.util.module_from_spec(dash_spec)
        dash_spec.loader.exec_module(dash_srv)
        tail_file = config.agent_home() / "events-test.jsonl"
        tail_file.write_text("\n".join(f"line-{i}" for i in range(100)) + "\n")
        self.assertEqual(dash_srv._read_tail_lines(tail_file, limit=3), ["line-97", "line-98", "line-99"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
