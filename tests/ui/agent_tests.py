"""UI smoke cases for the agent-focused TemuBot harness at /.

Every case uses the mocked API fixture; no live state is touched.
"""

from __future__ import annotations

import copy
import json
import os
import re

from checks import (
    attr,
    check,
    check_contrast,
    check_no_horizontal_overflow,
    contains,
    count,
    eq,
    overflow_metrics,
    text,
    wait_count,
    wait_text,
)
from fixture import build_agent_fixture
from mock import Dashboard
from tests import ui_test

AGENT_TOKEN = "ui-agent-token"


def wait_sel(page, selector, timeout=7000):
    try:
        page.wait_for_selector(selector, state="visible", timeout=timeout)
    except Exception as exc:
        raise AssertionError(f"{selector!r} never became visible") from exc


def wait_function(page, expression, arg=None, timeout=7000, label="condition"):
    try:
        if arg is None:
            page.wait_for_function(expression, timeout=timeout)
        else:
            page.wait_for_function(expression, arg=arg, timeout=timeout)
    except Exception as exc:
        raise AssertionError(f"timed out waiting for {label}") from exc


def wait_timeline(page):
    wait_function(
        page,
        """() => {
          const tl = document.querySelector('#timeline');
          if (!tl) return false;
          if (tl.querySelector('.timeline-loading')) return false;
          return Boolean(tl.querySelector('.msg-row, .empty-state, .approval-card, .activity-row'));
        }""",
        label="timeline content",
    )


def login(d, theme="dark"):
    init = (
        "try{"
        f"localStorage.setItem('dispatch-agent-token',{json.dumps(AGENT_TOKEN)});"
        f"localStorage.setItem('dispatch-theme',{json.dumps(theme)});"
        "}catch(e){}"
    )
    d.context.add_init_script(init)
    d.goto("/")
    wait_sel(d.page, "#app-shell")
    wait_timeline(d.page)
    return d.page


def open_palette(page):
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("Control+k")
    try:
        page.wait_for_selector("#palette-dialog", state="visible", timeout=3000)
    except Exception:
        page.keyboard.press("Control+k")
        wait_sel(page, "#palette-dialog")


def agent_writes(d, method, path):
    return [
        item for item in d.agent_writes
        if item["method"] == method and item["path"] == path
    ]


@ui_test("agent harness auth gate connects, stores the token, and logs out", entry="/")
def test_agent_harness_auth(d: Dashboard):
    d.allow_http.add(401)
    d.allow_console.append(re.compile(r"401|Failed to load resource|agent token", re.I))
    page = d.page
    d.goto("/")
    wait_sel(page, "#auth-screen")
    eq(page.locator("#app-shell").is_hidden(), True, "app hidden before token")
    eq(page.locator("#boot-screen").is_hidden(), True, "boot screen hidden on auth")
    eq(attr(page, "#auth-token", "type"), "password", "token input is masked")
    contains(text(page, ".auth-card"), "~/.dispatch/agent/agent.token", "token path shown")
    eq(
        len([r for r in d.agent_requests if r["path"].startswith("/api/agent/")]),
        0,
        "no agent API request before a token is entered",
    )

    page.fill("#auth-token", "wrong-token")
    page.click("#auth-submit")
    wait_sel(page, "#auth-error")
    contains(text(page, "#auth-error"), "didn't work", "rejected token message")
    eq(page.evaluate("localStorage.getItem('dispatch-agent-token')"), None, "bad token not stored")
    eq(page.locator("#app-shell").is_hidden(), True, "app stays hidden on 401")

    page.fill("#auth-token", AGENT_TOKEN)
    page.click("#auth-submit")
    wait_sel(page, "#app-shell")
    wait_timeline(page)
    eq(page.evaluate("localStorage.getItem('dispatch-agent-token')"), AGENT_TOKEN, "good token stored")
    check(AGENT_TOKEN not in page.content(), "token is never rendered in the DOM")
    eq(text(page, "#topbar-title"), "Main thread", "active session title")
    eq(text(page, "#topbar-sub"), "webchat · 2 messages", "session meta in topbar")

    page.locator("#logout-btn").click()
    wait_sel(page, "#auth-screen")
    eq(page.evaluate("localStorage.getItem('dispatch-agent-token')"), None, "logout clears storage")
    eq(page.locator("#app-shell").is_hidden(), True, "app hidden after logout")


@ui_test("agent harness sessions list switches, searches, and shows archived", entry="/")
def test_agent_harness_sessions(d: Dashboard):
    page = login(d)
    wait_count(page, ".session-row", 2)
    eq(text(page, "#session-count"), "2", "active session count")
    contains(text(page, '.session-row[data-session-id="webchat:main"]'), "Main thread", "main session title")
    contains(text(page, '.session-row[data-session-id="webchat:main"]'), "needs approval", "pending run chip")
    eq(
        page.locator('.session-row[data-session-id="webchat:main"]').get_attribute("data-pinned"),
        "true",
        "pinned session marker",
    )

    page.locator('[data-session-open="webchat:research"]').click()
    wait_text(page, "#topbar-title", "Worktree cleanup")
    wait_text(page, "#topbar-sub", "webchat · 2 messages")
    wait_function(
        page,
        "() => document.querySelector('#timeline').innerText.includes('Why is the worktree still dirty?')",
        label="research session messages",
    )
    check(
        "c=webchat%3Aresearch" in page.url or "c=webchat:research" in page.url,
        "conversation id should be reflected in the URL",
        page.url,
    )
    eq(page.locator(".session-row[data-active='true']").get_attribute("data-session-id"), "webchat:research", "active row")

    page.fill("#session-search", "worktree")
    wait_count(page, ".session-row", 1)
    contains(text(page, ".session-row"), "Worktree cleanup", "search narrows sessions")
    page.fill("#session-search", "")
    wait_count(page, ".session-row", 2)

    page.click("#toggle-archived")
    wait_count(page, ".session-row", 3)
    wait_sel(page, '.session-row[data-session-id="webchat:old"][data-archived="true"]')
    eq(attr(page, "#toggle-archived", "aria-pressed"), "true", "archived toggle pressed")
    contains(text(page, "#toggle-archived"), "Hide archived", "toggle label updates")

    page.locator('[data-session-open="webchat:research"]').click()
    wait_text(page, "#topbar-title", "Worktree cleanup")


