"""Screenshot web pages in headless Chrome and store them in agent media."""

from __future__ import annotations

import os

from . import config, media, web


class ScreenshotError(RuntimeError):
    pass


VIEWPORT = {"width": 1440, "height": 900}


def _launch(pw):
    args = ["--no-sandbox", "--disable-gpu", "--hide-scrollbars"]
    executable = config.chrome_bin()
    last_error = None
    if executable:
        try:
            return pw.chromium.launch(executable_path=executable, headless=True, args=args)
        except Exception as exc:  # noqa: BLE001
            if os.environ.get("DISPATCH_CHROME_BIN", "").strip():
                raise ScreenshotError(f"could not launch chrome: {str(exc)[:200]}") from exc
            last_error = exc
    try:
        return pw.chromium.launch(headless=True, args=args)
    except Exception as exc:  # noqa: BLE001
        detail = str(last_error or exc)[:200]
        raise ScreenshotError(f"could not launch chrome: {detail}") from exc


def capture(url, full_page=False):
    """Open a public web page in headless Chrome and return stored media metadata."""
    target = str(url or "").strip()
    if not target:
        raise ScreenshotError("url is required")
    if len(target) > 2000:
        raise ScreenshotError("url is too long")
    try:
        web.assert_public_url(target)
    except web.WebError as exc:
        raise ScreenshotError(str(exc)) from exc
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as exc:
        raise ScreenshotError("chrome automation is not installed") from exc
    try:
        with sync_playwright() as pw:
            browser = _launch(pw)
            try:
                context = browser.new_context(
                    viewport=VIEWPORT,
                    device_scale_factor=1,
                    locale="en-US",
                    user_agent=web.USER_AGENT,
                )
                page = context.new_page()
                page.goto(target, wait_until="domcontentloaded", timeout=20000)
                try:
                    page.wait_for_load_state("networkidle", timeout=2500)
                except Exception:  # noqa: BLE001
                    pass
                final_url = str(page.url or target)
                title = str(page.title() or "")[:200]
                raw = page.screenshot(type="png", full_page=bool(full_page))
                if len(raw) > media.MAX_IMAGE_BYTES:
                    raw = page.screenshot(type="jpeg", quality=80, full_page=bool(full_page))
                name = "screenshot.jpg" if raw[:3] == b"\xff\xd8\xff" else "screenshot.png"
            finally:
                browser.close()
    except ScreenshotError:
        raise
    except Exception as exc:  # noqa: BLE001
        detail = str(exc).strip().splitlines()
        raise ScreenshotError(f"chrome screenshot failed: {(detail[0] if detail else 'unknown error')[:240]}") from exc
    try:
        saved = media.save_bytes(raw, name=name)
    except ValueError as exc:
        raise ScreenshotError(str(exc)) from exc
    return {
        "media": saved,
        "url": final_url,
        "title": title,
        "full_page": bool(full_page),
    }
