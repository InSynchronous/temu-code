"""Interactive browser tasks in headless Chrome with saved login state.

Each task launches an ephemeral browser (the same launch path screenshots
use) and loads/saves a storage-state file under the agent home, so logins
established in one task survive into later tasks. One task runs at a time
so the saved state file is never written concurrently.
"""

from __future__ import annotations

import os
import threading

from . import config, media, web


class BrowserError(RuntimeError):
    pass


ACTIONS = {"goto", "click", "fill", "type", "press", "wait", "scroll"}
MAX_STEPS = 12
VIEWPORT = {"width": 1440, "height": 900}
_LOCK = threading.Lock()


def profile_dir():
    path = config.agent_home() / "browser-profile"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _check_url(url):
    target = str(url or "").strip()
    if not target:
        raise BrowserError("url is required")
    if len(target) > 2000:
        raise BrowserError("url is too long")
    try:
        web.assert_public_url(target)
    except web.WebError as exc:
        raise BrowserError(str(exc)) from exc
    return target


def normalize_steps(raw_steps, url=""):
    """Validate task steps and return (start_url, canonical_steps)."""
    steps_in = raw_steps if isinstance(raw_steps, list) else []
    if not steps_in or len(steps_in) > MAX_STEPS:
        raise BrowserError(f"steps must be a list of 1 to {MAX_STEPS} actions")
    clean_url = _check_url(url) if str(url or "").strip() else ""
    steps = []
    for item in steps_in:
        if not isinstance(item, dict):
            raise BrowserError("each step must be an object")
        action = str(item.get("action") or "").strip().lower()
        if action not in ACTIONS:
            raise BrowserError(f"unknown browser action: {action or '(empty)'}")
        step = {"action": action}
        if action == "goto":
            step["url"] = _check_url(item.get("url") or "")
        elif action in ("click", "fill", "type"):
            selector = str(item.get("selector") or "").strip()
            if action in ("click", "fill") and not selector:
                raise BrowserError(f"{action} requires a selector")
            if len(selector) > 500:
                raise BrowserError("selector is too long")
            if selector:
                step["selector"] = selector
            if action in ("fill", "type"):
                text = item.get("text")
                if not isinstance(text, str) or len(text) > 2000:
                    raise BrowserError(f"{action} requires text up to 2000 chars")
                step["text"] = text
        elif action == "press":
            key = str(item.get("key") or "").strip()
            if not key or len(key) > 64:
                raise BrowserError("press requires a key")
            step["key"] = key
        elif action == "wait":
            try:
                ms = int(item.get("ms") or 500)
            except (TypeError, ValueError) as exc:
                raise BrowserError("wait ms must be an integer") from exc
            step["ms"] = max(0, min(ms, 5000))
        elif action == "scroll":
            try:
                dy = int(item.get("dy") or 600)
            except (TypeError, ValueError) as exc:
                raise BrowserError("scroll dy must be an integer") from exc
            step["dy"] = max(-5000, min(dy, 5000))
        steps.append(step)
    return clean_url, steps


def storage_state_path():
    path = config.agent_home() / "browser-storage.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _launch_browser(pw):
    args = ["--no-sandbox", "--disable-gpu", "--hide-scrollbars"]
    executable = config.chrome_bin()
    forced = bool(os.environ.get("DISPATCH_CHROME_BIN", "").strip())
    last_error = None
    if executable:
        try:
            return pw.chromium.launch(executable_path=executable, headless=True, args=args)
        except Exception as exc:  # noqa: BLE001
            if forced:
                raise BrowserError(f"could not launch chrome: {str(exc)[:200]}") from exc
            last_error = exc
    try:
        return pw.chromium.launch(headless=True, args=args)
    except Exception as exc:  # noqa: BLE001
        detail = str(last_error or exc)[:200]
        raise BrowserError(f"could not launch chrome: {detail}") from exc


def _run_step(page, step):
    action = step["action"]
    try:
        if action == "goto":
            page.goto(step["url"], wait_until="domcontentloaded", timeout=20000)
        elif action == "click":
            page.click(step["selector"], timeout=8000)
        elif action == "fill":
            page.fill(step["selector"], step["text"], timeout=8000)
        elif action == "type":
            if step.get("selector"):
                page.locator(step["selector"]).press_sequentially(step["text"], timeout=8000)
            else:
                page.keyboard.type(step["text"])
        elif action == "press":
            page.keyboard.press(step["key"])
        elif action == "wait":
            page.wait_for_timeout(step.get("ms", 500))
        elif action == "scroll":
            page.evaluate("(dy) => window.scrollBy(0, dy)", step.get("dy", 600))
    except BrowserError:
        raise
    except Exception as exc:  # noqa: BLE001
        detail = str(exc).strip().splitlines()
        raise BrowserError(f"{action} failed: {(detail[0] if detail else 'unknown error')[:200]}") from exc


def run_task(raw_steps, url=""):
    """Run one interactive browser task and return page text plus a screenshot."""
    clean_url, steps = normalize_steps(raw_steps, url)
    if not clean_url and not any(step["action"] == "goto" for step in steps):
        raise BrowserError("browser_task needs a url or a goto step")
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError as exc:
        raise BrowserError("chrome automation is not installed") from exc
    with _LOCK:
        try:
            with sync_playwright() as pw:
                launched = _launch_browser(pw)
                context = None
                try:
                    state_path = storage_state_path()
                    context_kwargs = {
                        "viewport": VIEWPORT,
                        "device_scale_factor": 1,
                        "locale": "en-US",
                        "user_agent": web.USER_AGENT,
                    }
                    if state_path.exists():
                        context_kwargs["storage_state"] = str(state_path)
                    context = launched.new_context(**context_kwargs)
                    page = context.new_page()
                    if clean_url:
                        page.goto(clean_url, wait_until="domcontentloaded", timeout=20000)
                    for step in steps:
                        _run_step(page, step)
                    try:
                        page.wait_for_load_state("networkidle", timeout=2500)
                    except Exception:  # noqa: BLE001
                        pass
                    final_url = str(page.url or clean_url)
                    title = str(page.title() or "")[:200]
                    try:
                        text = str(page.locator("body").inner_text(timeout=3000) or "")[:2000]
                    except Exception:  # noqa: BLE001
                        text = ""
                    raw = page.screenshot(type="png")
                    if len(raw) > media.MAX_IMAGE_BYTES:
                        raw = page.screenshot(type="jpeg", quality=80)
                    name = "browser-task.jpg" if raw[:3] == b"\xff\xd8\xff" else "browser-task.png"
                    try:
                        context.storage_state(path=str(state_path))
                    except Exception:  # noqa: BLE001
                        pass
                finally:
                    if context is not None:
                        context.close()
                    launched.close()
        except BrowserError:
            raise
        except Exception as exc:  # noqa: BLE001
            detail = str(exc).strip().splitlines()
            raise BrowserError(f"browser task failed: {(detail[0] if detail else 'unknown error')[:240]}") from exc
    try:
        saved = media.save_bytes(raw, name=name)
    except ValueError as exc:
        raise BrowserError(str(exc)) from exc
    return {
        "ok": True,
        "url": final_url,
        "title": title,
        "steps_done": len(steps),
        "text": text,
        "media_id": saved["id"],
        "attachments": [saved],
    }