@ui_test("agent harness new session, rename, pin, archive, and draft persistence", entry="/")
def test_agent_harness_session_actions(d: Dashboard):
    page = login(d)
    page.click("#new-session")
    wait_count(page, ".session-row", 3)
    wait_text(page, "#topbar-title", "New session")
    wait_sel(page, "#timeline .empty-title")
    contains(text(page, "#timeline .empty-title"), "What are we working on?", "new session empty state")
    creates = agent_writes(d, "POST", "/api/agent/conversations")
    eq(creates[-1]["body"], {}, "new session payload")
    eq(len(d.fixture["agent"]["conversations"]), 4, "conversation created in fixture")

    page.fill("#prompt", "Draft survives a switch")
    page.locator('[data-session-open="webchat:research"]').click()
    wait_text(page, "#topbar-title", "Worktree cleanup")
    eq(page.locator("#prompt").input_value(), "", "other session has no draft")
    page.locator('[data-session-open="webchat:s4"]').click()
    wait_text(page, "#topbar-title", "New session")
    eq(page.locator("#prompt").input_value(), "Draft survives a switch", "draft restored per session")

    page.locator("#topbar-title").click()
    wait_sel(page, "#rename-dialog")
    page.fill("#rename-input", "Build the harness")
    page.locator('#rename-form button[type="submit"]').click()
    wait_text(page, "#topbar-title", "Build the harness")
    wait_function(
        page,
        "() => document.querySelector('.session-row[data-session-id=\"webchat:s4\"] .session-title').textContent === 'Build the harness'",
        label="renamed session row",
    )
    eq(d.fixture["agent"]["conversations"][0]["title"], "Build the harness", "fixture title")
    writes = agent_writes(d, "POST", "/api/agent/conversations")
    eq(writes[-1]["body"]["id"], "webchat:s4", "rename targets created conversation")
    eq(writes[-1]["body"]["title"], "Build the harness", "rename body")

    row = page.locator('.session-row[data-session-id="webchat:s4"]')
    row.locator("[data-session-pin]").click()
    wait_function(
        page,
        "() => document.querySelector('.session-row[data-session-id=\"webchat:s4\"]').dataset.pinned === 'true'",
        label="pinned state",
    )
    eq(d.fixture["agent"]["conversations"][0]["pinned"], True, "fixture pinned")

    page.locator('.session-row[data-session-id="webchat:s4"] [data-session-archive]').click()
    wait_count(page, ".session-row", 2)
    wait_text(page, "#topbar-title", "Main thread")
    eq(d.fixture["agent"]["conversations"][0]["archived"], True, "fixture archived")
    check(
        not page.locator('.session-row[data-session-id="webchat:s4"]').count(),
        "archived session hidden from active list",
    )

    page.click("#toggle-archived")
    wait_count(page, ".session-row", 4)
    archived_row = page.locator('.session-row[data-session-id="webchat:s4"]')
    eq(archived_row.get_attribute("data-archived"), "true", "archived row marked")
    archived_row.locator("[data-session-archive]").click()
    wait_function(
        page,
        "() => document.querySelector('.session-row[data-session-id=\"webchat:s4\"]').dataset.archived === 'false'",
        label="restored state",
    )
    eq(d.fixture["agent"]["conversations"][0]["archived"], False, "fixture restored")


@ui_test("agent harness attaches an image and sends it in the message payload", entry="/")
def test_agent_harness_image_attachment(d: Dashboard):
    page = login(d)
    tiny_png = b"\x89PNG\r\n\x1a\n" + b"ui-image-test" * 8
    page.locator("#image-input").set_input_files({
        "name": "dot.png",
        "mimeType": "image/png",
        "buffer": tiny_png,
    })
    wait_sel(page, ".attachment-chip")
    contains(text(page, ".attachment-chip"), "dot.png", "attachment name shown")
    page.fill("#prompt", "what is in this image?")
    page.locator("#send-btn").click()
    wait_function(
        page,
        """() => {
          const rows = [...document.querySelectorAll('.msg-row.owner .msg-attachment img')];
          return rows.length > 0 && rows.some((img) => img.src.startsWith('blob:'));
        }""",
        label="owner image attachment rendered",
    )
    writes = agent_writes(d, "POST", "/api/agent/message")
    eq(len(writes), 1, "one message posted")
    body = writes[-1]["body"]
    eq(body["text"], "what is in this image?", "message text")
    eq(len(body["images"]), 1, "one image sent")
    eq(body["images"][0]["name"], "dot.png", "image filename sent")
    check(body["images"][0]["data_url"].startswith("data:image/png;base64,"), "image data URL sent")
    eq(count(page, ".attachment-chip"), 0, "attachment preview cleared after send")


