#!/usr/bin/env python3
"""macOS notification for important messages."""

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

LOG = Path(__file__).resolve().parent / "notifications.log"


def escape(text):
    return str(text or "").replace("\\", "\\\\").replace('"', '\\"')


def send(title, subtitle, body):
    title = escape(title)[:80]
    subtitle = escape(subtitle)[:120]
    body = escape(body)[:160]
    script = (
        f'display notification "{body}" with title "{title}" '
        f'subtitle "{subtitle}" sound name "Glass"'
    )
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=10)
        ok = True
    except Exception:
        ok = False
    LOG.open("a").write(json.dumps({
        "time": datetime.now().isoformat(timespec="seconds"),
        "title": title, "subtitle": subtitle, "body": body, "sent": ok,
    }, ensure_ascii=False) + "\n")
    return ok


if __name__ == "__main__":
    print(send(sys.argv[1] if len(sys.argv) > 1 else "harness", "test", "notification"))
