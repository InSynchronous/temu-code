#!/usr/bin/env python3
"""Unit tests for agent policy, recovery, and schedule parsing."""

from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
from datetime import timedelta
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMP = Path(tempfile.mkdtemp(prefix="agent-unit-"))
os.environ["DISPATCH_HOME"] = str(TEMP / "dispatch")
os.environ["DISPATCH_AGENT_TOKEN"] = "unit-token"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent import browser, channels, coding, config, context, db, llm, mcp_registry, media, policy, scheduler, screenshots, tools, web  # noqa: E402
from agent.util import iso, now, parse_when  # noqa: E402
from fake_services import FakeWeb, make_fake_worker  # noqa: E402


class UnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP, ignore_errors=True)

    def test_policy_tiers(self):
        self.assertEqual(policy.evaluate("dispatch_status", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("dispatch_presence", {}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("dispatch_presence", {"recipient": "friend5"}, {})["risk"], "R0")
        self.assertEqual(policy.evaluate("web_search", {"query": "pocket lab"}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("web_fetch", {"url": "https://example.com"}, {})["action"], "allow")
        self.assertEqual(policy.evaluate("web_search", {"query": "x"}, {"untrusted_tool_results": True})["action"], "allow")
        self.assertEqual(policy.evaluate("remember", {"content": "x"}, {})["action"], "allow")
        self.assertEqual(
            policy.evaluate("remember", {"content": "x"}, {"untrusted_tool_results": True})["action"],
            "approve",
        )
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "friend2"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "Friend4"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"thread_id": "t", "text": "hi", "thread_name": "Friend5"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("dispatch_send_dm", {"text": "hi"}, {})["action"], "deny")
        self.assertEqual(policy.evaluate("coding_merge", {"job_id": 1}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("coding_push", {"repo_path": "/tmp/x"}, {})["action"], "approve")
        self.assertEqual(policy.evaluate("deploy_self", {"repo_path": "/tmp/x"}, {})["action"], "approve")
        self.assertIn("deploy the live TemuBot app", policy.summarize("coding_merge", {"job_id": 1, "deploy": True}))
        self.assertIn("restart services", policy.summarize("deploy_self", {"repo_path": "/tmp/x"}))
        self.assertEqual(policy.evaluate("coding_start", {}, {})["action"], "allow")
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
        self.assertIn("send Friend5", policy.summarize("dispatch_send_dm", {"thread_name": "Friend5", "text": "yo"}))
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
            self.assertEqual(kwargs["model"], "muse-ember-1.1")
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
            self.assertEqual(config.progress_model(), "muse-ember-1.1")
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
        self.assertEqual(config.coding_model(), "opencode-go/muse-ember-1.1")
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
            "summary": "send Friend5 hi", "tool": "dispatch_send_dm",
        }
        approved = {
            "id": "ap_2", "code": "bbbb", "status": "approved",
            "summary": "send Friend5 bye", "tool": "dispatch_send_dm",
        }
        denied = {
            "id": "ap_3", "code": "cccc", "status": "denied",
            "summary": "send Friend5 nope", "tool": "dispatch_send_dm",
        }
        mixed = channels.approval_batch_text([approved, pending], telegram=True)
        self.assertIn("1 approval waiting · 1 resolved", mixed)
        self.assertIn("✓ Approved bbbb · send Friend5 bye", mixed)
        self.assertIn("• aaaa · send Friend5 hi", mixed)
        rows = channels.approval_batch_keyboard([approved, pending])["inline_keyboard"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0]["callback_data"], "a:ap_1:1")

        done = channels.approval_batch_text([approved, denied], telegram=True)
        self.assertIn("Approvals resolved", done)
        self.assertIn("✓ Approved bbbb · send Friend5 bye", done)
        self.assertIn("✕ Denied cccc · send Friend5 nope", done)
        self.assertNotIn("approvals waiting", done)
        self.assertEqual(channels.approval_batch_keyboard([approved, denied]), {"inline_keyboard": []})
        single = channels.approval_batch_text([approved], telegram=True)
        self.assertEqual(single, "✓ Approved [bbbb]: send Friend5 bye")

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