@ui_test("agent harness renders agent image messages inline", entry="/")
def test_agent_harness_agent_image_message(d: Dashboard):
    page = login(d)
    agent = d.fixture["agent"]
    next_id = agent["next"]["message"]
    agent["messages"].append({
        "id": next_id,
        "conversation_id": "webchat:main",
        "role": "agent",
        "text": "here it is",
        "created_at": "2026-12-14T05:00:00Z",
        "channel": "webchat",
        "run_id": None,
        "meta": {
            "kind": "chat_image",
            "attachments": [{
                "id": "a" * 24,
                "kind": "image",
                "mime": "image/png",
                "ext": "png",
                "size": 68,
                "name": "shot.png",
                "file": "aaaaaaaaaaaaaaaaaaaaaaaa.png",
                "url": "/api/agent/media/" + "a" * 24,
            }],
        },
    })
    agent["next"]["message"] = next_id + 1
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_function(
        page,
        """() => {
          const img = document.querySelector('.msg-row.agent .msg-attachment img');
          return Boolean(img && img.src.startsWith('blob:'));
        }""",
        label="agent image attachment rendered",
    )
    contains(text(page, ".msg-row.agent .msg-attachment"), "shot.png", "image name shown")
    contains(text(page, f'.msg-row.agent[data-message-id="{next_id}"]'), "here it is", "image caption shown")


@ui_test("agent harness chat sends, escapes HTML, renders markdown, and handles approvals", entry="/")
def test_agent_harness_chat_and_approvals(d: Dashboard):
    page = login(d)
    wait_count(page, "#timeline .approval-card", 1)
    contains(text(page, "#timeline .approval-card"), "A7K2", "inline approval code")
    contains(text(page, "#chat-banner"), "waiting for approval", "chat run banner")

    agent = d.fixture["agent"]
    agent["messages"].append({
        "id": 3,
        "conversation_id": "webchat:main",
        "role": "agent",
        "text": "Checked notes.\n\n```js\nconsole.log('<img src=x onerror=window.__agentXss=1>')\n```\nSee http://example.com/notes",
        "created_at": "2026-12-14T05:00:00Z",
        "channel": "webchat",
        "run_id": 1,
        "meta": {},
    })
    agent["next"]["message"] = 4
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_sel(page, "#timeline .code-block")
    eq(count(page, "#timeline img"), 0, "raw HTML in markdown must stay text")
    eq(page.evaluate("window.__agentXss || 0"), 0, "inline handler never runs")
    contains(text(page, "#timeline"), "See http://example.com/notes", "link text shown")
    link = page.locator('#timeline a[href="http://example.com/notes"]')
    eq(link.count(), 1, "markdown link rendered")
    eq(link.get_attribute("rel"), "noopener noreferrer", "link rel")
    eq(link.get_attribute("target"), "_blank", "link target")
    page.locator("#timeline [data-copy-code]").click()
    wait_sel(page, "#toast-region .toast")
    contains(text(page, "#toast-region"), "Copied", "copy confirmation")

    page.fill("#prompt", "Check the lab")
    page.locator("#prompt").press("Enter")
    wait_function(
        page,
        "() => [...document.querySelectorAll('#timeline .msg-row.owner')].some(n => n.innerText.includes('Check the lab'))",
        label="owner message bubble",
    )
    eq(page.locator("#prompt").input_value(), "", "composer clears after send")
    eq(page.evaluate("localStorage.getItem('dispatch-draft:webchat:main')"), None, "draft cleared after send")
    writes = agent_writes(d, "POST", "/api/agent/message")
    eq(writes[-1]["body"]["text"], "Check the lab", "message body")
    eq(writes[-1]["body"]["conversation_id"], "webchat:main", "message conversation")
    eq(writes[-1]["body"]["channel"], "webchat", "message channel")

    page.locator('#timeline .approval-card [data-decision="approve"]').click()
    wait_count(page, "#timeline .approval-card", 0)
    wait_function(page, "() => document.querySelector('#toast-region').textContent.includes('Approved A7K2.')", label="approval toast")
    eq(agent["approvals"][1]["status"], "approved", "approval approved in fixture")
    resolves = agent_writes(d, "POST", "/api/agent/approvals/resolve")
    eq(resolves[-1]["body"], {"id": "appr_1", "decision": "approve"}, "approval resolve payload")

    second = copy.deepcopy(agent["approvals"][1])
    second.update({
        "id": "appr_2",
        "code": "B8M4",
        "status": "pending",
        "summary": "Send Tomatofu a build update.",
        "run_id": 1,
        "created_at": "2026-12-14T05:02:00Z",
        "expires_at": "2099-01-01T00:00:00Z",
        "resolved_at": None,
    })
    agent["approvals"].append(second)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_count(page, "#timeline .approval-card", 1)
    contains(text(page, "#timeline .approval-card"), "B8M4", "second approval code")
    page.locator('#timeline .approval-card [data-decision="deny"]').click()
    wait_count(page, "#timeline .approval-card", 0)
    eq(second["status"], "denied", "second approval denied in fixture")
    resolves = agent_writes(d, "POST", "/api/agent/approvals/resolve")
    eq(resolves[-1]["body"], {"id": "appr_2", "decision": "deny"}, "deny payload")

    page.fill("#prompt", "   ")
    page.locator("#prompt").press("Enter")
    wait_sel(page, "#composer-error")
    contains(text(page, "#composer-error"), "Write a message first", "empty composer validation")
    eq(len(agent_writes(d, "POST", "/api/agent/message")), 1, "empty message does not POST")


