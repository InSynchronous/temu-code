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
