"""The Dispatch UI smoke cases.

Run with:

    harness/.venv/bin/python tests/ui/smoke.py

Each case gets a fresh browser context, a fresh fixture, and a route handler
that answers every /api/* call locally. The suite never mutates live state.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from urllib.parse import quote

from checks import (
    Failure,
    attr,
    box,
    check,
    check_contrast,
    check_focus_ring,
    check_no_horizontal_overflow,
    contains,
    count,
    eq,
    focus_info,
    focus_key,
    overflow_metrics,
    text,
    wait_count,
    wait_text,
)
from mock import Dashboard
from fixture import TARGET_AT, TARGET_THREAD_ID


@dataclass
class Case:
    name: str
    fn: object
    xfail: bool = False
    note: str = ""
    entry: str = "/harness.html"


CASES: list[Case] = []


def ui_test(name, xfail=False, note="", entry="/harness.html"):
    def register(fn):
        CASES.append(Case(name=name, fn=fn, xfail=xfail, note=note, entry=entry))
        return fn

    return register


def qv(d: Dashboard, key):
    values = d.query().get(key)
    return values[-1] if values else None


def wait_url(d: Dashboard, fragment, timeout=7000):
    try:
        d.page.wait_for_function(
            "(fragment) => location.search.includes(fragment)", arg=fragment, timeout=timeout
        )
    except Exception as exc:
        raise Failure(
            f"URL never contained {fragment!r}\n    actual: {d.page.url}"
        ) from exc


def wait_selector(page, selector, timeout=7000):
    try:
        page.wait_for_selector(selector, state="visible", timeout=timeout)
    except Exception as exc:
        raise Failure(f"{selector!r} never became visible") from exc


def wait_hidden(page, selector, timeout=7000):
    try:
        page.wait_for_selector(selector, state="hidden", timeout=timeout)
    except Exception as exc:
        raise Failure(f"{selector!r} never became hidden") from exc


def open_goal_editor(page, lane):
    page.locator(f'.goal-row[data-lane="{lane}"] .goal-line').click()
    wait_selector(page, "#goal-list .goal-editor")


def editor_geometry(page):
    return page.evaluate(
        """() => {
          const el = document.querySelector('#goal-list .goal-editor');
          const list = document.querySelector('#goal-list');
          if (!el || !list) return null;
          const style = getComputedStyle(el);
          const editor = el.getBoundingClientRect();
          const grid = list.getBoundingClientRect();
          const rows = [...document.querySelectorAll('#goal-list .goal-row')];
          const lastRow = rows.length ? rows[rows.length - 1].getBoundingClientRect() : null;
          return {
            start: style.gridColumnStart,
            end: style.gridColumnEnd,
            columns: style.gridTemplateColumns,
            editor: {x: editor.x, y: editor.y, width: editor.width, height: editor.height},
            grid: {x: grid.x, y: grid.y, width: grid.width, height: grid.height},
            lastRowBottom: lastRow ? lastRow.bottom : null,
          };
        }"""
    )


INBOX_CONTRAST = [
    ("body copy", "body"),
    ("live state", "#state-text"),
    ("last poll", "#last-poll"),
    ("brand wordmark", "#home .wordmark"),
    ("all-lanes chip", '#lane-list .lane[data-lane=""]'),
    ("lane chip", '#lane-list .lane[data-lane="friend5"]'),
    ("active view tab", '#viewbar .viewtab[aria-pressed="true"]'),
    ("idle view tab", '#viewbar .viewtab[data-view="lanes"]'),
    ("needs heading", "#needs .panel-head h2"),
    ("needs text", "#needs-list .need-text"),
    ("needs time", "#needs-list .need-time"),
    ("goals heading", "#goals .panel-head h2"),
    ("goal name", '.goal-row[data-lane="friend5"] .goal-name'),
    ("goal text", '.goal-row[data-lane="friend5"] .goal-text'),
    ("goal status", '.goal-row[data-lane="friend5"] .goal-status'),
    ("empty goal name", '.goal-row[data-lane="friend1"] .goal-name'),
    ("thread name", '#thread-list .thread[data-thread="t-friend5"] .thread-name'),
    ("thread preview", '#thread-list .thread[data-thread="t-friend5"] .thread-preview'),
    ("thread time", '#thread-list .thread[data-thread="t-friend5"] .thread-meta'),
    ("thread goal chip", '#thread-list .thread[data-thread="t-friend5"] .thread-goal'),
    ("thread AI state", '#thread-list .thread[data-thread="t-friend5"] .thread-state[data-state="ai"]'),
    ("thread paused state", '#thread-list .thread[data-thread="t-kaida"] .thread-state[data-state="paused"]'),
    ("thread active state", '#thread-list .thread[data-thread="t-friend4"] .thread-state[data-state="active"]'),
    ("thread presence online", '#thread-list .thread[data-thread="t-friend5"] .presence'),
    ("held chip", '.chip[data-kind="held"]'),
    ("replied chip", '.chip[data-kind="replied"]'),
    ("failed chip", '.chip[data-kind="error"]'),
    ("failed count", "#log-failed"),
    ("theme button", "#theme"),
    ("pause button", "#pause"),
    ("search field", "#search"),
]

CONV_CONTRAST = [
    ("conversation title", "#conv-title"),
    ("conversation meta", "#conv-meta"),
    ("goal line", "#conv-goal"),
    ("back button", "#conv-back"),
    ("pause AI button", "#conv-stop"),
    ("friend author", '.msg[data-who="them"] .msg-author'),
    ("friend time", '.msg[data-who="them"] .msg-head time'),
    ("friend bubble", '.msg[data-who="them"] .msg-text'),
    ("your bubble", '.msg[data-who="me"] .msg-text'),
    ("AI bubble", '.msg[data-who="ai"] .msg-text'),
    ("AI chip", '.msg[data-who="ai"] .chip[data-kind="ai"]'),
]

LANES_CONTRAST = [
    ("lane switch", "#profile-switch"),
]

VOICES_CONTRAST = [
    ("persona badge", ".persona-badge"),
]


def seed_error_activity(d: Dashboard):
    item = dict(d.fixture["activity"][1])
    item.update(
        {
            "id": "m-error",
            "text": "failed outbound reply",
            "priority": "casual",
            "reply": None,
            "reply_status": "error",
            "skip": None,
            "reason": "send failed",
        }
    )
    d.fixture["activity"].append(item)
    d.fixture["status"]["counts"]["errors"] = 2


def tune_contrast_fixture(d: Dashboard):
    seed_error_activity(d)
    for thread in d.fixture["threads"]:
        if thread["thread_id"] == "t-friend4":
            thread["active"] = True


# ---------------------------------------------------------------------------
# 1. inbox
# ---------------------------------------------------------------------------


@ui_test("inbox shows goals, threads, needs, counts, and lane filtering")
def test_inbox(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)

    eq(count(page, ".goal-row"), 6, "six lane goal slots")
    eq(count(page, "#thread-list .thread"), 7, "visible threads")
    eq(count(page, ".need-row"), 1, "needs rows")
    eq(text(page, "#needs-count"), "1", "needs count")
    eq(text(page, "#goals-count"), "2", "goals count")
    eq(text(page, "#threads-count"), "7", "threads count")
    eq(count(page, "#lane-list .lane"), 8, "lane chips (All + 6 lanes + Group DMs)")

    needs = box(page, "#needs")
    goals = box(page, "#goals")
    threads = box(page, "#threads")
    check(
        needs["y"] < goals["y"] < threads["y"],
        "inbox order should be Needs, manipulate mode, Threads",
        f"needs.y={needs['y']:.1f} goals.y={goals['y']:.1f} threads.y={threads['y']:.1f}",
    )

    eq(
        attr(page, '#thread-list .thread[data-thread="t-kaida"]', "data-state"),
        "paused",
        "Kaida row is marked paused",
    )
    eq(
        attr(page, '#thread-list .thread[data-thread="t-tomato"]', "data-state"),
        "ai",
        "Friend3 row is marked AI",
    )
    eq(
        attr(page, '#thread-list .thread[data-thread="t-friend5"]', "data-presence"),
        "online",
        "Friend5 row carries Discord presence",
    )
    contains(
        text(page, '#thread-list .thread[data-thread="t-friend5"] .presence'),
        "online",
        "Friend5 presence label",
    )
    eq(
        attr(page, '#thread-list .thread[data-thread="t-tomato"]', "data-presence"),
        "dnd",
        "Friend3 presence is dnd",
    )
    page.locator('.lane[data-lane="friend5"]').click()
    wait_count(page, "#thread-list .thread", 1)
    wait_url(d, "lane=friend5")
    eq(count(page, "#thread-list .thread"), 1, "Friend5 filter threads")
    eq(attr(page, "#thread-list .thread", "data-thread"), "t-friend5", "Friend5 filter thread id")
    eq(count(page, ".goal-row"), 6, "goal slots stay global under a lane filter")
    eq(count(page, ".goal-editor"), 0, "lane filter must not open a goal editor")
    eq(
        attr(page, '.lane[data-lane="friend5"]', "aria-pressed"),
        "true",
        "Friend5 chip is selected",
    )
    eq(
        attr(page, '.lane[data-lane=""]', "aria-pressed"),
        "false",
        "All lanes chip is not selected",
    )

    page.locator('.lane[data-lane=""]').click()
    wait_count(page, "#thread-list .thread", 7)
    eq(qv(d, "lane"), None, "All lanes clears the lane query")
    eq(count(page, "#lane-list .lane"), 8, "lane chips after All lanes")


# ---------------------------------------------------------------------------
# 1b. clear pauses
# ---------------------------------------------------------------------------


@ui_test("clear-pauses label is scoped to the active lane filter")
def test_clear_pause_label_scoped(d: Dashboard):
    for thread in d.fixture["threads"]:
        if thread["thread_id"] == "t-friend5":
            thread["paused"] = True

    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    eq(page.locator("#thread-clear").is_visible(), True, "clear-pauses visible on All lanes")
    eq(text(page, "#thread-clear"), "clear all 2 pauses", "clear-pauses count on All lanes")

    page.locator('.lane[data-lane="friend5"]').click()
    wait_count(page, "#thread-list .thread", 1)
    eq(page.locator("#thread-clear").is_visible(), True, "clear-pauses visible on Friend5")
    eq(text(page, "#thread-clear"), "clear the pause", "clear-pauses label is scoped to Friend5")

    page.locator('.lane[data-lane="kaida"]').click()
    wait_count(page, "#thread-list .thread", 1)
    eq(text(page, "#thread-clear"), "clear the pause", "clear-pauses label is scoped to Kaida")

    page.locator('.lane[data-lane="friend1"]').click()
    wait_count(page, "#thread-list .thread", 1)
    eq(page.locator("#thread-clear").is_hidden(), True, "no clear-pauses on a lane without pauses")


# ---------------------------------------------------------------------------
# 2. goal editor
# ---------------------------------------------------------------------------


@ui_test("goal editor is one full-width row under a six-slot grid and moves between lanes")
def test_goal_editor(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, ".goal-row", 6)

    open_goal_editor(page, "friend5")
    eq(count(page, ".goal-editor"), 1, "one goal editor")
    eq(count(page, ".goal-row"), 6, "six goal slots remain")
    eq(count(page, '.goal-row[data-selected="true"]'), 1, "one selected slot")
    eq(
        attr(page, '.goal-row[data-selected="true"]', "data-lane"),
        "friend5",
        "selected slot is Friend5",
    )
    eq(attr(page, ".goal-editor", "data-lane"), "friend5", "editor belongs to Friend5")
    eq(
        page.locator("#goal-friend5").input_value(),
        "get him to the lake Saturday",
        "editor preloads the existing goal",
    )
    eq(count(page, "#goal-list .advice-chip"), 1, "existing advice chip renders")

    geo = editor_geometry(page)
    check(geo is not None, "editor geometry unavailable")
    eq(geo["start"], "1", "editor grid-column-start")
    eq(geo["end"], "-1", "editor grid-column-end")
    check(
        geo["editor"]["width"] >= geo["grid"]["width"] * 0.98,
        "editor is not full width of the goal grid",
        f"editor.width={geo['editor']['width']:.1f} grid.width={geo['grid']['width']:.1f}",
    )
    check(
        geo["lastRowBottom"] is not None
        and geo["editor"]["y"] >= geo["lastRowBottom"] - 1,
        "editor should sit below every goal slot",
        f"editor.y={geo['editor']['y']:.1f} lastRowBottom={geo['lastRowBottom']:.1f}",
    )
    check(
        geo["editor"]["x"] >= geo["grid"]["x"] - 1
        and geo["editor"]["x"] + geo["editor"]["width"] <= geo["grid"]["x"] + geo["grid"]["width"] + 1,
        "editor escapes the goal grid horizontally",
    )

    page.locator("#goal-list [data-close-editor]").click()
    wait_hidden(page, "#goal-list .goal-editor")
    eq(count(page, ".goal-editor"), 0, "close removes the editor")
    eq(count(page, '.goal-row[data-selected="true"]'), 0, "no slot stays selected")
    eq(count(page, ".goal-row"), 6, "six slots after close")

    open_goal_editor(page, "friend5")
    page.locator('.goal-row[data-lane="friend2"] .goal-line').click()
    page.wait_for_function(
        """() => {
             const el = document.querySelector('#goal-list .goal-editor');
             return el && el.dataset.lane === 'friend2';
           }"""
    )
    eq(count(page, ".goal-editor"), 1, "still one editor after moving")
    eq(count(page, ".goal-row"), 6, "six slots after moving the editor")
    eq(count(page, '.goal-row[data-selected="true"]'), 1, "one selected slot after moving")
    eq(
        attr(page, '.goal-row[data-selected="true"]', "data-lane"),
        "friend2",
        "selection follows the editor",
    )
    eq(
        page.locator("#goal-friend2").input_value(),
        "finish the lab writeup together",
        "moved editor preloads friend2's goal",
    )
    geo = editor_geometry(page)
    check(
        geo["editor"]["width"] >= geo["grid"]["width"] * 0.98,
        "moved editor is not full width",
    )


@ui_test("Escape closes the goal editor immediately and keeps focus on the slot")
def test_goal_editor_escape(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, ".goal-row", 6)
    open_goal_editor(page, "friend5")
    page.wait_for_function(
        "() => document.activeElement && document.activeElement.id === 'goal-friend5'"
    )

    page.keyboard.press("Escape")
    eq(count(page, ".goal-editor"), 0, "Escape removes the editor immediately")
    page.wait_for_function(
        """() => {
             const el = document.activeElement;
             return el && el.matches('.goal-row[data-lane="friend5"] .goal-line');
           }"""
    )
    eq(
        attr(page, '.goal-row[data-lane="friend5"] .goal-line', "aria-expanded"),
        "false",
        "slot is collapsed after Escape",
    )

    page.wait_for_timeout(5500)
    eq(count(page, ".goal-editor"), 0, "editor stays closed after a poll")
    page.wait_for_function(
        """() => {
             const el = document.activeElement;
             return el && el.matches('.goal-row[data-lane="friend5"] .goal-line');
           }""",
        timeout=2000,
    )


# ---------------------------------------------------------------------------
# 3. views round trip
# ---------------------------------------------------------------------------


@ui_test("Inbox, Lanes, Voices round trip keeps the inbox filter and lane strip")
def test_views_round_trip(d: Dashboard):
    page = d.page
    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)

    page.locator('#viewbar [data-view="lanes"]').click()
    d.wait_view("lanes")
    eq(page.locator(".lanes").is_hidden(), True, "lane strip hidden in Lanes")
    eq(page.locator("#settings-lane").input_value(), "friend5", "lane picker starts on Friend5")
    eq(text(page, "#profile-name"), "Friend5", "lane profile starts on Friend5")
    eq(qv(d, "view"), "lanes", "lanes view in URL")
    eq(qv(d, "lane"), "friend5", "lanes picker lane in URL")

    page.select_option("#settings-lane", "friend2")
    wait_text(page, "#profile-name", "friend2")
    eq(qv(d, "view"), "lanes", "view stays Lanes after picker change")
    eq(qv(d, "lane"), "friend2", "picker change updates the URL")

    page.locator('#viewbar [data-view="board"]').click()
    d.wait_view("board")
    wait_count(page, "#thread-list .thread", 1)
    eq(page.locator(".lanes").is_visible(), True, "lane strip returns on Inbox")
    eq(
        attr(page, '.lane[data-lane="friend5"]', "aria-pressed"),
        "true",
        "inbox keeps the Friend5 filter after the Lanes round trip",
    )
    eq(qv(d, "lane"), "friend5", "inbox filter survives the round trip")
    eq(qv(d, "view"), None, "view query cleared on Inbox")

    page.locator('#viewbar [data-view="personas"]').click()
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    wait_url(d, "view=personas")
    eq(page.locator(".lanes").is_hidden(), True, "lane strip hidden in Voices")
    eq(qv(d, "persona"), "ahsan", "Voices link carries the selected voice")

    page.locator('#viewbar [data-view="board"]').click()
    d.wait_view("board")
    wait_count(page, "#thread-list .thread", 1)
    eq(page.locator(".lanes").is_visible(), True, "lane strip returns after Voices")
    eq(
        attr(page, '.lane[data-lane="friend5"]', "aria-pressed"),
        "true",
        "inbox filter still Friend5 after Voices",
    )

    page.locator('.lane[data-lane=""]').click()
    wait_count(page, "#thread-list .thread", 7)
    eq(qv(d, "lane"), None, "All lanes works after the round trip")


@ui_test("add-a-lane and clone-a-voice open then cancel without a request")
def test_add_and_clone_cancel(d: Dashboard):
    page = d.page
    d.goto("/?view=lanes&lane=friend5")
    d.wait_view("lanes")

    page.locator("#onboard-toggle").click()
    wait_selector(page, "#onboard-form")
    check(
        page.evaluate("document.querySelector('#onboard-form').contains(document.activeElement)"),
        "add-a-lane form should take focus",
    )
    page.locator("#onboard-cancel").click()
    wait_hidden(page, "#onboard-form")
    eq(page.locator("#onboard-toggle").is_visible(), True, "Add a lane button returns")

    page.locator('#viewbar [data-view="personas"]').click()
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)

    page.locator("#persona-new").click()
    wait_selector(page, "#clone-form")
    check(
        page.locator("#clone-source option").count() >= 4,
        "clone form should be populated with sources and threads",
    )
    page.locator("#clone-cancel").click()
    wait_hidden(page, "#clone-form")
    eq(page.locator("#persona-new").is_visible(), True, "Clone a voice button returns")


@ui_test("editing a persona field survives an external active-voice change")
def test_persona_form_edit_survives_reload(d: Dashboard):
    page = d.page
    d.goto("/?view=personas&persona=friend5")
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    wait_text(page, "#persona-name", "Friend5")

    card = page.locator('#persona-form textarea[name="card"]')
    card.fill("my unsaved card edit")
    check(
        page.evaluate(
            "() => document.activeElement && document.activeElement.name === 'card'"
        ),
        "persona card field should own focus while editing",
    )

    for item in d.fixture["personas"]:
        item["active"] = item["key"] == "kaida"
    d.fixture["status"]["persona"] = {"key": "kaida", "name": "Kaida", "kind": "friend"}

    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_text(page, "#voice-name", "Kaida")
    eq(text(page, "#persona-name"), "Friend5", "selected persona stays Friend5")
    eq(card.input_value(), "my unsaved card edit", "unsaved persona edit survives the reload")
    check(
        page.evaluate(
            "() => document.activeElement && document.activeElement.name === 'card'"
        ),
        "persona card field keeps focus after the external voice change",
    )
    eq(qv(d, "persona"), "friend5", "persona URL is unchanged by the active-voice change")


# ---------------------------------------------------------------------------
# 4. thread view
# ---------------------------------------------------------------------------


@ui_test("thread opens from a filtered inbox, scrolls internally, and returns to the filter")
def test_thread_view(d: Dashboard):
    page = d.page
    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    page.locator("#thread-list .thread").click()
    d.wait_thread("t-friend5")

    eq(qv(d, "thread"), "t-friend5", "thread in URL")
    eq(page.locator("#conversation").is_visible(), True, "conversation visible")
    eq(page.locator("#board").is_hidden(), True, "board hidden behind thread")
    eq(page.locator("#viewbar").is_hidden(), True, "view tabs hidden behind thread")
    eq(page.locator(".lanes").is_hidden(), True, "lane strip hidden behind thread")
    contains(page.evaluate("document.body.className"), "thread-open", "body thread-open state")
    eq(text(page, "#conv-title"), "Friend5", "conversation title")

    goal = "#conv-goal"
    eq(page.locator(goal).is_visible(), True, "goal line visible for an existing goal")
    contains(text(page, goal), "🎭 manipulate mode: get him to the lake Saturday", "goal text")
    contains(text(page, goal), "step 2/3", "goal step context")
    contains(text(page, goal), "edit", "goal line offers edit")

    scroll = page.evaluate(
        """() => {
             const body = document.querySelector('#conv-body');
             return {scrollHeight: body.scrollHeight, clientHeight: body.clientHeight, top: body.scrollTop};
           }"""
    )
    check(
        scroll["scrollHeight"] > scroll["clientHeight"] + 100,
        "conversation pane should be scrollable",
        f"scrollHeight={scroll['scrollHeight']} clientHeight={scroll['clientHeight']}",
    )
    page.evaluate("document.querySelector('#conv-body').scrollTop = 400")
    check(
        page.evaluate("document.querySelector('#conv-body').scrollTop") > 0,
        "conversation pane did not scroll",
    )
    eq(page.evaluate("window.scrollY"), 0, "page itself starts at the top")

    page.locator("#conv-back").click()
    d.wait_view("board")
    wait_count(page, "#thread-list .thread", 1)
    eq(page.locator(".lanes").is_visible(), True, "lane strip returns after back")
    eq(
        attr(page, '.lane[data-lane="friend5"]', "aria-pressed"),
        "true",
        "back restores the Friend5 filter",
    )
    eq(qv(d, "lane"), "friend5", "back restores the lane URL")
    eq(qv(d, "thread"), None, "back clears the thread URL")
    eq(count(page, ".goal-editor"), 0, "back must not open a goal editor")

    d.goto("/?thread=t-egg")
    d.wait_thread("t-egg")
    eq(page.locator("#conv-goal").is_visible(), True, "set-a-goal line visible when current with no goal")
    eq(text(page, "#conv-goal"), "start manipulate mode 🎭", "manipulate mode label")

    d.goto("/?thread=t-kaida")
    d.wait_thread("t-kaida")
    eq(page.locator("#conv-goal").is_hidden(), True, "no goal line on a paused thread")


@ui_test("thread view fills the viewport with no page-level scroll")
def test_thread_page_pixel_scroll(d: Dashboard):
    page = d.page
    d.goto("/?thread=t-friend5")
    d.wait_thread("t-friend5")

    metrics = overflow_metrics(page)
    eq(
        metrics["scrollHeight"],
        metrics["innerHeight"],
        "document height should equal the viewport in thread view",
    )
    page.evaluate("window.scrollTo(0, 400)")
    eq(page.evaluate("window.scrollY"), 0, "the page must not scroll under the thread")


@ui_test("message log lane labels stay inline metadata")
def test_message_log_row_shape(d: Dashboard):
    page = d.page
    d.goto("/")
    page.locator("#decisions summary").click()
    wait_selector(page, "#feed .entry")
    shape = page.evaluate(
        """() => {
             const entry = document.querySelector('#feed .entry');
             const label = entry.querySelector('.entry-meta .entry-thread');
             const meta = entry.querySelector('.entry-meta');
             if (!label) return null;
             const style = getComputedStyle(label);
             return {
               display: style.display,
               labelWidth: label.getBoundingClientRect().width,
               entryWidth: entry.getBoundingClientRect().width,
               metaHeight: meta.getBoundingClientRect().height,
               text: label.textContent.trim(),
             };
           }"""
    )
    check(shape is not None, "message log row has no .entry-thread label")
    eq(shape["text"], "Friend5", "message log lane label text")
    check(
        shape["metaHeight"] <= 24,
        "message log meta row is taller than one line of text",
        f"entry-meta height={shape['metaHeight']:.1f}px (one 11.5px line should be under 24px)",
    )
    check(
        shape["display"] != "grid",
        "message log lane label is styled as a full thread row",
        f"display={shape['display']!r} width={shape['labelWidth']:.1f}px "
        f"of {shape['entryWidth']:.1f}px",
    )
    check(
        shape["labelWidth"] < shape["entryWidth"] * 0.5,
        "message log lane label stretches across the row",
        f"label={shape['labelWidth']:.1f}px entry={shape['entryWidth']:.1f}px",
    )


@ui_test("message log focus returns to the same entry after back")
def test_message_log_focus_return(d: Dashboard):
    page = d.page
    d.goto("/")
    page.locator("#decisions summary").click()
    wait_selector(page, "#feed .entry")

    entry = page.locator("#feed .entry").first
    thread_id = entry.get_attribute("data-thread")
    stamp = entry.get_attribute("data-ts")
    check(thread_id and stamp, "first log entry needs data-thread and data-ts")
    entry.focus()
    eq(
        page.evaluate("document.activeElement && document.activeElement.classList.contains('entry')"),
        True,
        "log entry owns focus before Enter",
    )

    page.keyboard.press("Enter")
    d.wait_thread(thread_id)
    eq(qv(d, "thread"), thread_id, "Enter opens the entry thread")
    eq(qv(d, "at"), stamp, "Enter carries the entry timestamp")

    page.locator("#conv-back").click()
    d.wait_view("board")
    page.wait_for_function(
        """([threadId, stamp]) => {
             const el = document.activeElement;
             return el && el.classList.contains('entry')
               && el.dataset.thread === threadId
               && el.dataset.ts === stamp;
           }""",
        arg=[thread_id, stamp],
    )
    eq(
        page.evaluate("document.querySelector('#decisions').open"),
        True,
        "message log stays open after back",
    )
    eq(
        page.evaluate("document.activeElement.dataset.thread"),
        thread_id,
        "same thread entry has focus",
    )
    eq(
        page.evaluate("document.activeElement.dataset.ts"),
        stamp,
        "same timestamp entry has focus",
    )


@ui_test("failed thread load shows a visible toast and a working retry")
def test_thread_load_error_retry(d: Dashboard):
    d.overrides["/api/thread/t-friend5"] = (500, {"error": "thread fixture failed"})
    d.allow_http.add(500)
    d.allow_console.append(re.compile(r"thread fixture failed|Failed to load resource"))

    page = d.page
    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    page.locator("#thread-list .thread").click()
    wait_selector(page, "#conv-retry")
    wait_selector(page, "#error")

    eq(page.locator("#board").is_hidden(), True, "board hidden behind the failed thread")
    eq(page.locator("#conversation").is_visible(), True, "conversation stays visible")
    contains(text(page, "#error"), "thread fixture failed", "error toast text")
    eq(text(page, "#conv-meta"), "could not load", "conversation meta on failure")
    contains(text(page, "#conv-body .empty"), "thread fixture failed", "conversation error text")
    eq(page.locator("#conv-retry").is_visible(), True, "retry button visible")

    toast = box(page, "#error")
    bar = box(page, ".statusbar")
    check(
        toast["y"] >= bar["y"] + bar["height"] - 1,
        "error toast is behind the status bar",
        f"toast.y={toast['y']:.1f} bar.bottom={bar['y'] + bar['height']:.1f}",
    )

    d.overrides.pop("/api/thread/t-friend5")
    page.locator("#conv-retry").click()
    d.wait_thread("t-friend5")
    wait_count(page, "#conv-body .msg", 41)
    eq(page.locator("#conv-retry").count(), 0, "retry button gone after a successful load")
    eq(page.locator("#conv-title").is_visible(), True, "thread title after retry")


@ui_test("a successful retry clears the previous error toast")
def test_retry_clears_error(d: Dashboard):
    d.overrides["/api/thread/t-friend5"] = (500, {"error": "thread fixture failed"})
    d.allow_http.add(500)
    d.allow_console.append(re.compile(r"thread fixture failed|Failed to load resource"))

    page = d.page
    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    page.locator("#thread-list .thread").click()
    wait_selector(page, "#conv-retry")
    wait_selector(page, "#error")

    d.overrides.pop("/api/thread/t-friend5")
    page.locator("#conv-retry").click()
    d.wait_thread("t-friend5")
    wait_count(page, "#conv-body .msg", 41)
    page.wait_for_timeout(300)
    eq(page.locator("#error").is_hidden(), True, "error toast after a successful retry")


@ui_test("404 thread shows the not-found state and retry")
def test_thread_404_state(d: Dashboard):
    d.allow_http.add(404)
    d.allow_console.append(re.compile(r"no fixture thread|Failed to load resource"))

    page = d.page
    d.goto("/?thread=t-missing")
    wait_selector(page, "#conv-retry")
    wait_selector(page, "#error")

    eq(page.locator("#board").is_hidden(), True, "board hidden behind the 404 thread")
    eq(page.locator("#conversation").is_visible(), True, "conversation visible for the 404 state")
    eq(text(page, "#conv-title"), "Thread", "unknown thread keeps the generic title")
    eq(text(page, "#conv-meta"), "could not load", "404 conversation meta")
    contains(text(page, "#error"), "no fixture thread t-missing", "404 toast text")
    contains(text(page, "#conv-body .empty"), "no fixture thread t-missing", "404 body text")
    eq(page.locator("#conv-retry").is_visible(), True, "404 retry button visible")
    eq(qv(d, "thread"), "t-missing", "404 URL keeps the requested thread")


@ui_test("error toast does not block lane chip navigation")
def test_error_toast_does_not_block_lanes(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)

    d.overrides["/api/activity"] = (500, {"error": "activity poll failed"})
    d.allow_http.add(500)
    d.allow_console.append(re.compile(r"activity poll failed|Failed to load resource"))
    page.wait_for_selector("#error", state="visible", timeout=9000)

    pointer_events = page.evaluate(
        """() => ({
             error: getComputedStyle(document.querySelector('#error')).pointerEvents,
             flash: getComputedStyle(document.querySelector('#flash')).pointerEvents,
           })"""
    )
    eq(pointer_events["error"], "none", "error toast pointer-events")
    eq(pointer_events["flash"], "none", "flash container pointer-events")

    keys = page.evaluate(
        "() => [...document.querySelectorAll('#lane-list .lane')].map((n) => n.dataset.lane)"
    )
    eq(len(keys), 8, "lane chip count at 1280")
    for key in keys:
        page.locator(f'.lane[data-lane="{key}"]').click()
        eq(
            attr(page, f'.lane[data-lane="{key}"]', "aria-pressed"),
            "true",
            f"lane {key!r} receives the click through the toast",
        )
        eq(page.locator("#error").is_visible(), True, "toast stays visible while activity fails")

    page.set_viewport_size({"width": 390, "height": 844})
    page.locator('.lane[data-lane="friend2"]').click()
    eq(
        attr(page, '.lane[data-lane="friend2"]', "aria-pressed"),
        "true",
        "friend2 receives the click at 390px",
    )
    wait_count(page, "#thread-list .thread", 2)
    eq(page.locator("#error").is_visible(), True, "toast visible at 390px")
    eq(
        page.evaluate("getComputedStyle(document.querySelector('#error')).pointerEvents"),
        "none",
        "toast pointer-events at 390px",
    )


@ui_test("transcript is tabbable and PageDown scrolls it")
def test_transcript_keyboard(d: Dashboard):
    page = d.page
    d.goto("/?thread=t-friend5")
    d.wait_thread("t-friend5")

    eq(attr(page, "#conv-body", "tabindex"), "0", "transcript tabindex")
    eq(attr(page, "#conv-body", "aria-label"), "Messages", "transcript aria-label")

    page.locator("#conv-back").focus()
    reached = False
    for _ in range(8):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement && document.activeElement.id === 'conv-body'"):
            reached = True
            break
    check(reached, "Tab never reached the transcript")

    page.evaluate("document.querySelector('#conv-body').scrollTop = 0")
    eq(page.evaluate("document.querySelector('#conv-body').scrollTop"), 0, "transcript at top")
    page.keyboard.press("PageDown")
    page.wait_for_timeout(120)
    after = page.evaluate("document.querySelector('#conv-body').scrollTop")
    check(after > 0, "PageDown did not scroll the focused transcript", f"scrollTop={after}")
    page.keyboard.press("PageUp")
    page.wait_for_timeout(120)
    back = page.evaluate("document.querySelector('#conv-body').scrollTop")
    check(back < after, "PageUp did not scroll the transcript back", f"scrollTop={back} after={after}")


# ---------------------------------------------------------------------------
# 5. deep links and history
# ---------------------------------------------------------------------------


@ui_test("deep links resolve to the matching visible state")
def test_deep_links(d: Dashboard):
    page = d.page

    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    eq(
        attr(page, '.lane[data-lane="friend5"]', "aria-pressed"),
        "true",
        "?lane=friend5 selects Friend5",
    )
    eq(count(page, ".goal-editor"), 0, "?lane=friend5 does not open a goal editor")

    d.goto("/?view=lanes&lane=friend2")
    d.wait_view("lanes")
    wait_text(page, "#profile-name", "friend2")
    eq(page.locator("#settings-lane").input_value(), "friend2", "?lane sets the Lanes picker")
    eq(page.locator(".lanes").is_hidden(), True, "Lanes deep link hides the strip")

    d.goto("/?view=personas&persona=friend5")
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    wait_text(page, "#persona-name", "Friend5")
    eq(
        attr(page, '.persona-row[data-persona="friend5"]', "aria-pressed"),
        "true",
        "?persona selects Friend5",
    )
    eq(page.locator(".lanes").is_hidden(), True, "Voices deep link hides the strip")

    d.goto("/?thread=t-friend2")
    d.wait_thread("t-friend2")
    eq(text(page, "#conv-title"), "friend2", "?thread opens the conversation")
    eq(qv(d, "thread"), "t-friend2", "thread deep link keeps the URL")

    d.reload()
    d.wait_thread("t-friend2")
    eq(text(page, "#conv-title"), "friend2", "reload keeps the open conversation")

    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    d.reload()
    wait_count(page, "#thread-list .thread", 1)
    eq(
        attr(page, '.lane[data-lane="friend5"]', "aria-pressed"),
        "true",
        "reload keeps the lane filter",
    )
    eq(count(page, ".goal-editor"), 0, "reload of ?lane=friend5 has no goal editor")


@ui_test("kind and search filters round-trip through the URL")
def test_filter_url_round_trip(d: Dashboard):
    page = d.page
    d.goto("/?kind=replied&q=lol")
    wait_count(page, "#feed .entry", 1)
    page.wait_for_selector('.filter[data-kind=""]', state="visible")
    eq(
        page.evaluate("document.querySelector('#decisions').open"),
        True,
        "kind/q deep link opens the message log",
    )
    eq(
        attr(page, '.filter[data-kind="replied"]', "aria-pressed"),
        "true",
        "replied filter pressed from the URL",
    )
    eq(page.locator("#search").input_value(), "lol", "search value from the URL")
    eq(attr(page, ".entry", "data-kind"), "replied", "URL filter selects the replied row")
    eq(qv(d, "kind"), "replied", "kind in URL")
    eq(qv(d, "q"), "lol", "q in URL")

    d.reload()
    wait_count(page, "#feed .entry", 1)
    page.wait_for_selector('.filter[data-kind=""]', state="visible")
    eq(page.locator("#search").input_value(), "lol", "reload restores the search value")
    eq(
        attr(page, '.filter[data-kind="replied"]', "aria-pressed"),
        "true",
        "reload restores the filter",
    )

    page.locator('.filter[data-kind=""]').click()
    page.wait_for_function("() => !new URLSearchParams(location.search).get('kind')")
    eq(qv(d, "q"), "lol", "clearing the kind keeps the search")
    eq(
        attr(page, '.filter[data-kind=""]', "aria-pressed"),
        "true",
        "All filter pressed after clearing kind",
    )
    wait_count(page, "#feed .entry", 1)

    page.locator("#search").fill("")
    page.wait_for_function("() => location.search === ''")
    wait_count(page, "#feed .entry", 2)
    eq(page.locator("#search").input_value(), "", "search cleared")
    eq(qv(d, "q"), None, "clearing the search clears the URL")


@ui_test("?q opens the message log on the visible Nothing matches state")
def test_query_opens_log_empty_state(d: Dashboard):
    page = d.page
    d.goto("/?q=zzzz")
    wait_selector(page, "#empty")
    eq(
        page.evaluate("document.querySelector('#decisions').open"),
        True,
        "message log opens from ?q",
    )
    eq(page.locator("#empty").is_visible(), True, "empty state is visible")
    eq(
        text(page, "#empty"),
        "Nothing matches. Clear the search or pick another lane.",
        "search empty message",
    )
    eq(count(page, "#feed .entry"), 0, "no entries for the search")
    eq(page.locator("#search").input_value(), "zzzz", "search field carries the query")
    eq(qv(d, "q"), "zzzz", "query stays in the URL")


@ui_test("at deep link centers the target message inside the transcript")
def test_target_message_centered(d: Dashboard):
    page = d.page
    url = f"/?thread={quote(TARGET_THREAD_ID, safe='')}&at={quote(TARGET_AT, safe='')}"
    d.goto(url)
    wait_selector(page, "#conv-body .msg.is-target")
    wait_text(page, "#conv-title", "Target Thread")
    eq(qv(d, "thread"), TARGET_THREAD_ID, "thread id survives URL decoding")
    eq(qv(d, "at"), TARGET_AT, "at timestamp survives URL decoding")
    eq(count(page, "#conv-body .msg.is-target"), 1, "one centered target message")
    eq(
        text(page, "#conv-body .msg.is-target .msg-text"),
        "this is the linked message",
        "target message text",
    )

    page.wait_for_function(
        """() => {
             const images = [...document.querySelectorAll('#conv-body img')];
             return images.length >= 2
               && images.every((img) => img.complete && img.naturalWidth > 0);
           }""",
        timeout=7000,
    )
    page.wait_for_timeout(500)

    center = page.evaluate(
        """() => {
             const body = document.querySelector('#conv-body');
             const target = document.querySelector('.msg.is-target');
             const bodyRect = body.getBoundingClientRect();
             const targetRect = target.getBoundingClientRect();
             return {
               delta: (targetRect.top + targetRect.height / 2)
                 - (bodyRect.top + bodyRect.height / 2),
               bodyTop: bodyRect.top,
               bodyHeight: bodyRect.height,
               targetTop: targetRect.top,
               targetHeight: targetRect.height,
             };
           }"""
    )
    check(
        abs(center["delta"]) <= 8,
        "target message is not centered within 8px",
        f"center delta={center['delta']:.2f}px body={center['bodyTop']:.1f}+{center['bodyHeight']:.1f} "
        f"target={center['targetTop']:.1f}+{center['targetHeight']:.1f}",
    )


@ui_test("browser back from a thread restores the filtered inbox")
def test_history_back_from_thread(d: Dashboard):
    page = d.page
    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    page.locator("#thread-list .thread").click()
    d.wait_thread("t-friend5")

    page.go_back()
    d.wait_view("board")
    wait_count(page, "#thread-list .thread", 1)
    wait_url(d, "lane=friend5")
    eq(page.locator(".lanes").is_visible(), True, "lane strip restored")
    eq(
        attr(page, '.lane[data-lane="friend5"]', "aria-pressed"),
        "true",
        "back restores Friend5",
    )
    eq(count(page, ".goal-editor"), 0, "back to a lane URL must not open a goal editor")


@ui_test("browser back across views restores the view named in the URL")
def test_history_back_across_views(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    page.locator('#viewbar [data-view="lanes"]').click()
    d.wait_view("lanes")
    wait_url(d, "view=lanes")
    page.select_option("#settings-lane", "friend2")
    wait_text(page, "#profile-name", "friend2")
    page.locator('#viewbar [data-view="board"]').click()
    d.wait_view("board")

    page.go_back()
    page.wait_for_function("() => location.search.includes('view=lanes')")
    eq(qv(d, "view"), "lanes", "back URL names the Lanes view")
    eq(qv(d, "lane"), "friend2", "back URL keeps the picked lane")
    d.wait_view("lanes")
    eq(page.locator("#settings-lane").input_value(), "friend2", "back restores the picker")


@ui_test("browser forward returns to the conversation")
def test_history_forward_to_thread(d: Dashboard):
    page = d.page
    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    page.locator("#thread-list .thread").click()
    d.wait_thread("t-friend5")
    page.go_back()
    d.wait_view("board")
    wait_count(page, "#thread-list .thread", 1)

    page.go_forward()
    d.wait_thread("t-friend5")
    eq(page.locator("#conversation").is_visible(), True, "forward reopens the conversation")
    eq(qv(d, "thread"), "t-friend5", "forward restores the thread URL")


@ui_test("back returns keyboard focus to the thread row")
def test_back_focus_returns_to_thread_row(d: Dashboard):
    page = d.page
    d.goto("/?lane=friend5")
    wait_count(page, "#thread-list .thread", 1)
    row = page.locator('#thread-list .thread[data-thread="t-friend5"]')
    row.focus()
    page.keyboard.press("Enter")
    d.wait_thread("t-friend5")

    page.locator("#conv-back").click()
    d.wait_view("board")
    page.wait_for_function(
        """() => {
             const el = document.activeElement;
             return el && el.matches('#thread-list .thread[data-thread="t-friend5"]');
           }"""
    )
    check(
        page.evaluate("document.activeElement.classList.contains('thread')"),
        "focus did not land on the thread row after UI back",
    )

    page.keyboard.press("Enter")
    d.wait_thread("t-friend5")
    page.go_back()
    d.wait_view("board")
    page.wait_for_function(
        """() => {
             const el = document.activeElement;
             return el && el.matches('#thread-list .thread[data-thread="t-friend5"]');
           }"""
    )
    check(
        page.evaluate("document.activeElement.classList.contains('thread')"),
        "focus did not land on the thread row after browser back",
    )


# ---------------------------------------------------------------------------
# 6. mobile
# ---------------------------------------------------------------------------


@ui_test("mobile inbox, goal editor, Lanes, and Voices fit 390px")
def test_mobile_inbox_views(browser):
    d = Dashboard(browser, viewport={"width": 390, "height": 844})
    try:
        page = d.page
        d.goto("/")
        wait_count(page, "#thread-list .thread", 7)
        check_no_horizontal_overflow(page, "mobile inbox")

        strip = page.evaluate(
            """() => {
                 const el = document.querySelector('#lane-list');
                 return {scrollWidth: el.scrollWidth, clientWidth: el.clientWidth,
                         overflowX: getComputedStyle(el).overflowX};
               }"""
        )
        check(
            strip["scrollWidth"] > strip["clientWidth"] + 4,
            "lane strip should scroll horizontally at 390px",
            f"scrollWidth={strip['scrollWidth']} clientWidth={strip['clientWidth']}",
        )
        eq(strip["overflowX"], "auto", "lane strip overflow-x")

        eq(count(page, ".goal-row"), 6, "mobile goal slots")
        open_goal_editor(page, "friend5")
        check_no_horizontal_overflow(page, "mobile goal editor")
        geo = editor_geometry(page)
        check(
            geo["editor"]["x"] >= 0
            and geo["editor"]["x"] + geo["editor"]["width"] <= 390 + 1,
            "mobile goal editor overflows the viewport",
            f"x={geo['editor']['x']:.1f} width={geo['editor']['width']:.1f}",
        )
        check(
            len(geo["columns"].split()) == 1,
            "mobile goal editor should be one column",
            f"grid-template-columns={geo['columns']!r}",
        )
        eq(count(page, ".goal-row"), 6, "mobile editor keeps six slots")
        page.locator("#goal-list [data-close-editor]").click()
        wait_hidden(page, "#goal-list .goal-editor")

        page.locator('#viewbar [data-view="lanes"]').click()
        d.wait_view("lanes")
        check_no_horizontal_overflow(page, "mobile Lanes")
        eq(page.locator("#settings-lane").is_visible(), True, "mobile lane picker visible")

        page.locator('#viewbar [data-view="personas"]').click()
        d.wait_view("personas")
        wait_count(page, "#persona-list .persona-row", 3)
        check_no_horizontal_overflow(page, "mobile Voices")
    finally:
        d.finish()
        d.close()


@ui_test("mobile thread keeps the page fixed and the header off the messages")
def test_mobile_thread(browser):
    d = Dashboard(browser, viewport={"width": 390, "height": 844})
    try:
        page = d.page
        d.goto("/?thread=t-friend5")
        d.wait_thread("t-friend5")
        check_no_horizontal_overflow(page, "mobile thread")
        edges = page.evaluate(
            """() => {
                 const nodes = [...document.querySelectorAll('.conv-head, .conv-actions, #conv-body, .msg')];
                 let minLeft = Infinity;
                 let maxRight = -Infinity;
                 for (const node of nodes) {
                   const rect = node.getBoundingClientRect();
                   if (rect.width <= 0 || rect.height <= 0) continue;
                   minLeft = Math.min(minLeft, rect.left);
                   maxRight = Math.max(maxRight, rect.right);
                 }
                 return {minLeft, maxRight, innerWidth: window.innerWidth};
               }"""
        )
        check(
            edges["minLeft"] >= -1 and edges["maxRight"] <= edges["innerWidth"] + 1,
            "mobile thread content escapes the viewport horizontally",
            f"left={edges['minLeft']:.1f} right={edges['maxRight']:.1f} "
            f"viewport={edges['innerWidth']}",
        )

        head = box(page, ".conv-head")
        actions = box(page, ".conv-actions")
        body = box(page, "#conv-body")
        last_message = box(page, "#conv-body .msg:last-child")
        check(
            head["y"] + head["height"] <= body["y"] + 1,
            "conversation header overlaps the message pane",
            f"head.bottom={head['y'] + head['height']:.1f} body.top={body['y']:.1f}",
        )
        check(
            actions["y"] + actions["height"] <= body["y"] + 1,
            "conversation header actions overlap the message pane",
            f"actions.bottom={actions['y'] + actions['height']:.1f} body.top={body['y']:.1f}",
        )
        check(
            last_message["y"] >= body["y"] - 1
            and last_message["y"] + last_message["height"] <= body["y"] + body["height"] + 2,
            "the latest message is not inside the visible stack above the page bottom",
            f"message=({last_message['y']:.1f}..{last_message['y'] + last_message['height']:.1f}) "
            f"body=({body['y']:.1f}..{body['y'] + body['height']:.1f})",
        )
        check(
            head["height"] <= 120,
            "mobile conversation header is taller than the design allows",
            f"height={head['height']:.1f}",
        )

        metrics = overflow_metrics(page)
        check(
            metrics["scrollY"] == 0,
            "mobile thread page should not scroll",
            f"scrollY={metrics['scrollY']}",
        )
        scroll = page.evaluate(
            """() => {
                 const el = document.querySelector('#conv-body');
                 return {scrollHeight: el.scrollHeight, clientHeight: el.clientHeight};
               }"""
        )
        check(
            scroll["scrollHeight"] > scroll["clientHeight"] + 50,
            "mobile conversation pane should scroll internally",
        )
    finally:
        d.finish()
        d.close()


# ---------------------------------------------------------------------------
# 7. themes
# ---------------------------------------------------------------------------


@ui_test("theme toggle updates theme-color, persists, and survives reload")
def test_theme_toggle_persists(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)

    eq(page.evaluate("document.documentElement.dataset.theme"), "dark", "default theme")
    eq(attr(page, 'meta[name="theme-color"]', "content"), "#0f1013", "dark theme-color")
    eq(text(page, "#theme"), "light", "dark theme button offers light")

    page.locator("#theme").click()
    page.wait_for_function(
        "() => document.documentElement.dataset.theme === 'light'"
    )
    eq(attr(page, 'meta[name="theme-color"]', "content"), "#f3f3ef", "light theme-color")
    eq(
        page.evaluate("localStorage.getItem('dispatch-theme')"),
        "light",
        "light theme persisted",
    )
    eq(text(page, "#theme"), "dark", "light theme button offers dark")

    d.reload()
    eq(page.evaluate("document.documentElement.dataset.theme"), "light", "reload keeps light")
    eq(attr(page, 'meta[name="theme-color"]', "content"), "#f3f3ef", "reload keeps theme-color")
    eq(
        page.evaluate("localStorage.getItem('dispatch-theme')"),
        "light",
        "reload keeps localStorage",
    )

    page.locator("#theme").click()
    page.wait_for_function("() => document.documentElement.dataset.theme === 'dark'")
    eq(attr(page, 'meta[name="theme-color"]', "content"), "#0f1013", "back to dark theme-color")
    eq(
        page.evaluate("localStorage.getItem('dispatch-theme')"),
        "dark",
        "dark theme persisted",
    )


@ui_test("dark theme stays readable in the inbox and thread")
def test_dark_contrast(d: Dashboard):
    tune_contrast_fixture(d)
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    eq(page.evaluate("document.documentElement.dataset.theme"), "dark", "dark theme active")
    page.locator("#decisions > summary").click()
    wait_selector(page, "#feed .entry")
    check_contrast(page, INBOX_CONTRAST, 4.5, "dark inbox contrast")

    page.locator('#thread-list .thread[data-thread="t-friend5"]').click()
    d.wait_thread("t-friend5")
    check_contrast(page, CONV_CONTRAST, 4.5, "dark conversation contrast")
    page.locator("#conv-back").click()
    d.wait_view("board")

    page.locator('#viewbar [data-view="lanes"]').click()
    d.wait_view("lanes")
    check_contrast(page, LANES_CONTRAST, 4.5, "dark lane switch contrast")
    page.locator('#viewbar [data-view="personas"]').click()
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    check_contrast(page, VOICES_CONTRAST, 4.5, "dark persona badge contrast")


@ui_test("light theme stays readable in the inbox and thread")
def test_light_contrast(d: Dashboard):
    tune_contrast_fixture(d)
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    page.locator("#theme").click()
    page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
    page.wait_for_timeout(80)
    page.locator("#decisions > summary").click()
    wait_selector(page, "#feed .entry")
    check_contrast(page, INBOX_CONTRAST, 4.5, "light inbox contrast")

    page.locator('#thread-list .thread[data-thread="t-friend5"]').click()
    d.wait_thread("t-friend5")
    check_contrast(page, CONV_CONTRAST, 4.5, "light conversation contrast")
    page.locator("#conv-back").click()
    d.wait_view("board")

    page.locator('#viewbar [data-view="lanes"]').click()
    d.wait_view("lanes")
    check_contrast(page, LANES_CONTRAST, 4.5, "light lane switch contrast")
    page.locator('#viewbar [data-view="personas"]').click()
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    check_contrast(page, VOICES_CONTRAST, 4.5, "light persona badge contrast")


# ---------------------------------------------------------------------------
# 8. runtime cleanliness
# ---------------------------------------------------------------------------


@ui_test("zero page errors, console errors, or failed requests across the main routes")
def test_runtime_clean(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)

    page.locator('#viewbar [data-view="lanes"]').click()
    d.wait_view("lanes")
    page.locator('#viewbar [data-view="personas"]').click()
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    page.locator('#viewbar [data-view="board"]').click()
    d.wait_view("board")

    page.locator("#theme").click()
    page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
    page.locator("#theme").click()
    page.wait_for_function("() => document.documentElement.dataset.theme === 'dark'")

    page.locator('.lane[data-lane="friend5"]').click()
    wait_count(page, "#thread-list .thread", 1)
    page.locator("#thread-list .thread").click()
    d.wait_thread("t-friend5")
    page.locator("#conv-back").click()
    d.wait_view("board")
    wait_count(page, "#thread-list .thread", 1)
    page.locator('.lane[data-lane=""]').click()
    wait_count(page, "#thread-list .thread", 7)

    eq(d.page_errors, [], "page errors")
    eq(d.console_errors, [], "console errors")
    eq(d.failed_requests, [], "failed requests")
    eq(d.bad_responses, [], "HTTP error responses")
    eq(d.posts, [], "mutation requests")


# ---------------------------------------------------------------------------
# 9. keyboard
# ---------------------------------------------------------------------------


@ui_test("keyboard tab reaches tabs, chips, rows, buttons, shows a ring, and is not trapped")
def test_keyboard(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)

    seen = {"lane": None, "viewtab": None, "thread": None, "header_button": None}
    keys = []
    saw_body = False
    saw_footer = False
    consecutive = 0
    previous = None

    for _ in range(110):
        page.keyboard.press("Tab")
        info = focus_info(page)
        key = focus_key(info)
        keys.append(key)
        if info.get("tag") == "BODY":
            saw_body = True
            break
        classes = set((info.get("cls") or "").split())
        if "lane" in classes and seen["lane"] is None:
            seen["lane"] = info
        if "viewtab" in classes and seen["viewtab"] is None:
            seen["viewtab"] = info
        if "thread" in classes and seen["thread"] is None:
            seen["thread"] = info
        if info.get("id") in ("theme", "pause") and seen["header_button"] is None:
            seen["header_button"] = info
        if info.get("inFooter"):
            saw_footer = True
        if key == previous:
            consecutive += 1
        else:
            consecutive = 0
        previous = key
        check(
            consecutive < 3,
            "keyboard focus appears trapped on one element",
            f"element={key!r} repeated {consecutive + 1} tabs",
        )

    for label, info in seen.items():
        check(info is not None, f"Tab never reached a {label}")
        check_focus_ring(info, label)

    check(len(set(keys)) >= 25, "keyboard reached too few focusable elements", f"count={len(set(keys))}")
    check(saw_footer, "keyboard focus never reached the footer")
    check(saw_body, "keyboard focus never left the page controls (possible focus trap)")


# ---------------------------------------------------------------------------
# 10. empty states and errors
# ---------------------------------------------------------------------------


@ui_test("empty state: no goals still shows six labelled slots")
def test_empty_no_goals(d: Dashboard):
    d.fixture["standing"] = []
    page = d.page
    d.goto("/")
    wait_count(page, ".goal-row", 6)
    eq(text(page, "#goals-count"), "", "goal count is blank")
    eq(count(page, '.goal-row[data-empty="true"]'), 6, "all slots are empty")
    eq(count(page, ".goal-editor"), 0, "no editor for empty goals")
    texts = page.evaluate(
        "() => [...document.querySelectorAll('.goal-text')].map((n) => n.textContent.trim())"
    )
    eq(texts, ["No manipulate mode"] * 6, "empty manipulate mode labels")


@ui_test("empty state: no threads shows the row empty message")
def test_empty_no_threads(d: Dashboard):
    d.fixture["threads"] = []
    page = d.page
    d.goto("/")
    wait_selector(page, "#thread-list .empty")
    eq(text(page, "#thread-list .empty"), "No thread for this lane.", "thread empty message")
    eq(text(page, "#threads-count"), "", "thread count is blank")
    eq(count(page, "#thread-list .thread"), 0, "no thread rows")
    eq(count(page, ".goal-row"), 6, "goal slots still render")


@ui_test("empty state: no needs hides the needs panel")
def test_empty_no_needs(d: Dashboard):
    d.fixture["activity"] = [item for item in d.fixture["activity"] if item["id"] != "m-need"]
    page = d.page
    d.goto("/")
    wait_count(page, ".entry", 1)
    eq(page.locator("#needs").is_hidden(), True, "needs panel hidden")
    eq(text(page, "#needs-count"), "", "needs count is blank")
    eq(text(page, "#log-count"), "1", "message log still shows the remaining row")


@ui_test("empty state: empty activity shows the feed empty message")
def test_empty_activity(d: Dashboard):
    d.fixture["activity"] = []
    page = d.page
    d.goto("/")
    page.locator("#decisions summary").click()
    wait_selector(page, "#empty")
    eq(text(page, "#empty"), "No entries yet.", "feed empty message")
    eq(count(page, ".entry"), 0, "no feed entries")
    eq(page.locator("#needs").is_hidden(), True, "needs hidden with no activity")


@ui_test("API error is surfaced in the visible error box")
def test_api_error(d: Dashboard):
    d.overrides["/api/status"] = (500, {"error": "status fixture failed"})
    d.allow_http.add(500)
    d.allow_console.append(re.compile(r"status fixture failed|Failed to load resource"))
    page = d.page
    d.goto("/", wait_ready=False)
    wait_selector(page, "#error")
    contains(text(page, "#error"), "status fixture failed", "visible error text")
    eq(attr(page, "#error", "role"), "alert", "error role")


# ---------------------------------------------------------------------------
# 11. audit regressions
# ---------------------------------------------------------------------------


@ui_test("needs panel ignores message log filters and search")
def test_needs_global_under_log_filters(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    eq(count(page, ".need-row"), 1, "initial needs row")
    page.locator("#decisions > summary").click()
    wait_selector(page, "#feed .entry")

    page.locator('.filter[data-kind="replied"]').click()
    wait_count(page, "#feed .entry", 1)
    eq(attr(page, '.filter[data-kind="replied"]', "aria-pressed"), "true", "replied filter pressed")
    eq(page.locator("#needs").is_visible(), True, "needs visible under replied filter")
    eq(count(page, ".need-row"), 1, "needs populated under replied filter")

    page.locator('.filter[data-kind="skipped"]').click()
    wait_selector(page, "#empty")
    eq(page.locator("#needs").is_visible(), True, "needs visible under skipped filter")
    eq(count(page, ".need-row"), 1, "needs populated under skipped filter")

    page.locator('.filter[data-kind=""]').click()
    wait_count(page, "#feed .entry", 2)
    page.fill("#search", "zzzz")
    page.wait_for_function("() => new URLSearchParams(location.search).get('q') === 'zzzz'")
    wait_selector(page, "#empty")
    eq(page.locator("#needs").is_visible(), True, "needs visible during search")
    eq(count(page, ".need-row"), 1, "needs populated during search")


@ui_test("failed filter reveals send failures and status error count")
def test_failed_filter_and_count(d: Dashboard):
    seed_error_activity(d)
    page = d.page
    d.goto("/?kind=error")
    wait_count(page, "#feed .entry", 1)
    wait_selector(page, "#log-failed")
    eq(attr(page, '.filter[data-kind="error"]', "aria-pressed"), "true", "failed filter pressed from URL")
    eq(qv(d, "kind"), "error", "kind=error stays in URL")
    eq(attr(page, ".entry", "data-kind"), "error", "error entry shown")
    eq(text(page, "#log-failed"), "2 failed", "status error count shown in log summary")
    eq(
        page.evaluate("document.querySelector('#decisions').open"),
        True,
        "?kind=error opens the message log",
    )

    page.locator('.filter[data-kind=""]').click()
    wait_count(page, "#feed .entry", 3)
    page.locator('.filter[data-kind="error"]').click()
    wait_count(page, "#feed .entry", 1)
    eq(attr(page, '.filter[data-kind="error"]', "aria-pressed"), "true", "failed filter pressable")
    eq(qv(d, "kind"), "error", "failed filter updates URL")


@ui_test("failed polls mark the status pill error and recover")
def test_status_error_and_recovery(d: Dashboard):
    d.overrides["/api/activity"] = (500, {"error": "activity poll failed"})
    d.allow_http.add(500)
    d.allow_console.append(re.compile(r"activity poll failed|Failed to load resource"))
    page = d.page
    d.goto("/", wait_ready=False)
    wait_selector(page, "#error")
    page.wait_for_function(
        "() => document.querySelector('#state').dataset.state === 'error' "
        "&& document.querySelector('#state-text').textContent === 'error'"
    )
    contains(text(page, "#error"), "activity poll failed", "error toast text")
    contains(attr(page, "#state", "title") or "", "activity poll failed", "status title carries load error")
    contains(attr(page, "#state", "aria-label") or "", "status error", "status aria carries error")

    d.overrides.pop("/api/activity")
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_function(
        "() => document.querySelector('#state').dataset.state === 'live' "
        "&& document.querySelector('#state-text').textContent === 'live'"
    )
    eq(page.locator("#error").is_hidden(), True, "error toast cleared after recovery")
    wait_count(page, "#thread-list .thread", 7)


@ui_test("last poll stays visible at 768 and status carries it at 390")
def test_status_responsive_poll(browser):
    for width in (768, 390):
        d = Dashboard(browser, viewport={"width": width, "height": 900})
        try:
            page = d.page
            d.goto("/")
            wait_count(page, "#thread-list .thread", 7)
            check_no_horizontal_overflow(page, f"{width}px inbox")
            contains(attr(page, "#state", "title") or "", "last poll", f"{width}px status title has last poll")
            contains(
                attr(page, "#state", "aria-label") or "",
                "last poll",
                f"{width}px status aria has last poll",
            )
            if width == 768:
                check(page.locator("#last-poll").is_visible(), "last poll should be visible at 768px")
            else:
                check(
                    page.locator("#last-poll").is_visible()
                    or "last poll" in (attr(page, "#state", "aria-label") or ""),
                    "last poll should be compact or in status aria at 390px",
                )
        finally:
            d.finish()
            d.close()


@ui_test("backend status heartbeat fields surface in the status tooltip")
def test_backend_status_fields(d: Dashboard):
    d.fixture["status"].update(
        {
            "last_error": "gateway timeout",
            "last_error_at": "2026-12-14T04:51:29Z",
            "error_streak": 3,
            "browser_restarts": 2,
            "source_state": "degraded",
            "heartbeat": {"last_seen": "2026-12-14T04:51:29Z"},
        }
    )
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    eq(attr(page, "#state", "data-state"), "live", "live state survives extra heartbeat fields")
    title = attr(page, "#state", "title") or ""
    for piece in (
        "last error: gateway timeout",
        "3 in a row",
        "source: degraded",
        "browser restarts: 2",
        "heartbeat",
    ):
        contains(title, piece, f"status tooltip includes {piece!r}")


@ui_test("cloned voice is named in the thread meta and AI messages")
def test_cloned_voice_in_thread(d: Dashboard):
    d.fixture["status"]["persona"] = {"key": "friend5", "name": "Friend5", "kind": "friend"}
    for item in d.fixture["personas"]:
        item["active"] = item["key"] == "friend5"
    page = d.page
    d.goto("/?thread=t-friend5")
    d.wait_thread("t-friend5")
    contains(text(page, "#conv-meta"), "voice: Friend5", "thread meta names the active cloned voice")
    eq(attr(page, "#conv-meta", "title"), "Replying as Friend5", "thread meta tooltip names the voice")
    authors = page.evaluate(
        """() => [...new Set([...document.querySelectorAll('#conv-body .msg[data-who="ai"] .msg-author')]
          .map((node) => node.textContent.trim()))]"""
    )
    eq(authors, ["Friend5"], "AI message bubbles use the active voice name")


@ui_test("quiet links, empty goal slots, and thread actions meet target heights")
def test_target_heights(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)

    def heights(selectors):
        return page.evaluate(
            """(selectors) => Object.fromEntries(selectors.map((selector) => {
                 const el = document.querySelector(selector);
                 if (!el) return [selector, null];
                 const rect = el.getBoundingClientRect();
                 return [selector, Math.round(rect.height * 10) / 10];
               }))""",
            selectors,
        )

    board_specs = [
        "#lane-add-shortcut",
        "#thread-clear",
        "#show-old",
        '.goal-row[data-empty="true"] .goal-line',
    ]
    for selector, height in heights(board_specs).items():
        check(height is not None and height >= 24, f"{selector} too short on desktop", f"height={height}")

    page.locator('#thread-list .thread[data-thread="t-friend5"]').click()
    d.wait_thread("t-friend5")
    for selector, height in heights(["#conv-goal", "#conv-takeover"]).items():
        check(height is not None and height >= 24, f"{selector} too short on desktop", f"height={height}")

    page.locator("#conv-back").click()
    d.wait_view("board")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(100)
    check_no_horizontal_overflow(page, "390 target sizes inbox")
    mobile_board_specs = [
        "#thread-clear",
        "#show-old",
        '.goal-row[data-empty="true"] .goal-line',
    ]
    for selector, height in heights(mobile_board_specs).items():
        check(height is not None and height >= 32, f"{selector} not touch-friendly at 390", f"height={height}")

    page.locator('#thread-list .thread[data-thread="t-friend5"]').click()
    d.wait_thread("t-friend5")
    mobile_thread = heights(["#conv-goal", "#conv-takeover"])
    check(
        mobile_thread["#conv-goal"] is not None and mobile_thread["#conv-goal"] >= 32,
        "conversation goal not touch-friendly on mobile",
        f"height={mobile_thread['#conv-goal']}",
    )
    check(
        mobile_thread["#conv-takeover"] is not None and mobile_thread["#conv-takeover"] >= 32,
        "reply-once action not touch-friendly on mobile",
        f"height={mobile_thread['#conv-takeover']}",
    )


@ui_test("skipped message reason toggles by keyboard and touch")
def test_skip_reason_toggle(d: Dashboard):
    d.fixture["conversations"]["t-friend5"]["messages"][0]["skip"] = "user replied"
    page = d.page
    d.goto("/?thread=t-friend5")
    d.wait_thread("t-friend5")
    toggle = page.locator("#conv-body .msg-skip-toggle")
    note = page.locator("#conv-body .msg-note[data-note-kind='skip']")
    eq(count(page, "#conv-body .msg-skip-toggle"), 1, "one skip toggle")
    eq(attr(page, "#conv-body .msg-skip-toggle", "aria-expanded"), "false", "starts collapsed")
    eq(note.is_visible(), False, "reason hidden before toggle")

    toggle.focus()
    page.keyboard.press("Enter")
    eq(attr(page, "#conv-body .msg-skip-toggle", "aria-expanded"), "true", "keyboard expands reason")
    eq(note.is_visible(), True, "reason visible after keyboard toggle")
    contains(text(page, "#conv-body .msg-note[data-note-kind='skip']"), "skipped · you answered first", "reason text")

    toggle.click()
    eq(attr(page, "#conv-body .msg-skip-toggle", "aria-expanded"), "false", "click collapses reason")
    eq(note.is_visible(), False, "reason hidden after second click")

    page.set_viewport_size({"width": 390, "height": 844})
    toggle.click()
    eq(attr(page, "#conv-body .msg-skip-toggle", "aria-expanded"), "true", "touch toggles at 390")
    eq(note.is_visible(), True, "reason visible on mobile")


@ui_test("voice selection keeps focus and form/status semantics are labelled")
def test_focus_and_semantics(d: Dashboard):
    page = d.page
    d.goto("/?view=personas")
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    row = page.locator('#persona-list .persona-row[data-persona="friend5"]')
    row.focus()
    page.keyboard.press("Enter")
    wait_text(page, "#persona-name", "Friend5")
    page.wait_for_function(
        """() => {
             const el = document.activeElement;
             return el && el.matches('#persona-list .persona-row[data-persona="friend5"]');
           }"""
    )

    semantics = page.evaluate(
        """() => {
             const attrs = (selector) => {
               const el = document.querySelector(selector);
               if (!el) return null;
               return {
                 label: el.getAttribute('aria-label'),
                 role: el.getAttribute('role'),
                 live: el.getAttribute('aria-live'),
               };
             };
             return {
               personaTest: attrs('#persona-test-text'),
               cloneTest: attrs('#clone-test-text'),
               proactiveAdvice: attrs('#proactive-advice'),
               statuses: [
                 '#onboard-status',
                 '#profile-message',
                 '#clone-status',
                 '#clone-save-status',
                 '#persona-message',
                 '#proactive-note',
               ].map((selector) => ({selector, ...attrs(selector)})),
             };
           }"""
    )
    for key in ("personaTest", "cloneTest", "proactiveAdvice"):
        check(
            semantics[key] and semantics[key]["label"],
            f"{key} input needs an accessible label",
            f"got={semantics[key]!r}",
        )
    for item in semantics["statuses"]:
        check(
            item and (item["role"] == "status" or item["live"] == "polite"),
            f"{item['selector']} should be a live status region",
            f"got={item!r}",
        )

    page.locator('#viewbar [data-view="board"]').click()
    d.wait_view("board")
    open_goal_editor(page, "friend5")
    eq(
        page.locator('form.goal-editor input[name="advice"]').get_attribute("aria-label"),
        "Advice for Friend5",
        "goal advice input labelled",
    )


@ui_test("reduced motion uses instant JS scrolling")
def test_reduced_motion_scroll(browser):
    reduced = Dashboard(browser, reduced_motion="reduce")
    try:
        reduced.goto("/")
        wait_count(reduced.page, "#thread-list .thread", 7)
        eq(reduced.page.evaluate("preferredScrollBehavior()"), "auto", "reduced motion uses auto scroll")
    finally:
        reduced.finish()
        reduced.close()

    normal = Dashboard(browser, reduced_motion="no-preference")
    try:
        normal.goto("/")
        wait_count(normal.page, "#thread-list .thread", 7)
        eq(normal.page.evaluate("preferredScrollBehavior()"), "smooth", "normal motion keeps smooth scroll")
    finally:
        normal.finish()
        normal.close()


@ui_test("Enter in clone Name field does not submit an empty save")
def test_clone_enter_does_not_save(d: Dashboard):
    page = d.page
    d.goto("/?view=personas")
    d.wait_view("personas")
    wait_count(page, "#persona-list .persona-row", 3)
    page.locator("#persona-new").click()
    wait_selector(page, "#clone-form")
    name = page.locator('#clone-form input[name="name"]')
    name.fill("Tester")
    name.press("Enter")
    page.wait_for_timeout(120)
    eq(page.locator("#clone-save-status").text_content().strip(), "", "no hidden empty-card error")
    eq(page.locator('.clone-step[data-step="1"]').is_visible(), True, "stays on source step")
    eq(d.posts, [], "Enter does not trigger a mutation")


@ui_test("/ focuses message log search unless typing")
def test_slash_focus_search(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.keyboard.press("/")
    eq(page.evaluate("document.activeElement && document.activeElement.id"), "search", "slash focuses search")
    eq(page.evaluate("document.querySelector('#decisions').open"), True, "slash opens the message log")
    page.keyboard.press("/")
    eq(page.locator("#search").input_value(), "/", "slash types inside search")
    eq(page.evaluate("document.activeElement && document.activeElement.id"), "search", "search keeps focus")


# ---------------------------------------------------------------------------
# 12. agent view
# ---------------------------------------------------------------------------

AGENT_CONTRAST = [
    ("agent name", "#agent-name"),
    ("agent state", "#agent-state-text"),
    ("agent sub", "#agent-sub"),
    ("agent meta", "#agent-meta"),
    ("agent channel on", ".agent-channel[data-on='true']"),
    ("agent channel off", ".agent-channel[data-on='false']"),
    ("panel sub", ".agent-panel-sub"),
    ("chat sync", "#agent-chat-sync"),
    ("composer hint", ".agent-hint"),
    ("agent author", ".agent-msg[data-role='agent'] .agent-msg-author"),
    ("agent time", ".agent-msg[data-role='agent'] .agent-msg-head time"),
    ("agent bubble", ".agent-msg[data-role='agent'] .agent-bubble"),
    ("owner bubble", ".agent-msg[data-role='owner'] .agent-bubble"),
    ("owner author", ".agent-msg[data-role='owner'] .agent-msg-author"),
    ("agent typing", "#agent-typing"),
    ("approval tool", ".approval-tool"),
    ("approval code", ".approval-code"),
    ("approval expiry", ".approval-expiry"),
    ("approval meta", ".approval-meta"),
    ("approval summary", ".approval-summary"),
    ("approval args pre", ".approval-args pre"),
    ("approval approve button", ".approval-approve"),
    ("approval deny button", ".approval-deny"),
    ("risk high chip", ".agent-chip[data-state='risk-high']"),
    ("risk low chip", ".agent-tool-row .agent-chip[data-state='risk-low']"),
    ("risk medium chip", ".agent-tool-row .agent-chip[data-state='risk-medium']"),
    ("work summary", "#agent-work-summary"),
    ("run text", "#agent-runs .agent-row-text"),
    ("run meta", "#agent-runs .agent-row-meta"),
    ("running chip", "#agent-runs .agent-chip[data-state='running']"),
    ("queued chip", "#agent-jobs .agent-chip[data-state='queued']"),
    ("done chip", "#agent-jobs .agent-chip[data-state='done']"),
    ("cancel job link", "#agent-jobs [data-job-cancel]"),
    ("event time", "#agent-events .agent-event time"),
    ("event kind", "#agent-events .agent-event-kind"),
    ("event text", "#agent-events .agent-event-text"),
    ("event meta", "#agent-events .agent-event-meta"),
    ("memory row text", "#agent-memory-list .agent-row-text"),
    ("memory row meta", "#agent-memory-list .agent-row-meta"),
    ("memory delete", "#agent-memory-list [data-memory-delete]"),
    ("reminder pending chip", "#agent-reminders-list .agent-chip[data-state='pending']"),
    ("routine name", "#agent-routines-list .agent-row-title"),
    ("routine schedule", "#agent-routines-list .agent-schedule"),
    ("routine switch", ".agent-switch[aria-checked='true']"),
    ("mcp server name", ".agent-mcp-name"),
    ("mcp refresh", ".agent-mcp-server [data-mcp-refresh]"),
    ("tool name", ".agent-tool-name"),
    ("tool desc", ".agent-tool-desc"),
    ("form label", "#agent-memory-form .agent-field"),
    ("form input", "#agent-memory-form input[name='content']"),
    ("mcp add summary", "#agent-mcp-add summary"),
    ("mcp add field", "#agent-mcp-form .agent-field"),
    ("tool search label", ".agent-search-field"),
]


def agent_login(d: Dashboard, token=None, wait_for="#agent-messages .agent-msg"):
    page = d.page
    token = token or d.fixture["agent"]["token"]
    d.goto("/?view=agent")
    wait_selector(page, "#agent-auth")
    page.fill("#agent-token", token)
    page.click("#agent-auth-save")
    wait_selector(page, "#agent-app")
    if wait_for:
        wait_selector(page, wait_for)
    return page


def agent_writes(d: Dashboard, method, path):
    return [
        item
        for item in d.agent_writes
        if item["method"] == method and item["path"] == path
    ]


@ui_test("agent tab gates on token, loads chat, and survives navigation")
def test_agent_tab_and_auth_gate(d: Dashboard):
    page = d.page
    d.goto("/")
    wait_count(page, "#thread-list .thread", 7)
    eq(page.locator('#viewbar [data-view="agent"]').count(), 1, "Agent tab exists")
    page.locator('#viewbar [data-view="agent"]').click()
    wait_selector(page, "#agent-auth")
    wait_url(d, "view=agent")
    eq(attr(page, '#viewbar [data-view="agent"]', "aria-pressed"), "true", "Agent tab pressed")
    eq(page.locator("#agent-view").is_visible(), True, "agent view visible")
    eq(page.locator("#agent-app").is_hidden(), True, "agent app hidden before token")
    eq(page.locator(".lanes").is_hidden(), True, "lane strip hidden in Agent")
    eq(page.locator(".foot").is_hidden(), True, "footer hidden in Agent")
    eq(page.locator("#agent-token").get_attribute("type"), "password", "token input is masked")
    contains(text(page, ".agent-auth-copy"), "~/.dispatch/agent/agent.token", "token path shown")
    eq(page.locator('label[for="agent-token"]').count(), 1, "token input has a label")
    eq(
        any(request.startswith("GET /api/agent/") or "/api/agent/" in request for request in d.requests),
        False,
        "no agent API call before a token is saved",
    )

    token = d.fixture["agent"]["token"]
    page.fill("#agent-token", token)
    page.click("#agent-auth-save")
    wait_selector(page, "#agent-messages .agent-msg")
    wait_count(page, "#agent-messages .agent-msg", 2)
    eq(page.locator("#agent-auth").is_hidden(), True, "auth panel hidden after save")
    eq(page.locator("#agent-app").is_visible(), True, "agent app visible after save")
    eq(page.evaluate("localStorage.getItem('dispatch-agent-token')"), token, "token stored in localStorage")
    eq(page.evaluate("document.querySelector('.statusbar').innerText.includes('ui-agent-token')"), False, "token not rendered")
    eq(text(page, "#agent-name"), "Dispatch", "agent name")
    contains(text(page, "#agent-sub"), "muse-ember-1.1-free", "model shown")
    eq(text(page, "#agent-state-text").lower(), "live", "live state")
    contains(text(page, "#agent-meta"), "webchat on", "enabled channel shown")
    contains(text(page, "#agent-meta"), "telegram off", "disabled channel shown")
    eq(count(page, '#agent-messages .agent-msg[data-role="owner"]'), 1, "owner message")
    eq(count(page, '#agent-messages .agent-msg[data-role="agent"]'), 1, "agent message")
    contains(text(page, '#agent-messages .agent-msg[data-role="agent"]'), "Checked five DMs", "agent message text")
    eq(count(page, "#agent-messages time"), 2, "message timestamps")
    eq(page.locator("#agent-typing").is_visible(), True, "active run pending indicator visible")
    contains(text(page, "#agent-typing"), "working · run #2", "pending indicator names run")
    eq(page.locator("#agent-input").get_attribute("aria-label"), None, "input labelled by label element")
    eq(page.locator('label[for="agent-input"]').count(), 1, "composer label")
    eq(page.locator("#agent-messages").get_attribute("aria-label"), "Conversation with Dispatch", "chat log label")

    page.go_back()
    d.wait_view("board")
    eq(page.locator("#agent-view").is_hidden(), True, "back leaves Agent view")
    eq("agent-open" in (page.evaluate("document.body.className") or ""), False, "agent body class removed")
    page.go_forward()
    wait_selector(page, "#agent-messages .agent-msg")
    eq(qv(d, "view"), "agent", "forward returns to Agent view")
    eq(page.locator("#agent-app").is_visible(), True, "stored token restores app on forward")

    d.goto("/?view=agent")
    wait_selector(page, "#agent-messages .agent-msg")
    eq(page.locator("#agent-auth").is_hidden(), True, "deep link uses stored token")


@ui_test("wrong agent token is rejected and cleared; logout clears storage")
def test_agent_auth_rejection_and_logout(d: Dashboard):
    d.allow_http.add(401)
    d.allow_console.append(re.compile(r"401|Unauthorized|Failed to load resource|agent token", re.I))
    page = d.page
    d.goto("/?view=agent")
    wait_selector(page, "#agent-auth")
    page.fill("#agent-token", "wrong-token")
    page.click("#agent-auth-save")
    wait_selector(page, "#agent-auth-error")
    contains(text(page, "#agent-auth-error"), "didn't work", "rejected token copy")
    contains(text(page, "#agent-auth-error"), "~/.dispatch/agent/agent.token", "rejected token points at path")
    eq(page.locator("#agent-app").is_hidden(), True, "app stays hidden on 401")
    eq(page.evaluate("localStorage.getItem('dispatch-agent-token')"), None, "bad token cleared from storage")
    check("wrong-token" not in page.content(), "token value not rendered into the page")

    page.fill("#agent-token", d.fixture["agent"]["token"])
    page.click("#agent-auth-save")
    wait_selector(page, "#agent-messages .agent-msg")
    page.locator("#agent-logout").click()
    wait_selector(page, "#agent-auth")
    contains(text(page, "#agent-auth-status"), "Token removed", "logout status")
    eq(page.locator("#agent-app").is_hidden(), True, "app hidden after logout")
    eq(page.evaluate("localStorage.getItem('dispatch-agent-token')"), None, "logout clears storage")
    eq(page.evaluate("document.activeElement && document.activeElement.id"), "agent-token", "focus returns to token input")

    page.fill("#agent-token", d.fixture["agent"]["token"])
    page.click("#agent-auth-save")
    wait_selector(page, "#agent-messages .agent-msg")
    d.overrides["/api/agent/messages"] = (401, {"error": "unauthorized"})
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_selector(page, "#agent-auth")
    wait_selector(page, "#agent-auth-error")
    eq(page.locator("#agent-app").is_hidden(), True, "mid-session 401 gates the app")
    eq(page.evaluate("localStorage.getItem('dispatch-agent-token')"), None, "mid-session 401 clears storage")


@ui_test("agent chat sends with Enter, escapes HTML, links safely, and polls after last id")
def test_agent_chat_send_escape_and_poll(d: Dashboard):
    agent = d.fixture["agent"]
    agent["messages"][1]["text"] = (
        'Checked. <img src=x onerror="window.__agentXss=1"> notes at http://example.com/notes'
    )
    page = agent_login(d)
    eq(count(page, "#agent-messages img"), 0, "message HTML is escaped")
    eq(page.evaluate("window.__agentXss || 0"), 0, "inline handler never runs")
    contains(text(page, '#agent-messages .agent-msg[data-role="agent"]'), "<img", "raw html shown as text")
    link = page.locator('#agent-messages a[href="http://example.com/notes"]')
    eq(link.count(), 1, "http link rendered as anchor")
    eq(link.get_attribute("rel"), "noopener noreferrer", "link rel")
    eq(link.get_attribute("target"), "_blank", "link target")

    input_box = page.locator("#agent-input")
    input_box.focus()
    page.keyboard.type("check the lab")
    page.keyboard.press("Shift+Enter")
    page.keyboard.type("also ping Friend5")
    eq(input_box.input_value(), "check the lab\nalso ping Friend5", "Shift+Enter adds a newline")
    page.keyboard.press("Enter")
    wait_count(page, "#agent-messages .agent-msg", 3)
    eq(input_box.input_value(), "", "composer clears after send")
    owner = page.locator('#agent-messages .agent-msg[data-role="owner"]').last
    contains(owner.inner_text(), "check the lab", "sent text shown")
    contains(owner.inner_text(), "also ping Friend5", "newline text shown")
    writes = agent_writes(d, "POST", "/api/agent/message")
    eq(len(writes), 1, "one agent message POST")
    eq(writes[0]["body"]["text"], "check the lab\nalso ping Friend5", "message body text")
    eq(writes[0]["body"]["channel"], "webchat", "message channel")
    eq(writes[0]["body"]["conversation_id"], "webchat:main", "message conversation")
    includes_after_zero = any(
        request["path"] == "/api/agent/messages"
        and request["query"].get("after") == ["0"]
        and request["query"].get("conversation_id") == ["webchat:main"]
        for request in d.agent_requests
    )
    check(includes_after_zero, "initial messages request should ask after=0 for webchat:main")
    includes_after_last = any(
        request["path"] == "/api/agent/messages" and request["query"].get("after") == ["3"]
        for request in d.agent_requests
    )
    check(includes_after_last, "poll should ask for messages after the last id")

    next_id = agent["next"]["message"]
    agent["messages"].append(
        {
            "id": next_id,
            "conversation_id": "webchat:main",
            "role": "agent",
            "text": "Checked. Friend5 is free Saturday.",
            "created_at": "2026-12-14T05:00:00Z",
            "channel": "webchat",
            "run_id": None,
            "meta": {},
        }
    )
    agent["next"]["message"] = next_id + 1
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_text(page, '#agent-messages .agent-msg[data-role="agent"]:last-child .agent-bubble', "Checked. Friend5 is free Saturday.")
    eq(count(page, '#agent-messages .agent-msg[data-role="agent"]'), 2, "new agent message appended by polling")

    input_box.fill("   ")
    page.locator("#agent-send").click()
    wait_selector(page, "#agent-chat-error")
    contains(text(page, "#agent-chat-error"), "Write a message first", "empty composer validation")
    eq(len(agent_writes(d, "POST", "/api/agent/message")), 1, "empty text does not POST")


@ui_test("agent chat renders agent image messages inline")
def test_agent_chat_inline_image_message(d: Dashboard):
    page = agent_login(d)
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
                "id": "b" * 24,
                "kind": "image",
                "mime": "image/png",
                "ext": "png",
                "size": 68,
                "name": "shot.png",
                "file": "bbbbbbbbbbbbbbbbbbbbbbbb.png",
                "url": "/api/agent/media/" + "b" * 24,
            }],
        },
    })
    agent["next"]["message"] = next_id + 1
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    try:
        page.wait_for_function(
            """() => {
              const img = document.querySelector('#agent-messages .agent-msg-attachment img');
              return Boolean(img && img.src.startsWith('blob:'));
            }""",
            timeout=7000,
        )
    except Exception as exc:
        raise Failure(f"agent image attachment never rendered: {exc}") from exc
    contains(text(page, "#agent-messages .agent-msg-attachment"), "shot.png", "image name shown")
    contains(text(page, '#agent-messages .agent-msg[data-role="agent"]'), "here it is", "image caption shown")


@ui_test("agent approvals show readable args and approve or deny via resolve")
def test_agent_approvals_approve_and_deny(d: Dashboard):
    page = agent_login(d)
    wait_count(page, ".approval-card", 1)
    eq(text(page, "#agent-approvals-count"), "1", "pending approval count")
    contains(text(page, ".approval-card"), "dispatch_send_dm", "tool name")
    contains(text(page, ".approval-card"), "high risk", "risk badge")
    contains(text(page, ".approval-card"), "A7K2", "approval code")
    contains(text(page, ".approval-summary"), "Send Friend5 a message", "approval summary")
    contains(text(page, ".approval-expiry"), "expires", "approval expiry")
    page.locator(".approval-args summary").click()
    wait_selector(page, ".approval-args pre")
    contains(text(page, ".approval-args pre"), "discord:friend5", "args preview")
    contains(text(page, ".approval-args pre"), "u free saturday at the lake?", "args message")

    page.locator('.approval-card [data-decision="approve"]').click()
    wait_count(page, ".approval-card", 0)
    wait_selector(page, "#agent-approvals .agent-empty")
    contains(text(page, "#agent-approvals .agent-empty"), "No approvals waiting", "calm empty state")
    eq(text(page, "#agent-approvals-count"), "", "approval count clears")
    writes = agent_writes(d, "POST", "/api/agent/approvals/resolve")
    eq(writes[-1]["body"], {"id": "appr_1", "decision": "approve"}, "approve payload")
    eq(d.fixture["agent"]["approvals"][0]["status"], "approved", "approval approved in fixture")
    contains(text(page, "#agent-action-status"), "Approved A7K2", "approve confirmation")

    agent = d.fixture["agent"]
    second = copy.deepcopy(agent["approvals"][0])
    second.update(
        {
            "id": "appr_2",
            "code": "B8M4",
            "status": "pending",
            "tool": "dispatch_run_command",
            "summary": "Run the UI smoke suite in the workspace.",
            "args": {"command": "harness/.venv/bin/python tests/ui/smoke.py"},
            "risk": "medium",
            "created_at": "2026-12-14T05:00:00Z",
            "expires_at": "2099-01-01T00:00:00Z",
            "resolved_at": None,
        }
    )
    agent["approvals"].append(second)
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_count(page, ".approval-card", 1)
    page.locator('.approval-card [data-decision="deny"]').click()
    wait_count(page, ".approval-card", 0)
    writes = agent_writes(d, "POST", "/api/agent/approvals/resolve")
    eq(writes[-1]["body"], {"id": "appr_2", "decision": "deny"}, "deny payload")
    eq(second["status"], "denied", "approval denied in fixture")
    contains(text(page, "#agent-action-status"), "Denied B8M4", "deny confirmation")


@ui_test("agent pause, resume, and stop update header and fixture")
def test_agent_pause_resume_stop(d: Dashboard):
    page = agent_login(d)
    eq(text(page, "#agent-state-text").lower(), "live", "starts live")
    page.locator("#agent-pause").click()
    wait_text(page, "#agent-state-text", "paused")
    eq(attr(page, "#agent-pause", "aria-pressed"), "true", "pause pressed")
    eq(text(page, "#agent-pause"), "resume agent", "pause button label")
    writes = agent_writes(d, "POST", "/api/agent/pause")
    eq(writes[-1]["body"], {"paused": True}, "pause request body")
    eq(d.fixture["agent"]["paused"], True, "fixture paused")

    page.locator("#agent-pause").click()
    wait_text(page, "#agent-state-text", "live")
    eq(text(page, "#agent-pause"), "pause agent", "resume button label")
    writes = agent_writes(d, "POST", "/api/agent/pause")
    eq(writes[-1]["body"], {"paused": False}, "resume request body")

    page.locator("#agent-stop").click()
    page.wait_for_function(
        "() => document.querySelector('#agent-action-status').textContent.includes('Stopped 1 run and 1 job.')"
    )
    stop_writes = agent_writes(d, "POST", "/api/agent/stop")
    eq(len(stop_writes), 1, "one stop request")
    contains(text(page, "#agent-action-status"), "Stopped 1 run and 1 job.", "stop confirmation")
    wait_count(page, "#agent-jobs .agent-chip[data-state='cancelled']", 1)
    eq(count(page, "#agent-jobs [data-job-cancel]"), 0, "no cancel action on cancelled job")
    wait_count(page, "#agent-runs .agent-chip[data-state='cancelled']", 1)
    eq(page.locator("#agent-typing").is_hidden(), True, "pending indicator hides with no active run")


@ui_test("agent memory, reminders, and routines add, toggle, run, cancel, and delete")
def test_agent_memory_reminders_routines(d: Dashboard):
    d.allow_http.add(400)
    d.allow_console.append(re.compile(r"content too short|Failed to load resource|400"))
    page = agent_login(d)
    wait_count(page, "#agent-memory-list .agent-row", 2)

    page.fill('#agent-memory-form input[name="content"]', "Friend3 likes the lake.")
    page.fill('#agent-memory-form input[name="scope"]', "friend3")
    page.locator('#agent-memory-form button[type="submit"]').click()
    wait_count(page, "#agent-memory-list .agent-row", 3)
    writes = agent_writes(d, "POST", "/api/agent/memory")
    eq(writes[-1]["body"], {"content": "Friend3 likes the lake.", "scope": "friend3"}, "memory payload")
    eq(d.fixture["agent"]["memory"][-1]["content"], "Friend3 likes the lake.", "memory added in fixture")
    row = page.locator("#agent-memory-list .agent-row", has_text="Friend3 likes the lake.")
    row.locator("[data-memory-delete]").click()
    wait_count(page, "#agent-memory-list .agent-row", 2)
    delete_writes = agent_writes(d, "DELETE", "/api/agent/memory/13")
    eq(len(delete_writes), 1, "memory delete request")
    eq(len(d.fixture["agent"]["memory"]), 2, "memory removed in fixture")

    d.overrides["POST /api/agent/memory"] = (400, {"error": "content too short"})
    page.fill('#agent-memory-form input[name="content"]', "x")
    page.locator('#agent-memory-form button[type="submit"]').click()
    wait_selector(page, "#agent-memory-error")
    contains(text(page, "#agent-memory-error"), "content too short", "inline memory error")
    eq(page.locator('#agent-memory-form input[name="content"]').input_value(), "x", "form keeps text after error")
    d.overrides.pop("POST /api/agent/memory")
    page.fill('#agent-memory-form input[name="content"]', "")

    wait_count(page, "#agent-reminders-list .agent-row", 2)
    page.fill('#agent-reminder-form input[name="text"]', "Check the build log.")
    page.fill('#agent-reminder-form input[name="minutes"]', "15")
    page.locator('#agent-reminder-form button[type="submit"]').click()
    wait_count(page, "#agent-reminders-list .agent-row", 3)
    writes = agent_writes(d, "POST", "/api/agent/reminders")
    eq(writes[-1]["body"]["text"], "Check the build log.", "reminder text")
    eq(writes[-1]["body"]["delay_seconds"], 900, "reminder delay seconds")
    row = page.locator("#agent-reminders-list .agent-row", has_text="Check the build log.")
    row.locator("[data-reminder-cancel]").click()
    wait_selector(page, "#agent-reminders-list .agent-row[data-reminder-id='33'] .agent-chip[data-state='cancelled']")
    eq(len(agent_writes(d, "DELETE", "/api/agent/reminders/33")), 1, "reminder cancel request")

    wait_count(page, "#agent-routines-list .agent-row", 1)
    page.fill('#agent-routine-form input[name="name"]', "Friday build check")
    page.fill('#agent-routine-form input[name="schedule"]', "0 17 * * 5")
    page.fill('#agent-routine-form textarea[name="prompt"]', "Check CI and list failed jobs.")
    page.locator('#agent-routine-form button[type="submit"]').click()
    wait_count(page, "#agent-routines-list .agent-row", 2)
    writes = agent_writes(d, "POST", "/api/agent/routines")
    eq(
        writes[-1]["body"],
        {
            "name": "Friday build check",
            "prompt": "Check CI and list failed jobs.",
            "schedule": "0 17 * * 5",
            "enabled": True,
        },
        "routine create payload",
    )
    routine_row = page.locator("#agent-routines-list .agent-row[data-routine-id='42']")
    routine_row.locator("[data-routine-toggle='42']").click()
    page.wait_for_function(
        "() => document.querySelector(\"[data-routine-toggle='42']\").getAttribute('aria-checked') === 'false'"
    )
    writes = agent_writes(d, "POST", "/api/agent/routines")
    eq(writes[-1]["body"]["enabled"], False, "routine toggle payload")
    eq(writes[-1]["body"]["name"], "Friday build check", "routine toggle preserves name")
    page.locator("[data-routine-run='42']").click()
    page.wait_for_function(
        "() => document.querySelector('#agent-routine-status').textContent.includes('Started run #3')"
    )
    contains(text(page, "#agent-routine-status"), "Started run #3", "routine run confirmation")
    eq(len(agent_writes(d, "POST", "/api/agent/routines/42/run")), 1, "routine run request")
    page.locator("[data-routine-delete='42']").click()
    wait_count(page, "#agent-routines-list .agent-row", 1)
    eq(len(agent_writes(d, "DELETE", "/api/agent/routines/42")), 1, "routine delete request")


@ui_test("agent MCP servers and tools search add, refresh, delete; jobs cancel and events expand")
def test_agent_mcp_jobs_events(d: Dashboard):
    d.fixture["agent"]["mcp"][0]["tools"][1]["enabled"] = False
    page = agent_login(d)
    wait_count(page, "#agent-mcp-list .agent-mcp-server", 2)
    wait_count(page, "#agent-tools-list .agent-tool-row", 3)
    tool_row = page.locator("#agent-tools-list .agent-tool-row[data-tool-name='write_file']")
    wait_selector(page, "#agent-tools-list .agent-tool-row[data-tool-name='write_file'] [data-mcp-tool-name='write_file']")
    contains(tool_row.inner_text(), "off", "disabled tool chip")
    tool_row.locator("[data-mcp-tool-name='write_file']").click()
    page.wait_for_function(
        "() => { const row = document.querySelector(\"#agent-tools-list .agent-tool-row[data-tool-name='write_file']\"); return row && !row.textContent.includes('off'); }"
    )
    toggle_writes = agent_writes(d, "POST", "/api/agent/mcp/filesystem/tools/write_file")
    eq(toggle_writes[-1]["body"], {"enabled": True}, "mcp tool enable payload")
    eq(d.fixture["agent"]["mcp"][0]["tools"][1]["enabled"], True, "mcp tool enabled in fixture")
    eq(text(page, "#agent-tools-count"), "3", "tool count")
    contains(text(page, "#agent-mcp-list .agent-mcp-server[data-mcp-server='filesystem']"), "stdio", "stdio transport")
    contains(text(page, "#agent-mcp-list .agent-mcp-server[data-mcp-server='filesystem']"), "2 tools", "tool count per server")
    contains(text(page, "#agent-mcp-list .agent-mcp-server[data-mcp-server='calendar']"), "http", "http transport")
    eq(
        count(page, "#agent-tools-list .agent-chip[data-state='risk-high']"),
        1,
        "high risk badge",
    )
    contains(text(page, "#agent-tools-list"), "mcp__filesystem__write_file", "namespaced tool name")

    page.fill("#agent-tool-search", "write")
    wait_count(page, "#agent-tools-list .agent-tool-row", 1)
    eq(text(page, "#agent-tools-count"), "1 of 3", "filtered tool count")
    contains(text(page, "#agent-tools-list"), "write_file", "search filters tools")
    page.fill("#agent-tool-search", "zzzz")
    wait_selector(page, "#agent-tools-list .agent-empty")
    contains(text(page, "#agent-tools-list .agent-empty"), "No tools match", "empty tool search")
    page.fill("#agent-tool-search", "")
    wait_count(page, "#agent-tools-list .agent-tool-row", 3)

    page.locator("#agent-mcp-add summary").click()
    wait_selector(page, "#agent-mcp-form")
    page.fill('#agent-mcp-form input[name="name"]', "notes")
    page.fill('#agent-mcp-form input[name="command"]', "npx")
    page.fill('#agent-mcp-form textarea[name="args"]', "-y\nnotes-mcp")
    page.fill('#agent-mcp-form textarea[name="env"]', "NOTES_DIR=/tmp")
    page.locator('#agent-mcp-form button[type="submit"]').click()
    wait_count(page, "#agent-mcp-list .agent-mcp-server", 3)
    wait_selector(page, "#agent-mcp-list .agent-mcp-server[data-mcp-server='notes']")
    writes = agent_writes(d, "POST", "/api/agent/mcp")
    eq(writes[-1]["body"]["name"], "notes", "stdio server name")
    eq(writes[-1]["body"]["transport"], "stdio", "stdio server transport")
    eq(writes[-1]["body"]["command"], "npx", "stdio server command")
    eq(writes[-1]["body"]["args"], ["-y", "notes-mcp"], "stdio server args")
    eq(writes[-1]["body"]["env"], {"NOTES_DIR": "/tmp"}, "stdio server env")
    contains(text(page, "#agent-mcp-form-status"), "Server saved and refreshed", "server add status")
    eq(page.locator('#agent-mcp-form input[name="name"]').input_value(), "", "form resets after add")
    wait_count(page, "#agent-tools-list .agent-tool-row", 4)

    page.select_option("#agent-mcp-transport", "http")
    eq(page.locator('[data-mcp-field="http"]').is_visible(), True, "http URL field visible")
    eq(page.locator('[data-mcp-field="stdio"]').first.is_visible(), False, "stdio field hidden")
    page.fill('#agent-mcp-form input[name="name"]', "remote")
    page.fill('#agent-mcp-form input[name="url"]', "http://127.0.0.1:9000/mcp")
    page.locator('#agent-mcp-form button[type="submit"]').click()
    wait_count(page, "#agent-mcp-list .agent-mcp-server", 4)
    writes = agent_writes(d, "POST", "/api/agent/mcp")
    eq(writes[-1]["body"]["name"], "remote", "http server name")
    eq(writes[-1]["body"]["transport"], "http", "http server transport")
    eq(writes[-1]["body"]["url"], "http://127.0.0.1:9000/mcp", "http server url")
    check("command" not in writes[-1]["body"], "http server omits stdio command")

    page.locator("[data-mcp-refresh='notes']").click()
    page.wait_for_function(
        "() => document.querySelector('#agent-mcp-form-status').textContent.includes('Refreshed notes.')"
    )
    eq(len(agent_writes(d, "POST", "/api/agent/mcp/notes/refresh")), 1, "mcp refresh request")
    page.locator("[data-mcp-delete='notes']").click()
    wait_count(page, "#agent-mcp-list .agent-mcp-server", 3)
    eq(len(agent_writes(d, "DELETE", "/api/agent/mcp/notes")), 1, "mcp delete request")

    wait_count(page, "#agent-jobs .agent-row", 2)
    eq(count(page, "#agent-jobs [data-job-cancel]"), 1, "only active job has cancel")
    page.locator("[data-job-cancel='21']").click()
    wait_count(page, "#agent-jobs .agent-row[data-job-id='21'] .agent-chip[data-state='cancelled']", 1)
    eq(len(agent_writes(d, "POST", "/api/agent/jobs/21/cancel")), 1, "job cancel request")
    contains(text(page, "#agent-action-status"), "Cancelled job #21", "job cancel status")
    eq(count(page, "#agent-jobs [data-job-cancel]"), 0, "cancel removed after job cancel")

    page.locator("#agent-events-details summary").click()
    wait_selector(page, "#agent-events .agent-event")
    eq(count(page, "#agent-events .agent-event"), 3, "event timeline rows")
    contains(text(page, "#agent-events"), "Waiting for approval", "event timeline text")
    eq(text(page, "#agent-events-count"), "3", "event count")


@ui_test("agent events poll after the last id and stale approvals surface as errors")
def test_agent_events_poll_and_approval_conflict(d: Dashboard):
    d.allow_http.add(409)
    d.allow_console.append(re.compile(r"409|Failed to load resource|approval already resolved"))
    page = agent_login(d)
    wait_count(page, ".approval-card", 1)
    initial_event_requests = [
        request for request in d.agent_requests
        if request["path"] == "/api/agent/events" and request["query"].get("tail") == ["1"]
    ]
    check(initial_event_requests, "initial event load asks for the tail")

    page.locator("#agent-events-details summary").click()
    wait_count(page, "#agent-events .agent-event", 3)
    agent = d.fixture["agent"]
    agent["events"].append(
        {
            "id": 4,
            "run_id": 2,
            "job_id": None,
            "kind": "run_started",
            "text": "Fresh event after the first page.",
            "data": {},
            "created_at": "2026-12-14T05:00:00Z",
        }
    )
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    wait_text(page, "#agent-events .agent-event-kind", "run_started")
    includes_after_last = any(
        request["path"] == "/api/agent/events" and request["query"].get("after") == ["3"]
        for request in d.agent_requests
    )
    check(includes_after_last, "events poll asks after the last event id")
    contains(text(page, "#agent-events"), "Fresh event after the first page.", "new event rendered")

    # An approval that expired elsewhere returns 409; the card disappears and
    # the UI reports the failure instead of claiming it was approved.
    agent["approvals"][0]["status"] = "expired"
    page.locator('.approval-card [data-decision="approve"]').click()
    wait_count(page, ".approval-card", 0)
    page.wait_for_function(
        "() => document.querySelector('#agent-action-status').textContent.includes('already resolved')"
    )
    contains(text(page, "#agent-action-status"), "already resolved", "stale approval error status")
    eq("Approved" in text(page, "#agent-action-status"), False, "stale approval is not reported approved")


@ui_test("agent view fits 390, 768, 1024, and 1440 and keeps controls accessible")
def test_agent_responsive_and_targets(browser):
    for width, height in ((390, 844), (768, 1024), (1024, 768), (1440, 900)):
        d = Dashboard(browser, viewport={"width": width, "height": height})
        try:
            page = agent_login(d)
            wait_count(page, ".approval-card", 1)
            wait_count(page, "#agent-mcp-list .agent-mcp-server", 2)
            check_no_horizontal_overflow(page, f"{width}px agent view")
            eq(
                attr(page, '#viewbar [data-view="agent"]', "aria-pressed"),
                "true",
                f"{width}px Agent tab pressed",
            )
            geometry = page.evaluate(
                """() => {
                     const chat = document.querySelector('.agent-chat').getBoundingClientRect();
                     const rail = document.querySelector('.agent-rail').getBoundingClientRect();
                     const controls = [...document.querySelectorAll('#agent-app button, #agent-app summary, #agent-app input, #agent-app select, #agent-app textarea')]
                       .filter((el) => {
                         if (el.disabled || el.closest('[hidden]')) return false;
                         const rect = el.getBoundingClientRect();
                         const style = getComputedStyle(el);
                         return rect.width > 0 && rect.height > 0 && style.display !== 'none' && style.visibility !== 'hidden';
                       })
                       .map((el) => {
                         const rect = el.getBoundingClientRect();
                         return {tag: el.tagName, text: (el.textContent || el.getAttribute('aria-label') || el.name || '').trim().slice(0, 30), h: Math.round(rect.height * 10) / 10};
                       });
                     return {chat, rail, controls};
                   }"""
            )
            if width <= 1000:
                check(
                    geometry["rail"]["y"] >= geometry["chat"]["y"] + geometry["chat"]["height"] - 1,
                    f"{width}px agent rail should stack under chat",
                    f"chat.bottom={geometry['chat']['y'] + geometry['chat']['height']:.1f} rail.top={geometry['rail']['y']:.1f}",
                )
            else:
                check(
                    geometry["rail"]["x"] >= geometry["chat"]["x"] + geometry["chat"]["width"] - 1,
                    f"{width}px agent rail should sit beside chat",
                    f"chat.right={geometry['chat']['x'] + geometry['chat']['width']:.1f} rail.x={geometry['rail']['x']:.1f}",
                )
            minimum = 32 if width == 390 else 24
            short = [item for item in geometry["controls"] if item["h"] < minimum - 0.5]
            check(not short, f"{width}px controls below {minimum}px", f"{short[:8]}")
            labels = page.evaluate(
                """() => {
                     const field = (selector) => {
                       const el = document.querySelector(selector);
                       if (!el) return false;
                       return Boolean(el.getAttribute('aria-label')) || Boolean(el.id && document.querySelector(`label[for="${el.id}"]`))
                         || Boolean(el.closest('label'));
                     };
                     return {
                       input: field('#agent-input'),
                       toolSearch: field('#agent-tool-search'),
                       memory: field('#agent-memory-form input[name="content"]'),
                       reminder: field('#agent-reminder-form input[name="text"]'),
                       routine: field('#agent-routine-form input[name="name"]'),
                     };
                   }"""
            )
            for name, ok in labels.items():
                check(ok, f"{width}px {name} control needs an accessible label")
        finally:
            d.finish()
            d.close()


@ui_test("agent surfaces stay readable in dark and light themes")
def test_agent_contrast(d: Dashboard):
    page = agent_login(d)
    wait_count(page, ".approval-card", 1)
    page.locator(".approval-args summary").click()
    wait_selector(page, ".approval-args pre")
    page.locator("#agent-events-details summary").click()
    wait_selector(page, "#agent-events .agent-event")
    page.locator("#agent-mcp-add summary").click()
    wait_selector(page, "#agent-mcp-form")
    check_contrast(page, AGENT_CONTRAST, 4.5, "dark agent contrast")

    page.locator("#theme").click()
    page.wait_for_function("() => document.documentElement.dataset.theme === 'light'")
    page.wait_for_timeout(120)
    check_contrast(page, AGENT_CONTRAST, 4.5, "light agent contrast")


@ui_test("agent empty states stay calm across every panel")
def test_agent_empty_states(d: Dashboard):
    agent = d.fixture["agent"]
    for key in (
        "messages",
        "approvals",
        "runs",
        "jobs",
        "events",
        "memory",
        "reminders",
        "routines",
        "mcp",
    ):
        agent[key] = []
    page = agent_login(d, wait_for="#agent-messages .agent-empty")
    eq(count(page, "#agent-messages .agent-msg"), 0, "no messages")
    contains(text(page, "#agent-messages .agent-empty"), "No messages yet", "messages empty copy")
    eq(page.locator("#agent-typing").is_hidden(), True, "no pending indicator with no runs")
    contains(text(page, "#agent-approvals .agent-empty"), "No approvals waiting", "approvals empty copy")
    contains(text(page, "#agent-runs .agent-empty"), "No runs yet.", "runs empty copy")
    contains(text(page, "#agent-jobs .agent-empty"), "No jobs yet.", "jobs empty copy")
    page.locator("#agent-events-details summary").click()
    wait_selector(page, "#agent-events .agent-empty")
    contains(text(page, "#agent-events .agent-empty"), "No events yet.", "events empty copy")
    contains(text(page, "#agent-memory-list .agent-empty"), "No memories yet", "memory empty copy")
    contains(text(page, "#agent-reminders-list .agent-empty"), "No reminders yet", "reminders empty copy")
    contains(text(page, "#agent-routines-list .agent-empty"), "No routines yet", "routines empty copy")
    contains(text(page, "#agent-mcp-list .agent-empty"), "No MCP servers yet", "mcp empty copy")
    contains(text(page, "#agent-tools-list .agent-empty"), "No tools discovered yet", "tools empty copy")


@ui_test("agent panel errors surface inline and retry without hiding the rest")
def test_agent_panel_errors_and_retry(d: Dashboard):
    d.overrides["/api/agent/approvals"] = (500, {"error": "approvals unavailable"})
    d.overrides["/api/agent/memory"] = (500, {"error": "memory unavailable"})
    d.allow_http.add(500)
    d.allow_console.append(
        re.compile(r"approvals unavailable|memory unavailable|Failed to load resource")
    )
    page = agent_login(d)
    wait_selector(page, "#agent-approvals .agent-inline-error")
    contains(
        text(page, "#agent-approvals .agent-inline-error"),
        "Couldn't load approvals: approvals unavailable",
        "approval panel error",
    )
    wait_selector(page, "#agent-memory-list .agent-inline-error")
    contains(
        text(page, "#agent-memory-list .agent-inline-error"),
        "Couldn't load memories: memory unavailable",
        "memory panel error",
    )
    eq(text(page, "#agent-state-text").lower(), "live", "header stays live when one panel fails")
    eq(count(page, "#agent-messages .agent-msg"), 2, "chat still renders while other panels fail")
    eq(count(page, ".approval-card"), 0, "no approval card during load error")

    d.overrides.pop("/api/agent/approvals")
    page.locator("#agent-approvals [data-agent-retry]").click()
    wait_count(page, ".approval-card", 1)
    eq(count(page, "#agent-approvals .agent-inline-error"), 0, "approval error clears after retry")
    eq(page.locator("#agent-memory-list .agent-inline-error").is_visible(), True, "memory still shows its error")