@ui_test("agent harness yolo mode banner and turn off work", entry="/")
def test_agent_harness_yolo_mode(d: Dashboard):
    d.fixture["agent"]["yolo"] = True
    page = login(d)
    wait_sel(page, "#chat-banner")
    contains(text(page, "#chat-banner"), "YOLO mode on", "yolo banner visible")
    page.locator("#chat-banner [data-yolo-off]").click()
    wait_function(
        page,
        "() => !document.querySelector('#chat-banner').innerText.includes('YOLO')",
        label="yolo banner clears",
    )
    writes = agent_writes(d, "POST", "/api/agent/yolo")
    eq(writes[-1]["body"], {"yolo": False}, "yolo toggle payload")


@ui_test("agent harness timeline jobs link to diff, merge, cancel, and runs inspect transcripts", entry="/")
def test_agent_harness_jobs_and_runs(d: Dashboard):
    page = login(d)
    wait_count(page, "#timeline .job-card", 3)
    contains(text(page, '#timeline .job-card[data-job-card="30"]'), "Job #30", "inline job card")
    contains(text(page, '#timeline .job-card[data-job-card="30"]'), "README.md", "inline changed file")
    page.locator('#timeline .job-card[data-job-card="30"] [data-open-job="30"]').click()
    wait_sel(page, "#view-jobs")
    wait_sel(page, "#job-detail .diff-view")
    contains(text(page, "#job-detail"), "dispatch/job-30-ahsan-clone", "branch shown")
    contains(text(page, "#job-detail .diff-view"), "New setup line with the agent daemon port.", "diff add line")
    count_add = count(page, "#job-detail .diff-line.add")
    check(count_add >= 2, "diff has added lines", f"count={count_add}")
    page.locator('#job-detail [data-merge-job="30"]').click()
    wait_sel(page, "#confirm-dialog")
    contains(text(page, "#confirm-dialog"), "Merge job #30", "merge confirm title")
    page.click("#confirm-ok")
    wait_function(
        page,
        "() => document.querySelector('#job-detail').innerText.includes('merged')",
        label="merged job detail",
    )
    eq(d.fixture["agent"]["jobs"][1]["result"]["merged"], True, "fixture job merged")
    merges = agent_writes(d, "POST", "/api/agent/jobs/30/merge")
    eq(len(merges), 1, "merge request sent")

    page.locator('#job-filters [data-job-filter="failed"]').click()
    wait_count(page, "#jobs-list .list-row", 1)
    contains(text(page, "#jobs-list .list-row"), "sample-project", "failed job row")
    page.locator('#jobs-list [data-job-open="29"]').click()
    wait_function(
        page,
        "() => document.querySelector('#job-detail').innerText.includes('outside allowed paths')",
        label="failed job error",
    )
    page.locator('#job-filters [data-job-filter="all"]').click()
    wait_count(page, "#jobs-list .list-row", 3)
    page.locator('#jobs-list [data-job-open="31"]').click()
    page.locator('#job-detail [data-cancel-job="31"]').click()
    wait_function(
        page,
        "() => document.querySelector('#job-detail').innerText.includes('cancelled')",
        label="cancelled job detail",
    )
    eq(d.fixture["agent"]["jobs"][0]["status"], "cancelled", "fixture job cancelled")
    eq(len(agent_writes(d, "POST", "/api/agent/jobs/31/cancel")), 1, "cancel request sent")

    page.locator('#primary-nav [data-view="runs"]').click()
    wait_sel(page, "#view-runs")
    wait_count(page, "#runs-list .list-row", 3)
    page.locator('#runs-list [data-run-open="3"]').click()
    wait_function(
        page,
        "() => document.querySelector('#run-detail').innerText.includes('Started job #30')",
        label="run transcript",
    )
    detail = text(page, "#run-detail")
    contains(detail, "coding_start", "tool call in transcript")
    contains(detail, "TOOL AUDIT", "audit section")
    contains(text(page, "#run-detail .audit-table"), "coding_start", "audit row tool")
    check(
        any(r["path"] == "/api/agent/runs/3" for r in d.agent_requests),
        "run detail endpoint requested",
    )
    check(
        any(r["path"] == "/api/agent/audit" and r["query"].get("run_id") == ["3"] for r in d.agent_requests),
        "run audit endpoint requested",
    )

    page.locator('#primary-nav [data-view="chat"]').click()
    wait_sel(page, "#view-chat")
    page.locator('[data-inspector-tab="events"]').click()
    wait_sel(page, "#inspector-events .inspector-event")
    check(count(page, "#inspector-events .inspector-event") >= 4, "global event list populated")


