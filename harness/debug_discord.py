#!/usr/bin/env python3
"""Check token capture from Discord API requests. Prints no secrets."""

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PROFILE = HERE / "profiles" / "discord"


def mask(value):
    if not value:
        return None
    return f"len={len(value)} start={value[:6]!r} end={value[-4:]!r}"


def main():
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            str(PROFILE), headless=True, viewport={"width": 1280, "height": 900}, locale="en-US"
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        captured = {}

        def sniff(request):
            if "discord.com/api/v9" not in request.url:
                return
            for key, value in request.headers.items():
                if key.lower() == "authorization" and "token" not in captured:
                    captured["token"] = value

        page.on("request", sniff)
        try:
            page.goto("https://discord.com/channels/@me", wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(6000)
            if "token" not in captured:
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(6000)
            token = captured.get("token")
            print("discord token:", mask(token))
            print("is bot:", bool(token and token.startswith("Bot ")))

            page.goto("https://example.com", wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(500)
            probe = page.evaluate(
                "() => ({ls: typeof window.localStorage, ss: typeof window.sessionStorage, origin: location.origin})"
            )
            print("example.com storage:", json.dumps(probe))
            try:
                page.evaluate("() => { localStorage.setItem('probe', '1'); return localStorage.getItem('probe'); }")
                print("example.com localStorage write: ok")
            except Exception as exc:  # noqa: BLE001
                print("example.com localStorage write failed:", str(exc).splitlines()[0])
        finally:
            ctx.close()


if __name__ == "__main__":
    main()
