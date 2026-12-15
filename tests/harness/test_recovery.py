#!/usr/bin/env python3
"""Recovery tests for a closed Playwright browser or page.

Uses a temp database, log directory, and headless profile; never touches
harness/harness.db, harness/logs, harness/profiles, or live processes.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEMP = Path(tempfile.mkdtemp(prefix="recovery-test-"))
os.environ["HARNESS_DB"] = str(TEMP / "harness.db")
os.environ["HARNESS_LOG_DIR"] = str(TEMP / "logs")
os.environ["HARNESS_PID"] = str(TEMP / "harness.pid")
os.environ["HARNESS_QUIET_START"] = "0"
os.environ["HARNESS_QUIET_END"] = "0"
os.environ["HARNESS_LOGIN_WAIT"] = "1"
sys.path.insert(0, str(ROOT / "harness"))

import logsetup  # noqa: E402
import run  # noqa: E402
import store  # noqa: E402
from sources import BrowserSessionLost  # noqa: E402
from sources.discord import DiscordSource  # noqa: E402
from sources.instagram import InstagramSource  # noqa: E402


class StubPage:
    def __init__(self, closed=True):
        self.closed = closed
        self.url = "https://discord.com/channels/@me"

    def is_closed(self):
        return self.closed

    def set_default_timeout(self, _ms):
        pass


class StubContext:
    def __init__(self, page):
        self.pages = [page]


class LostSource:
    name = "lost"

    def __init__(self, error=None):
        self.error = error

    def start(self):
        return True

    def logged_in(self):
        return True

    def poll(self):
        raise self.error or BrowserSessionLost("page closed during poll")

    def send(self, *_args, **_kwargs):
        return {"ok": False}


class StubManager:
    def __enter__(self):
        return ["source"]

    def __exit__(self, *_exc):
        return False


def args():
    return types.SimpleNamespace(
        login=False,
        once=False,
        send=False,
        no_notify=True,
        interval_min=1,
        interval_max=1,
        lookback=30,
    )


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        logsetup.setup("ERROR")
        store.init()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(TEMP, ignore_errors=True)

    def test_closed_discord_page_raises(self):
        source = DiscordSource(StubContext(StubPage(closed=True)))
        with self.assertRaises(BrowserSessionLost):
            source.poll()

    def test_closed_instagram_page_raises(self):
        source = InstagramSource(StubContext(StubPage(closed=True)))
        with self.assertRaises(BrowserSessionLost):
            source.poll()

    def test_run_sources_propagates_browser_loss(self):
        with self.assertRaises(BrowserSessionLost):
            run.run_sources([LostSource()], args())

    def test_run_sources_converts_closed_error_text(self):
        error = RuntimeError("Target page, context or browser has been closed")
        with self.assertRaises(BrowserSessionLost):
            run.run_sources([LostSource(error)], args())

    def test_nap_wakes_immediately_for_explicit_poll_request(self):
        import time
        from datetime import datetime, timezone
        store.set_state("dashboard:poll", datetime.now(timezone.utc).isoformat())
        try:
            started = time.time()
            result = run.nap(10, interrupt=False)
            elapsed = time.time() - started
        finally:
            store.set_state("dashboard:poll", "")
        self.assertFalse(result)
        self.assertLess(elapsed, 2.0)

    def test_browser_loop_relaunches_once(self):
        calls = {"runs": 0, "slept": 0}

        def runner(sources, _args):
            calls["runs"] += 1
            if calls["runs"] == 1:
                raise BrowserSessionLost("page closed")

        run.run_browser_loop(
            lambda: StubManager(),
            args(),
            runner=runner,
            sleep=lambda seconds: calls.update(slept=calls["slept"] + seconds),
        )
        self.assertEqual(calls["runs"], 2)
        self.assertEqual(calls["slept"], 2)

    def test_browser_loop_relaunches_on_raw_closed_error(self):
        calls = {"runs": 0}

        def runner(sources, _args):
            calls["runs"] += 1
            if calls["runs"] == 1:
                raise RuntimeError("Target page, context or browser has been closed")

        run.run_browser_loop(
            lambda: StubManager(),
            args(),
            runner=runner,
            sleep=lambda _seconds: None,
        )
        self.assertEqual(calls["runs"], 2)

    def test_real_closed_page_is_detected(self):
        from playwright.sync_api import sync_playwright

        profile = TEMP / "headless-profile"
        with sync_playwright() as pw:
            context = pw.chromium.launch_persistent_context(str(profile), headless=True)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto("about:blank")
                source = DiscordSource(context)
                source._token = "cached-token"
                page.close()
                with self.assertRaises(BrowserSessionLost):
                    source.start()
            finally:
                try:
                    context.close()
                except Exception:
                    pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
