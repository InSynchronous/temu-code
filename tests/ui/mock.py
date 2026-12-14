"""Route-mocked browser session for the Dispatch UI smoke suite.

The real dashboard server still serves index.html, ui.css, and app.js from
http://127.0.0.1:8789. Every /api/* request is answered from the fixture in
fixture.py, including POSTs, which are refused with a 500 and recorded as a
hard failure. Nothing the suite clicks can reach the live harness.
"""

from __future__ import annotations

import copy
import json
import re
from urllib.parse import parse_qs, unquote, urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from fixture import build_fixture, iso

import datetime as _dt


def _kind_of(item):
    if item.get("priority") == "important":
        return "held"
    if item.get("reply_status") == "error":
        return "error"
    if item.get("reply_status") == "sent":
        return "replied"
    if item.get("skip"):
        return "skipped"
    if not item.get("priority"):
        return "pending"
    return "logged"


def _filtered(items, query):
    lane = (query.get("lane") or [""])[0]
    kind = (query.get("kind") or [""])[0]
    text = (query.get("q") or [""])[0].strip().lower()
    out = []
    for item in items:
        if lane and item.get("bucket") != lane:
            continue
        if kind and _kind_of(item) != kind:
            continue
        if text:
            haystack = " ".join(
                str(item.get(field) or "")
                for field in ("thread", "sender", "text", "reason", "reply")
            ).lower()
            if text not in haystack:
                continue
        out.append(item)
    return out


