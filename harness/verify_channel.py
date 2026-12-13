#!/usr/bin/env python3
"""Read back a Discord DM channel to confirm a sent reply exists."""

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from playwright.sync_api import sync_playwright

import store
from sources.discord import DiscordSource

CHANNEL = sys.argv[1] if len(sys.argv) > 1 else "1298781015158034564"
TARGET = sys.argv[2] if len(sys.argv) > 2 else "1581098429550043268"
PROFILE = Path(__file__).resolve().parent / "profiles" / "discord"


def main():
    store.init()
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(PROFILE), headless=True, viewport={"width": 1280, "height": 900}, locale="en-US"
        )
        src = DiscordSource(ctx, 60)
        try:
            if not src.start():
                print("login failed")
                return 1
            token = src.auth()
            me = src.page.evaluate(
                "async (t) => (await fetch('https://discord.com/api/v9/users/@me', {headers:{Authorization:t}})).json()",
                token,
            )
            rows = src.page.evaluate(
                "async (a) => (await fetch(`https://discord.com/api/v9/channels/${a.id}/messages?limit=8`, {headers:{Authorization:a.t}})).json()",
                {"id": CHANNEL, "t": token},
            )
            print("viewer:", me.get("username"), me.get("id"))
            print("messages returned:", len(rows) if isinstance(rows, list) else rows)
            found = False
            for row in reversed(rows if isinstance(rows, list) else []):
                author = (row.get("author") or {}).get("global_name") or (row.get("author") or {}).get("username")
                when = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).astimezone().strftime("%m-%d %H:%M:%S")
                mark = "<== SENT REPLY" if row.get("id") == TARGET else ""
                print(f"  [{when}] {author}: {row.get('content')!r} {mark}")
                if row.get("id") == TARGET:
                    found = True
            print("target found in channel:", found)
            return 0 if found else 2
        finally:
            ctx.close()


if __name__ == "__main__":
    raise SystemExit(main())