@ui_test("agent harness approvals view filters and reports stale conflicts", entry="/")
def test_agent_harness_approvals_view(d: Dashboard):
    d.allow_http.add(409)
    d.allow_console.append(re.compile(r"409|Failed to load resource|approval already resolved", re.I))
    page = login(d)
    page.locator('#primary-nav [data-view="approvals"]').click()
    wait_sel(page, "#view-approvals")
    wait_count(page, "#approvals-list .approval-card", 1)
    eq(text(page, "#approvals-title"), "Approvals", "view heading")
    contains(text(page, "#approvals-list .approval-card"), "A7K2", "pending card")

    page.locator('[data-approval-filter="all"]').click()
    wait_count(page, "#approvals-list .approval-card", 2)
    page.locator('[data-approval-filter="resolved"]').click()
    wait_count(page, "#approvals-list .approval-card", 1)
    contains(text(page, "#approvals-list .approval-card"), "approved", "resolved status chip")
    eq(count(page, "#approvals-list .approval-card [data-decision]"), 0, "resolved card has no actions")
    page.locator('[data-approval-filter="pending"]').click()
    wait_count(page, "#approvals-list .approval-card", 1)

    agent = d.fixture["agent"]
    third = copy.deepcopy(agent["approvals"][1])
    third.update({
        "id": "appr_3",
        "code": "C9N1",
        "status": "pending",
        "summary": "Send Roger a stale approval.",
        "created_at": "2026-12-14T05:04:00Z",
        "expires_at": "2099-01-01T00:00:00Z",
        "resolved_at": None,
    })
    agent["approvals"].append(third)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_count(page, "#approvals-list .approval-card", 2)
    third["status"] = "expired"
    page.locator('#approvals-list .approval-card[data-approval-id="appr_3"] [data-decision="approve"]').click()
    wait_count(page, "#approvals-list .approval-card", 1)
    wait_sel(page, "#toast-region .toast")
    contains(text(page, "#toast-region"), "already resolved", "stale approval error toast")
    eq(third["status"], "expired", "stale approval stays expired")

    page.locator('#approvals-list .approval-card[data-approval-id="appr_1"] [data-decision="approve"]').click()
    wait_count(page, "#approvals-list .approval-card", 0)
    wait_sel(page, "#approvals-list .empty-state")
    contains(text(page, "#approvals-list .empty-state"), "No approvals waiting", "empty approvals copy")
    eq(agent["approvals"][1]["status"], "approved", "pending approval approved")


@ui_test("agent harness tools view searches, toggles MCP tools, adds, refreshes, and deletes", entry="/")
def test_agent_harness_tools(d: Dashboard):
    page = login(d)
    page.locator('#primary-nav [data-view="tools"]').click()
    wait_sel(page, "#view-tools")
    wait_count(page, "#mcp-list .mcp-card", 2)
    wait_count(page, "#tools-list .tool-row", 9)
    eq(text(page, "#tools-count"), "9 of 9", "tool count")
    contains(text(page, "#tools-list"), "mcp__filesystem__write_file", "MCP tool name")

    page.fill("#tool-search", "write")
    wait_count(page, "#tools-list .tool-row", 1)
    eq(text(page, "#tools-count"), "1 of 9", "filtered tool count")
    page.fill("#tool-search", "")
    wait_count(page, "#tools-list .tool-row", 9)

    toggle = page.locator('[data-toggle-tool-server="filesystem"][data-toggle-tool-name="write_file"]')
    eq(toggle.get_attribute("aria-checked"), "false", "disabled tool switch")
    toggle.click()
    wait_function(
        page,
        "() => document.querySelector('[data-toggle-tool-server=\"filesystem\"][data-toggle-tool-name=\"write_file\"]').getAttribute('aria-checked') === 'true'",
        label="tool toggled on",
    )
    eq(d.fixture["agent"]["mcp"][0]["tools"][1]["enabled"], True, "fixture MCP tool enabled")
    writes = agent_writes(d, "POST", "/api/agent/mcp/filesystem/tools/write_file")
    eq(writes[-1]["body"], {"enabled": True}, "tool toggle payload")

    page.click("#open-mcp-dialog")
    wait_sel(page, "#mcp-dialog")
    page.fill('#mcp-form input[name="name"]', "notes")
    page.fill('#mcp-form input[name="command"]', "npx")
    page.fill('#mcp-form textarea[name="args"]', "-y\nnotes-mcp")
    page.fill('#mcp-form textarea[name="env"]', "NOTES_DIR=/tmp")
    page.click("#mcp-save")
    wait_count(page, "#mcp-list .mcp-card", 3)
    wait_sel(page, '#mcp-list [data-mcp-server="notes"]')
    creates = agent_writes(d, "POST", "/api/agent/mcp")
    eq(creates[-1]["body"]["name"], "notes", "MCP server name")
    eq(creates[-1]["body"]["transport"], "stdio", "MCP transport")
    eq(creates[-1]["body"]["command"], "npx", "MCP command")
    eq(creates[-1]["body"]["args"], ["-y", "notes-mcp"], "MCP args")
    eq(creates[-1]["body"]["env"], {"NOTES_DIR": "/tmp"}, "MCP env")
    eq(page.locator("#mcp-dialog").is_hidden(), True, "dialog closes after save")
    wait_count(page, "#tools-list .tool-row", 10)

    page.click("#open-mcp-dialog")
    wait_sel(page, "#mcp-dialog")
    page.select_option("#mcp-transport", "http")
    eq(page.locator('[data-mcp-field="http"]').is_visible(), True, "http field visible")
    eq(page.locator('[data-mcp-field="stdio"]').first.is_visible(), False, "stdio fields hidden")
    page.fill('#mcp-form input[name="name"]', "remote")
    page.fill('#mcp-form input[name="url"]', "http://127.0.0.1:9000/mcp")
    page.fill('#mcp-form textarea[name="headers"]', "x-api-key=test-secret\nX-Trace=abc")
    page.click("#mcp-save")
    wait_count(page, "#mcp-list .mcp-card", 4)
    creates = agent_writes(d, "POST", "/api/agent/mcp")
    eq(creates[-1]["body"]["url"], "http://127.0.0.1:9000/mcp", "MCP http url")
    eq(creates[-1]["body"]["headers"], {"x-api-key": "test-secret", "X-Trace": "abc"}, "MCP http headers")
    check("command" not in creates[-1]["body"], "http server omits command")

    page.locator('[data-mcp-refresh="notes"]').click()
    wait_function(
        page,
        "() => document.querySelector('#toast-region').textContent.includes('Refreshed notes.')",
        label="refresh toast",
    )
    eq(len(agent_writes(d, "POST", "/api/agent/mcp/notes/refresh")), 1, "refresh request")

    page.locator('[data-mcp-delete="notes"]').click()
    wait_sel(page, "#confirm-dialog")
    page.click("#confirm-ok")
    wait_count(page, "#mcp-list .mcp-card", 3)
    eq(len(agent_writes(d, "DELETE", "/api/agent/mcp/notes")), 1, "delete request")


