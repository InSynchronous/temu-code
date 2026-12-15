---
name: Dispatch
description: Agent harness shell with a quiet dark-tool workspace and a separate DM console
direction: dark tool
colors:
  canvas: "#0e0f11"
  panel: "#121316"
  panel-2: "#181a1e"
  panel-3: "#1f2227"
  line: "#22252a"
  line-strong: "#343940"
  text: "#e6e7e9"
  muted: "#a1a5ad"
  faint: "#8d929b"
  signal: "#7fc9a3"
  signal-strong: "#97d9b6"
  signal-ink: "#07130d"
  warn: "#d8a25e"
  danger: "#e88088"
  info: "#8eb2df"
  light-canvas: "#f5f5f2"
  light-panel: "#fbfbf9"
  light-panel-2: "#edf0eb"
  light-text: "#181a17"
  light-muted: "#555b54"
  light-faint: "#60665f"
  light-signal: "#1d6b4e"
typography:
  sans: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
  mono: "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
  body: "14px / 1.5"
  labels: "11–12px sans; mono only for timestamps, paths, code, and counts"
  messages: "14px / 1.55"
radii:
  inner: "4px"
  control: "6px"
  panel: "8px"
spacing: [4, 8, 12, 16, 24, 32]
layout:
  sidebar: "236px"
  inspector: "300px"
  chat-measure: "760px"
  desktop-breakpoint: "900px sidebar drawer, 1240px inspector drawer"
---

# dispatch agent harness design

The agent harness at `/` is a chat-first workspace for running Dispatch all day. The DM console stays at `/harness.html` with its own styles.

## Reference synthesis

- **OpenCode / Cursor:** editor-like calm. Content leads, chrome recedes; one icon grid, hairline separators, mono only where the data is technical, keyboard paths are visible.
- **Herdr:** states must read in one glance from the rail (working, blocked, done, idle). The sidebar is a compact agent roster, not a metrics board.
- **Claude:** one readable conversation column, quiet composer, flat messages, no nested card soup. Generous measure and spacing do the hierarchy work.
- **T3 Code:** low chrome, chat-first layout, restrained tool controls, predictable shell.

The previous build failed by taking every feature and giving it a bordered card, an uppercase eyebrow, a badge, a glow, and an accent colour at once. This pass strips decoration until the conversation and the pending decision are the loudest things on screen.

## Frame

- Direction: dark tool. System sans for prose and controls; mono for timestamps, paths, code, and tabular counts. Graphite surfaces, one muted green signal accent, amber only for approvals, red only for errors/destructive actions. Light mode is a separate warm-chalk token set, not an inversion.
- Who: Ahsan on the Mac, plus phone over LAN. Standard density with compact rows.
- One job per view: chat and run state in `chat`; exact payload decisions in `approvals`; prompt/transcript/audit in `runs`; worktree diffs and merge/cancel in `jobs`; servers and tool permissions in `tools`; durable facts in `memory`; reminders and routines in `automations`.
- The top bar owns only session identity, agent state, approvals shortcut, Stop all, and inspector toggle.

## Surfaces

- `body` is fixed viewport height; only panes scroll. Sidebar is 236px, main column flexes, inspector is 300px on wide screens and an overlay drawer under 1240px. Under 900px the sidebar is a slide-over.
- Chat is a centered 760px column. Agent messages are flat text with a small monogram; owner messages are modest right-aligned blocks. Tool activity is a quiet single-line log with details tucked behind a disclosure. Job and approval blocks are compact, low-radius surfaces with a single hairline or status rule.
- The composer is one quiet bordered surface at the bottom: auto-growing textarea, tiny model/keys hint, attach, Stop all when active, and one green Send action.
- Panel views use flat rows separated by hairlines instead of a wall of cards. Split views keep a narrow list rail and a detail pane.
- The inspector is a flat rail of hairline-separated sections: agent facts, Discord presence (first six only), queue counts, current session, recent runs, projects, and skills. No nested boxes.

## States

- Every data view has loading skeletons, one-sentence empty states with a next step, inline or banner errors with retry, and a full-data state. Buttons expose hover, focus, disabled, and pending labels.
- Contrast is AA (4.5:1) in dark and light themes. Focus rings are 2px with 2px offset. Motion is limited to short fades/slides that collapse under `prefers-reduced-motion`.
- Native `<dialog>` elements back the command palette, rename, MCP add, confirmations, and shortcuts. Keyboard: `Ctrl/Cmd+K`, `/`, `N`, `?`, `Esc`, Enter sends, Shift+Enter newlines.
- Token gate: full-screen connect card, token stays in localStorage, 401 clears storage and returns to the card. Layout has no token in HTML or logs.

## Functionality notes

- Chat merges `messages`, run-scoped `events`, pending `approvals`, and `jobs` into one timeline. Markdown is rendered safely; code blocks have copy buttons; job cards navigate directly to the diff.
- Jobs re-validate diffs and branch tips on merge. Owner merge requires a confirmation dialog. Cancel and merge update without leaving the view.
- Inspector tabs: Context (agent state, counts, current session, recent runs, projects, skills), Approvals, and Events.
- Command palette combines actions and sessions. Drafts persist per session in localStorage. Session actions call `/api/agent/conversations`.