class Dashboard:
    """One isolated browser context with all API traffic mocked."""

    def __init__(
        self,
        browser,
        base_url="http://127.0.0.1:8789",
        fixture=None,
        viewport=None,
        reduced_motion="reduce",
    ):
        self.browser = browser
        self.base_url = base_url.rstrip("/")
        self.fixture = copy.deepcopy(fixture) if fixture is not None else build_fixture()
        self.context = browser.new_context(
            viewport=viewport or {"width": 1280, "height": 900},
            color_scheme="dark",
            reduced_motion=reduced_motion,
        )
        self.page = self.context.new_page()
        self.page.set_default_timeout(7000)

        self.page_errors: list[str] = []
        self.console_errors: list[str] = []
        self.failed_requests: list[str] = []
        self.aborted_requests: list[str] = []
        self.bad_responses: list[str] = []
        self.posts: list[dict] = []
        self.allow_http: set[int] = set()
        self.allow_console: list[re.Pattern] = []
        self.requests: list[str] = []
        self.overrides: dict[str, tuple[int, dict]] = {}

        self.context.route("**/favicon.ico", lambda route: route.fulfill(status=204, body=""))
        self.context.route("**/api/**", self._route)

        self.page.on("pageerror", lambda exc: self.page_errors.append(f"{type(exc).__name__}: {exc}"))
        self.page.on("console", self._console)
        self.page.on("requestfailed", self._request_failed)
        self.page.on("response", self._response)

    # ---------- routes ----------

    def _console(self, message):
        if message.type == "error":
            self.console_errors.append(message.text)

    def _request_failed(self, request):
        failure = request.failure or "failed"
        entry = f"{request.method} {request.url} -> {failure}"
        if "ERR_ABORTED" in failure and "/api/" in request.url:
            # A reload or navigation cancelled a poll in flight. Expected.
            self.aborted_requests.append(entry)
            return
        self.failed_requests.append(entry)

    def _response(self, response):
        status = response.status
        if status < 400:
            return
        if response.url.endswith("/favicon.ico"):
            return
        if status in self.allow_http:
            return
        self.bad_responses.append(f"{status} {response.request.method} {response.url}")

    def _json(self, route, payload, status=200):
        route.fulfill(
            status=status,
            content_type="application/json; charset=utf-8",
            headers={"cache-control": "no-store"},
            body=json.dumps(payload),
        )

    def _route(self, route):
        request = route.request
        parsed = urlparse(request.url)
        path = parsed.path
        query = parse_qs(parsed.query)
        self.requests.append(f"{request.method} {parsed.path}")

        if request.method != "GET":
            self.posts.append(
                {
                    "method": request.method,
                    "path": path,
                    "body": request.post_data,
                }
            )
            self._json(route, {"error": "blocked by UI smoke suite"}, 500)
            return

        if path in self.overrides:
            status, payload = self.overrides[path]
            self._json(route, payload, status)
            return

        fixture = self.fixture

        if path == "/api/status":
            payload = copy.deepcopy(fixture["status"])
            if not payload.get("missing"):
                payload["last_poll"] = iso(_dt.datetime.now(_dt.timezone.utc))
            self._json(route, payload)
            return
        if path == "/api/lanes":
            self._json(route, {"items": fixture["lanes"]})
            return
        if path == "/api/threads":
            self._json(route, {"items": fixture["threads"]})
            return
        if path == "/api/activity":
            items = _filtered(fixture["activity"], query)
            limit = int((query.get("limit") or ["400"])[0])
            self._json(route, {"items": items[: max(1, min(limit, 1000))]})
            return
        if path == "/api/needs":
            items = [
                item
                for item in fixture["activity"]
                if item.get("priority") == "important"
                and not item.get("reply")
                and not item.get("skip")
            ]
            self._json(route, {"items": copy.deepcopy(items)})
            return
        if path == "/api/standing":
            self._json(route, {"items": fixture["standing"]})
            return
        if path == "/api/advice":
            self._json(route, {"items": fixture["advice"]})
            return
        if path.startswith("/api/thread/"):
            thread_id = unquote(path[len("/api/thread/") :])
            conv = fixture["conversations"].get(thread_id)
            if conv is None:
                self._json(route, {"error": f"no fixture thread {thread_id}"}, 404)
                return
            self._json(route, conv)
            return
        if path == "/api/proactive":
            episode_id = (query.get("episode_id") or [""])[0]
            self._json(route, {"item": fixture["proactive"].get(episode_id)})
            return
        if path == "/api/personas":
            items = copy.deepcopy(fixture["personas"])
            active = next((item for item in items if item.get("active")), None)
            self._json(
                route,
                {
                    "items": items,
                    "active": active,
                    "sources": fixture["persona_sources"],
                },
            )
            return
        if path == "/api/log":
            self._json(route, {"lines": fixture["log_lines"]})
            return

        self._json(route, {"error": f"no fixture for {path}"}, 404)

    # ---------- navigation ----------

    def goto(self, path="/", wait_ready=True):
        if path.startswith("http"):
            url = path
        else:
            url = self.base_url + path
        try:
            self.page.goto(url, wait_until="domcontentloaded")
        except PlaywrightError as exc:
            raise AssertionError(f"navigation to {url} failed: {exc}") from exc
        if wait_ready:
            self.wait_ready()

    def reload(self, wait_ready=True):
        self.page.reload(wait_until="domcontentloaded")
        if wait_ready:
            self.wait_ready()

    def wait_ready(self, timeout=7000):
        try:
            self.page.wait_for_function(
                """() => {
                  const state = document.querySelector('#state-text');
                  const lanes = document.querySelectorAll('#lane-list .lane');
                  const error = document.querySelector('#error');
                  return (state && state.textContent !== 'connecting' && lanes.length > 0)
                      || (error && !error.hidden);
                }""",
                timeout=timeout,
            )
        except PlaywrightTimeoutError as exc:
            raise AssertionError(
                "dashboard never finished booting (state-text stayed 'connecting' "
                "and #error stayed hidden)"
            ) from exc

    def wait_view(self, view, timeout=7000):
        selector = {
            "board": "#board",
            "lanes": "#lane-settings",
            "personas": "#persona-settings",
        }[view]
        try:
            self.page.wait_for_function(
                """(selector) => {
                  const node = document.querySelector(selector);
                  return node && !node.hidden && getComputedStyle(node).display !== 'none';
                }""",
                arg=selector,
                timeout=timeout,
            )
        except PlaywrightTimeoutError as exc:
            raise AssertionError(f"view {view!r} never became visible ({selector})") from exc

    def wait_thread(self, thread_id=None, timeout=7000):
        try:
            self.page.wait_for_function(
                """(threadId) => {
                  const conv = document.querySelector('#conversation');
                  const title = document.querySelector('#conv-title');
                  if (!conv || conv.hidden) return false;
                  if (!title || title.textContent === 'Thread' || title.textContent === '') return false;
                  const loading = document.querySelector('#conv-body .empty');
                  if (loading && /Loading thread/.test(loading.textContent)) return false;
                  if (threadId) {
                    return location.search.includes('thread=' + threadId);
                  }
                  return true;
                }""",
                arg=thread_id,
                timeout=timeout,
            )
        except PlaywrightTimeoutError as exc:
            raise AssertionError(f"conversation {thread_id or ''} never opened") from exc

    # ---------- results ----------

    def url(self):
        return self.page.url

    def query(self):
        return parse_qs(urlparse(self.page.url).query)

    def finish(self):
        """Wait a beat, then report every runtime problem the page produced."""
        try:
            self.page.wait_for_timeout(120)
        except PlaywrightError:
            pass
        problems = []
        for message in self.page_errors:
            problems.append(f"page error: {message}")
        for message in self.console_errors:
            if any(pattern.search(message) for pattern in self.allow_console):
                continue
            problems.append(f"console error: {message}")
        for entry in self.failed_requests:
            problems.append(f"failed request: {entry}")
        for entry in self.bad_responses:
            problems.append(f"HTTP error response: {entry}")
        for entry in self.posts:
            problems.append(
                "mutation attempted: {method} {path} body={body}".format(**entry)
            )
        if problems:
            raise AssertionError("runtime was not clean:\n  " + "\n  ".join(problems))

    def close(self):
        try:
            self.context.close()
        except PlaywrightError:
            pass


__all__ = ["Dashboard", "build_fixture"]