@ui_test("agent harness memory and automations add, search, toggle, run, cancel, and delete", entry="/")
def test_agent_harness_memory_and_automations(d: Dashboard):
    page = login(d)
    page.locator('#primary-nav [data-view="memory"]').click()
    wait_sel(page, "#view-memory")
    wait_count(page, "#memory-list .card", 2)
    page.fill("#memory-search", "lake")
    wait_count(page, "#memory-list .card", 1)
    contains(text(page, "#memory-list .card"), "lake trip", "memory search")
    page.fill("#memory-search", "")

    page.fill('#memory-form input[name="content"]', "Tomatofu likes the lake.")
    page.fill('#memory-form input[name="scope"]', "tomatofu")
    page.click('#memory-form button[type="submit"]')
    wait_count(page, "#memory-list .card", 3)
    writes = agent_writes(d, "POST", "/api/agent/memory")
    eq(writes[-1]["body"], {"content": "Tomatofu likes the lake.", "scope": "tomatofu"}, "memory payload")
    page.locator('#memory-list .card[data-memory-id="13"] [data-delete-memory]').click()
    wait_count(page, "#memory-list .card", 2)
    eq(len(agent_writes(d, "DELETE", "/api/agent/memory/13")), 1, "memory delete request")

    page.locator('#primary-nav [data-view="automations"]').click()
    wait_sel(page, "#view-automations")
    wait_count(page, "#reminders-list .card", 2)
    wait_count(page, "#routines-list .card", 1)
    page.fill('#reminder-form input[name="text"]', "Check the build log.")
    page.fill('#reminder-form input[name="minutes"]', "15")
    page.click('#reminder-form button[type="submit"]')
    wait_count(page, "#reminders-list .card", 3)
    writes = agent_writes(d, "POST", "/api/agent/reminders")
    eq(writes[-1]["body"]["text"], "Check the build log.", "reminder text")
    eq(writes[-1]["body"]["delay_seconds"], 900, "reminder delay")
    page.locator('#reminders-list [data-reminder-id="33"] [data-cancel-reminder]').click()
    wait_function(
        page,
        "() => document.querySelector('#reminders-list [data-reminder-id=\"33\"]').dataset.status === 'cancelled'",
        label="reminder cancelled",
    )
    eq(len(agent_writes(d, "DELETE", "/api/agent/reminders/33")), 1, "reminder cancel request")

    page.fill('#routine-form input[name="name"]', "Friday build check")
    page.fill('#routine-form input[name="schedule"]', "0 17 * * 5")
    page.fill('#routine-form textarea[name="prompt"]', "Check CI and list failed jobs.")
    page.click('#routine-form button[type="submit"]')
    wait_count(page, "#routines-list .card", 2)
    writes = agent_writes(d, "POST", "/api/agent/routines")
    eq(writes[-1]["body"], {
        "name": "Friday build check",
        "prompt": "Check CI and list failed jobs.",
        "schedule": "0 17 * * 5",
        "enabled": True,
    }, "routine create payload")
    page.locator('[data-toggle-routine="42"]').click()
    wait_function(
        page,
        "() => document.querySelector('[data-toggle-routine=\"42\"]').getAttribute('aria-checked') === 'false'",
        label="routine toggled off",
    )
    eq(d.fixture["agent"]["routines"][1]["enabled"], False, "fixture routine disabled")
    page.locator('[data-run-routine="42"]').click()
    wait_function(
        page,
        "() => document.querySelector('#routine-status').textContent.includes('Started run #')",
        label="routine run confirmation",
    )
    eq(len(agent_writes(d, "POST", "/api/agent/routines/42/run")), 1, "routine run request")
    page.locator('[data-delete-routine="42"]').click()
    wait_count(page, "#routines-list .card", 1)
    eq(len(agent_writes(d, "DELETE", "/api/agent/routines/42")), 1, "routine delete request")


@ui_test("agent harness command palette and keyboard shortcuts work", entry="/")
def test_agent_harness_palette_and_shortcuts(d: Dashboard):
    page = login(d)
    open_palette(page)
    eq(page.evaluate("document.activeElement && document.activeElement.id"), "palette-input", "palette input focused")
    page.fill("#palette-input", "new session")
    wait_function(
        page,
        "() => [...document.querySelectorAll('#palette-results .palette-item-label')].some(n => n.textContent.includes('New session'))",
        label="palette new session result",
    )
    page.keyboard.press("Enter")
    wait_count(page, ".session-row", 3)
    wait_text(page, "#topbar-title", "New session")
    eq(len(agent_writes(d, "POST", "/api/agent/conversations")), 1, "palette action created session")

    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("/")
    eq(page.evaluate("document.activeElement && document.activeElement.id"), "session-search", "slash focuses session search")
    page.fill("#session-search", "")
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("?")
    wait_sel(page, "#shortcuts-dialog")
    contains(text(page, "#shortcuts-dialog"), "Command palette", "shortcut dialog content")
    page.keyboard.press("Escape")
    wait_function(page, "() => !document.querySelector('#shortcuts-dialog').open", label="shortcuts dialog closed")

    open_palette(page)
    page.keyboard.press("Escape")
    wait_function(page, "() => !document.querySelector('#palette-dialog').open", label="palette closed on escape")


