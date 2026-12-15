---
name: Dispatch
description: Agent harness shell with a compact dark-tool workspace and a separate DM console
direction: dark tool
colors:
  canvas: "#0b0c0e"
  panel: "#111317"
  panel-2: "#171a1f"
  panel-3: "#1d2128"
  line: "#24272e"
  line-strong: "#363b46"
  text: "#e7e9ec"
  muted: "#9ba2ae"
  faint: "#858d99"
  signal: "#7ee2a8"
  signal-strong: "#9ff5c4"
  signal-ink: "#06130c"
  warn: "#e8b36a"
  danger: "#ff808a"
  info: "#82b1ff"
  light-canvas: "#f3f4f0"
  light-panel: "#ffffff"
  light-panel-2: "#eceee9"
  light-text: "#161a17"
  light-muted: "#555d55"
  light-faint: "#5c645c"
  light-signal: "#0b6b49"
typography:
  sans: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
  mono: "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
  body: "14px / 1.5"
  labels: "9.5px mono, uppercase, 0.08em tracking"
  messages: "14px / 1.55"
radii:
  inner: "6px"
  control: "8px"
  panel: "12px"
spacing: [4, 8, 12, 16, 20, 24, 32]
layout:
  sidebar: "276px"
  inspector: "372px"
  chat-measure: "820px"
  desktop-breakpoint: "900px sidebar drawer, 1240px inspector drawer"
---

# dispatch agent harness design

The agent harness at `/` is a three-pane desktop app for running Dispatch all day. The original DM console stays at `/harness.html` with its own styles.

## Frame

- Direction: dark tool. System sans for reading, mono for labels, timestamps, paths, counts, kbd hints, and diff lines. Graphite surfaces, one signal green, amber for approvals, red for destructive or error states.
- Who: Ahsan on the Mac, plus phone over LAN. Density is standard to compact: 32px toolbar controls, 24px minimum list actions, 44px approval/composer actions.
- One job per view: chat and supervisor rails in `chat`; exact payload decisions in `approvals`; transcript and audit in `runs`; worktree diffs and merge/cancel in `jobs`; servers and tool permissions in `tools`; durable facts in `memory`; reminders and routines in `automations`.
- The shell header owns global state: live/paused/offline, model, pending approval shortcut, Stop all, inspector toggle, and session rename.

## Surfaces

- `body` is fixed viewport height; only panes scroll. Sidebar is 276px, main column flexes, inspector is 372px on wide screens and an overlay drawer under 1240px. Under 900px the sidebar is a slide-over drawer.
- Cards appear inside grids for repeated items: sessions, approvals, jobs, tools, memory, automations. One-pixel borders do the grouping; shadows are reserved for dialogs, drawers, and toasts.
- Timeline is the exception: a single 820px column mixing message rows, compact activity rows with collapsible payloads, inline approval cards, and job cards.
- The composer is one bordered surface at the bottom of chat with an auto-growing textarea, model chip, keyboard hint, Stop all when work is active, and Send.

## States

- Every data view has loading skeletons, a calm empty state with one concrete next step, inline or banner errors with retry, and a full-data state. Buttons expose hover, focus, disabled, and pending labels.
- Contrast is AA (4.5:1) in dark and light themes. Focus rings are 2px with 2px offset. Motion is 100-200ms and collapses under `prefers-reduced-motion`.
- Native `<dialog>` elements back the command palette, rename, MCP add, confirmations, and shortcuts. Keyboard: `Ctrl/Cmd+K`, `/`, `N`, `?`, `Esc`, Enter sends, Shift+Enter newlines.
- Token gate: full-screen connect card, token stays in localStorage, 401 clears storage and returns to the card. Layout has no token in HTML or logs.

## Functionality notes

- Chat merges `messages`, run-scoped `events`, pending `approvals`, and `jobs` into one timeline. Markdown is rendered safely; code blocks have copy buttons; job cards navigate directly to the diff.
- Jobs re-validate diffs and branch tips on merge. Owner merge requires a confirmation dialog. Cancel and merge update without leaving the view.
- Inspector tabs: Context (agent state, counts, current session, recent runs, projects, skills), Approvals, and Events.
- Command palette combines actions and sessions. Drafts persist per session in localStorage. Session actions call `/api/agent/conversations`.
