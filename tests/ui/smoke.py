#!/usr/bin/env python3
"""Dispatch dashboard UI smoke suite.

Usage (from the repo root):

    harness/.venv/bin/python tests/ui/smoke.py

The suite needs the dashboard server already running on 127.0.0.1:8789:

    python3 dashboard/server.py

It serves the real HTML/CSS/JS and mocks every /api/* response in the browser,
so no live database, log, or harness state is read or written.
"""

from __future__ import annotations

import argparse
import inspect
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from playwright.sync_api import sync_playwright  # noqa: E402

import tests as test_module  # noqa: E402
from checks import Failure  # noqa: E402
from mock import Dashboard  # noqa: E402
from fixture import build_agent_fixture  # noqa: E402

try:
    import agent_tests  # noqa: F401,E402  (registers agent harness cases)
except ImportError:
    agent_tests = None


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8789",
        help="dashboard origin (default: http://127.0.0.1:8789)",
    )
    parser.add_argument("--grep", default="", help="only run cases whose name contains this text")
    parser.add_argument("--headed", action="store_true", help="show the browser")
    parser.add_argument("--list", action="store_true", help="list case names and exit")
    parser.add_argument(
        "--viewport",
        default="1280x900",
        help="default viewport for non-mobile cases, e.g. 1280x900",
    )
    return parser.parse_args(argv)


def viewport_arg(value):
    parts = value.lower().split("x")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("viewport must look like 1280x900")
    return {"width": int(parts[0]), "height": int(parts[1])}


def server_alive(base_url, timeout=3.0):
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/", timeout=timeout) as response:
            return response.status == 200
    except (urllib.error.URLError, urllib.error.HTTPError, OSError):
        return False


def print_indented(message, indent="      "):
    for line in str(message).splitlines():
        print(f"{indent}{line}")


def run_case(browser, case, base_url, viewport):
    started = time.monotonic()
    parameters = list(inspect.signature(case.fn).parameters)

    try:
        if "browser" in parameters:
            case.fn(browser)
        else:
            entry = getattr(case, "entry", "/harness.html")
            dashboard = Dashboard(
                browser,
                base_url=base_url,
                viewport=viewport,
                entry=entry,
                fixture=build_agent_fixture() if entry == "/" else None,
            )
            try:
                case.fn(dashboard)
                dashboard.finish()
            finally:
                dashboard.close()
    except Failure as exc:
        return "FAIL", str(exc), time.monotonic() - started
    except AssertionError as exc:
        return "FAIL", str(exc), time.monotonic() - started
    except Exception as exc:  # unexpected: keep the traceback
        lines = traceback.format_exc().strip().splitlines()
        return "FAIL", f"{type(exc).__name__}: {exc}\n" + "\n".join(lines[-6:]), time.monotonic() - started
    return "PASS", "", time.monotonic() - started


def main(argv=None):
    args = parse_args(argv)
    viewport = viewport_arg(args.viewport)
    cases = [case for case in test_module.CASES if args.grep.lower() in case.name.lower()]

    if args.list:
        for case in cases:
            suffix = "  [xfail]" if case.xfail else ""
            print(case.name + suffix)
        print(f"\n{len(cases)} case(s)")
        return 0

    if not cases:
        print(f"No cases matched --grep {args.grep!r}")
        return 2

    if not server_alive(args.base_url):
        print(f"Dashboard is not reachable at {args.base_url}/")
        print("Start it first:  python3 dashboard/server.py")
        return 2

    print(f"Dispatch UI smoke suite: {len(cases)} case(s) against {args.base_url}")
    print(f"Browser: Chromium {'headed' if args.headed else 'headless'}, viewport {viewport['width']}x{viewport['height']}")
    print()

    counts = {"PASS": 0, "FAIL": 0, "XFAIL": 0, "XPASS": 0}
    failures = []
    notes = []
    started = time.monotonic()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not args.headed)
        try:
            for index, case in enumerate(cases, 1):
                status, detail, elapsed = run_case(browser, case, args.base_url, viewport)
                if case.xfail:
                    if status == "PASS":
                        status = "XPASS"
                        detail = "expected failure no longer fails; remove the xfail marker"
                    else:
                        status = "XFAIL"
                counts[status] += 1
                print(f"[{index:02d}/{len(cases)}] {status:5s} {elapsed:5.2f}s  {case.name}")
                if detail:
                    print_indented(detail)
                if case.note:
                    print_indented(case.note, indent="      note: ")
                if status in ("FAIL", "XPASS"):
                    failures.append((case.name, detail))
                if status == "XFAIL":
                    notes.append((case.name, detail))
        finally:
            browser.close()

    total_elapsed = time.monotonic() - started
    print()
    print(
        f"Summary: {counts['PASS']} passed, {counts['FAIL']} failed, "
        f"{counts['XFAIL']} xfailed, {counts['XPASS']} xpassed, {len(cases)} total "
        f"in {total_elapsed:.1f}s"
    )
    if notes:
        print()
        print("Known failures (expected, reported in FINDINGS.md):")
        for name, detail in notes:
            first = (detail or "").splitlines()[0]
            print(f"  xfail  {name}")
            if first:
                print(f"         {first}")
    if failures:
        print()
        print("Failures:")
        for name, detail in failures:
            print(f"  FAIL   {name}")
            print_indented(detail, indent="         ")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