@ui_test("agent harness inspector tabs and context actions work", entry="/")
def test_agent_harness_inspector(d: Dashboard):
    page = login(d)
    wait_sel(page, "#inspector")
    eq(page.locator(".shell.inspector-visible").count(), 1, "inspector visible on desktop")
    contains(text(page, "#inspector-context"), "muse-ember-1.1", "model in context")
    contains(text(page, "#inspector-context"), "CURRENT SESSION", "current session card")
    contains(text(page, "#inspector-context"), "DISCORD PRESENCE", "presence card")
    contains(text(page, "#inspector-context .presence-row[data-status='online']"), "Roger", "online friend listed")
    contains(text(page, "#inspector-context"), "VS Code", "presence activity listed")
    contains(text(page, "#inspector-context"), "inbox-triage", "skills loaded")
    contains(text(page, "#inspector-context"), "ahsan-clone", "projects listed")

    page.locator('[data-inspector-tab="approvals"]').click()
    wait_count(page, "#inspector-approvals .approval-card", 1)
    page.locator('#inspector-approvals [data-decision="deny"]').click()
    wait_count(page, "#inspector-approvals .approval-card", 0)
    eq(d.fixture["agent"]["approvals"][1]["status"], "denied", "inspector denial")

    page.locator('[data-inspector-tab="events"]').click()
    wait_sel(page, "#inspector-events .inspector-event")
    page.locator("#inspector-close").click()
    eq(page.locator(".shell.inspector-visible").count(), 0, "inspector closes")
    eq(page.locator("#inspector").is_hidden(), True, "inspector hidden")
    page.locator("#inspector-toggle").click()
    wait_sel(page, "#inspector")
    eq(page.locator(".shell.inspector-visible").count(), 1, "inspector reopens")
    page.locator('[data-inspector-tab="context"]').click()
    page.locator("#inspector-context [data-rename-session]").click()
    wait_sel(page, "#rename-dialog")
    page.click("#rename-cancel")
    wait_function(page, "() => !document.querySelector('#rename-dialog').open", label="rename cancelled")


@ui_test("agent harness shows empty and failed states with retry", entry="/")
def test_agent_harness_empty_and_error_states(d: Dashboard):
    agent = d.fixture["agent"]
    agent["messages"] = []
    agent["events"] = []
    agent["approvals"] = []
    agent["runs"] = []
    agent["jobs"] = []
    agent["memory"] = []
    agent["reminders"] = []
    agent["routines"] = []
    agent["mcp"] = []
    agent["tools"] = []
    agent["conversations"] = [{
        "id": "webchat:main",
        "title": "Main thread",
        "channel": "webchat",
        "pinned": True,
        "archived": False,
        "created_at": "2026-12-14T05:00:00Z",
        "updated_at": "2026-12-14T05:00:00Z",
        "last_message": "",
        "last_message_at": None,
        "last_role": "",
        "message_count": 0,
        "pending_approvals": 0,
        "active_run": None,
    }]
    page = login(d)
    wait_sel(page, "#timeline .empty-title")
    contains(text(page, "#timeline .empty-title"), "What are we working on?", "chat empty state")
    contains(text(page, "#timeline .empty-copy"), "Every side effect stops for your approval.", "chat empty copy")

    page.locator('#primary-nav [data-view="approvals"]').click()
    wait_sel(page, "#approvals-list .empty-state")
    contains(text(page, "#approvals-list .empty-state"), "No approvals waiting", "approvals empty")

    page.locator('#primary-nav [data-view="runs"]').click()
    wait_sel(page, "#runs-list .empty-state")
    contains(text(page, "#runs-list .empty-state"), "No runs here", "runs empty")

    page.locator('#primary-nav [data-view="jobs"]').click()
    wait_sel(page, "#jobs-list .empty-state")
    contains(text(page, "#jobs-list .empty-state"), "No coding jobs", "jobs empty")

    page.locator('#primary-nav [data-view="tools"]').click()
    wait_sel(page, "#mcp-list .empty-state")
    contains(text(page, "#mcp-list .empty-state"), "No MCP servers configured", "tools empty")
    wait_sel(page, "#tools-list .empty-state")
    contains(text(page, "#tools-list .empty-state"), "No tools discovered", "tool list empty")

    page.locator('#primary-nav [data-view="memory"]').click()
    wait_sel(page, "#memory-list .empty-state")
    contains(text(page, "#memory-list .empty-state"), "No memories yet", "memory empty")

    page.locator('#primary-nav [data-view="automations"]').click()
    wait_sel(page, "#reminders-list .empty-state")
    wait_sel(page, "#routines-list .empty-state")


@ui_test("agent harness surfaces failed requests and retries", entry="/")
def test_agent_harness_error_retry(d: Dashboard):
    d.allow_http.add(500)
    d.allow_console.append(re.compile(r"500|Failed to load resource|approvals unavailable", re.I))
    d.overrides["GET /api/agent/approvals"] = (500, {"error": "approvals unavailable"})
    page = login(d)
    wait_sel(page, "#global-banner")
    contains(text(page, "#global-banner"), "approvals unavailable", "global error banner")
    page.locator('#primary-nav [data-view="approvals"]').click()
    wait_sel(page, "#approvals-list .form-error")
    contains(text(page, "#approvals-list .form-error"), "Couldn't load approvals: approvals unavailable", "approvals error")
    d.overrides.pop("GET /api/agent/approvals")
    page.locator("#global-banner-retry").click()
    wait_function(page, "() => document.querySelector('#global-banner').hidden", label="error banner clears")
    wait_count(page, "#approvals-list .approval-card", 1)


