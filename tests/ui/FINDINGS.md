# UI findings

Checked against the working tree at `dashboard/static/app.js` and
`dashboard/static/ui.css`, Chromium headless, default viewport 1280x900.
Line numbers are from the final run in this session; selectors and function
names are the stable references if the working tree moves.

## Resolved and verified

The four findings from the previous runs are fixed. Their cases no longer
carry an `xfail` marker and pass.

### 1. Thread view no longer scrolls the page

`--bar-h` is now 53px and `.bar-inner` is `calc(var(--bar-h) - 1px)`, so the
status bar border box and the shell add up to the viewport exactly.

Verified at 1280x900 on `/?thread=t-friend5`:

```js
document.documentElement.scrollHeight   // 900
window.innerHeight                      // 900
window.scrollTo(0, 400); window.scrollY // 0
```

Case: `thread view fills the viewport with no page-level scroll`

### 2. Message log lane labels are inline metadata

`dashboard/static/app.js:327` now renders `<span class="entry-thread">`, and
`dashboard/static/ui.css:953` only sets its weight. Opening the Message log
shows the label as a 33.7px block inside a 1158px row. `.entry-meta` is 16.7px
tall, one text line, and the label no longer inherits the `.thread` grid.

Case: `message log lane labels stay inline metadata`

### 3. Light theme metadata clears WCAG AA

Light `--faint` is now `#636873`. On the `#f3f3ef` ground, `#conv-meta` and
`.msg-head time` compute to **5.02:1**, up from 4.21:1. The full light
conversation sample has a 5.02:1 minimum.

Case: `light theme stays readable in the inbox and thread`

### 4. A successful thread retry clears the old error toast

`openConversation` now calls `showError("")` after the thread fetch succeeds and
before rendering (`dashboard/static/app.js:997`, next to
`state.followOpen = ...`). The previous toast is gone as soon as the retry
renders, instead of waiting for the next five-second poll.

Verified by forcing `/api/thread/t-friend5` to 500, opening Friend5, restoring the
endpoint, and clicking `try again`:

```js
document.querySelectorAll('#conv-body .msg').length // 41
document.querySelector('#error').hidden             // true
```

Case: `a successful retry clears the previous error toast`

## Verified without a known failure

The failed-load toast is outside `#board`, so it is visible while the board is
hidden. The 404 thread state, retry, scoped clear-pauses label, focus return to
the thread row on back, transcript `tabindex` plus PageDown/PageUp scrolling,
and `?kind=`/`?q=` deep links all pass. Log filters use `replaceState`, so they
update the URL but intentionally do not add browser history entries.

No open UI failure remains in this suite.

## Second audit fixes

Implemented and covered by the 59-case suite:

- Needs reads `/api/needs` instead of the filtered activity feed, so log filters
  and search leave the held queue intact.
- Message log has a Failed filter (`kind=error`) and the summary shows the
  `counts.errors` total; failed polls set the status pill to `error` with the
  last load error in its title, then clear on recovery.
- Last poll stays visible at 768px and 390px; status title/aria carries poll,
  mode, voice, and optional backend heartbeat/error fields. Cloned voice names
  appear in thread meta and AI message labels.
- Light/dark status chips, badges, lane switch, and thread state tags clear
  4.5:1; quiet links, empty goal rows, and conversation actions meet 24px
  desktop targets and larger touch targets at 390px.
- Skipped-message reasons use a keyboard/touch toggle with `aria-expanded`.
- Focus returns after persona selection and in-place actions; test/advice inputs
  are labelled; status spans are live regions; JS smooth scrolling respects
  reduced motion.
- Clone step-1 Enter no longer submits an empty save, and `/` focuses the
  message-log search when not typing.

## Agent view

Built the agent console view and verified it with the mocked agent API on
`/api/agent/*`:

- Token gate uses `dispatch-agent-token` in localStorage, sends
  `Authorization: Bearer <token>` on every agent request, clears the token and
  all agent data on 401 or logout, and never renders or logs the token.
- Chat renders owner and Dispatch bubbles with times, supports Enter and
  Shift+Enter, escapes HTML, links only http(s) URLs with safe rel/target,
  polls messages with `after=<lastId>`, and preserves scroll position away
  from the bottom.
- Approvals show tool, risk, code, summary, expiry, and collapsible JSON args;
  Approve and Deny call `/api/agent/approvals/resolve` and update the pending
  list and header status. Empty and error states stay inline.
- Header shows Dispatch identity, paused/live state, model, channels, pause
  kill switch, Stop work, and token logout; thread meta names an active cloned
  voice.
- Work lists runs, jobs with cancel, and an expandable event timeline.
- Memory, reminders, routines, and MCP servers have inline forms, pending
  labels, delete/refresh/run/toggle/cancel actions, and inline errors.
- MCP tools flatten to `mcp__server__tool` rows with risk badges and a search
  filter.
- Widths 390/768/1024/1440 stay free of horizontal overflow; controls keep
  accessible labels and target heights; new surfaces clear 4.5:1 in both
  themes.
- The routine toggle uses `POST /api/agent/routines` with the existing fields
  and flipped `enabled`, because the frozen contract has no dedicated routine
  update endpoint; the mock upserts by name.