@ui_test("agent harness stays responsive at 390, 768, 1024, and 1440", entry="/")
def test_agent_harness_responsive(browser):
    for width, height in ((390, 844), (768, 1024), (1024, 768), (1440, 900)):
        d = Dashboard(
            browser,
            base_url=os.environ.get("DISPATCH_UI_BASE_URL", "http://127.0.0.1:8789"),
            fixture=build_agent_fixture(),
            viewport={"width": width, "height": height},
            entry="/",
        )
        try:
            page = login(d)
            check_no_horizontal_overflow(page, f"{width}px agent harness")
            eq(page.locator("#app-shell").is_visible(), True, f"{width}px shell visible")
            geometry = page.evaluate(
                """() => {
                  const visible = (el) => {
                    if (!el) return false;
                    const style = getComputedStyle(el);
                    const rect = el.getBoundingClientRect();
                    return !el.hidden && style.display !== 'none' && style.visibility !== 'hidden'
                      && rect.width > 0 && rect.height > 0 && rect.right > 0 && rect.left < innerWidth;
                  };
                  const controls = [...document.querySelectorAll('#app-shell button, #app-shell input, #app-shell textarea, #app-shell select')]
                    .filter((el) => visible(el) && !el.disabled)
                    .map((el) => {
                      const rect = el.getBoundingClientRect();
                      return {text: (el.textContent || el.getAttribute('aria-label') || el.name || '').trim().slice(0, 26),
                              tag: el.tagName, h: Math.round(rect.height * 10) / 10};
                    });
                  const sidebar = document.querySelector('#sidebar').getBoundingClientRect();
                  const main = document.querySelector('.main-col').getBoundingClientRect();
                  const inspector = document.querySelector('#inspector');
                  return {controls, sidebarX: sidebar.x, sidebarW: sidebar.width, mainX: main.x, mainW: main.width,
                          inspectorVisible: !inspector.hidden};
                }"""
            )
            minimum = 24
            short = [item for item in geometry["controls"] if item["h"] < minimum - 0.5]
            check(not short, f"{width}px controls below {minimum}px", f"{short[:8]}")
            if width <= 900:
                eq(page.locator("#menu-btn").is_visible(), True, f"{width}px menu button visible")
                check(geometry["sidebarX"] < 0, f"{width}px sidebar starts off-canvas", str(geometry["sidebarX"]))
                page.locator("#menu-btn").click()
                wait_function(
                    page,
                    "() => document.querySelector('#sidebar').getBoundingClientRect().x >= -1",
                    label="sidebar drawer opens",
                )
                page.locator("#shell-backdrop").click(position={"x": width - 12, "y": 120})
                wait_function(
                    page,
                    "() => document.querySelector('#sidebar').getBoundingClientRect().x < 0",
                    label="sidebar drawer closes",
                )
            else:
                check(geometry["sidebarX"] >= 0, f"{width}px sidebar visible", str(geometry["sidebarX"]))
                check(abs(geometry["mainX"] - (geometry["sidebarX"] + geometry["sidebarW"])) <= 2,
                      f"{width}px main sits next to sidebar")
            if width >= 1440:
                eq(geometry["inspectorVisible"], True, f"{width}px inspector visible by default")
            else:
                eq(geometry["inspectorVisible"], False, f"{width}px inspector hidden until opened")
                page.locator("#inspector-toggle").click()
                wait_sel(page, "#inspector")
                page.locator("#inspector-close").click()
                wait_function(page, "() => document.querySelector('#inspector').hidden", label="inspector closes")
            d.finish()
        finally:
            d.close()


@ui_test("agent harness dark and light contrast pass AA", entry="/")
def test_agent_harness_contrast(d: Dashboard):
    page = login(d, theme="dark")
    specs = [
        ("body text", "body"),
        ("brand wordmark", ".app-header .wordmark"),
        ("active session title", ".session-row[data-active='true'] .session-title"),
        ("session meta", ".session-row[data-active='true'] .session-meta"),
        ("nav label", "#primary-nav .nav-label"),
        ("agent message", ".msg-row.agent .msg-content"),
        ("owner message", ".msg-row.owner .msg-content"),
        ("activity text", ".activity-row .activity-text"),
        ("activity time", ".activity-row .activity-time"),
        ("approval summary", ".approval-card .approval-summary"),
        ("approval expiry", ".approval-card .approval-expiry"),
        ("approval meta", ".approval-card .approval-meta"),
        ("composer hint", ".composer-hint"),
        ("inspector dt", ".inspector-kv dt"),
        ("inspector dd", ".inspector-kv dd"),
        ("presence status", ".presence-row .presence-status"),
        ("presence activity", ".presence-row .presence-activity"),
        ("count label", ".count-cell span"),
        ("status chip", ".status-chip"),
        ("sidebar mini sub", ".agent-mini-sub"),
        ("sync time", ".sync-time"),
    ]
    minimum = check_contrast(page, specs, 4.5, "dark agent harness contrast")
    check(minimum >= 4.5, "dark contrast ratio", str(minimum))
    page.locator("#theme-toggle").click()
    wait_function(page, "() => document.documentElement.dataset.theme === 'light'", label="light theme applied")
    page.wait_for_timeout(100)
    check_contrast(page, specs, 4.5, "light agent harness contrast")
    page.locator("#theme-toggle").click()
    wait_function(page, "() => document.documentElement.dataset.theme === 'dark'", label="dark theme restored")
