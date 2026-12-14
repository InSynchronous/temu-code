---
name: Dispatch
description: Local DM console for the Discord harness
colors:
  bg: "#0f1013"
  surface: "#17191f"
  surface-2: "#1d2027"
  surface-3: "#262a33"
  ink: "#edeef2"
  muted: "#9aa0ac"
  faint: "#858b98"
  line: "#292d36"
  line-strong: "#3a3f4b"
  accent: "#7d95ff"
  accent-ink: "#0b0d14"
  green: "#5fd6a4"
  amber: "#ffb454"
  red: "#ff7a88"
  light-bg: "#f3f3ef"
  light-surface: "#ffffff"
  light-ink: "#15161a"
  light-muted: "#5f6470"
  light-accent: "#2f4fd8"
typography:
  display:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.035em"
  title:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "16px"
    fontWeight: 650
    lineHeight: 1.3
  body:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  message:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "13.5px"
    fontWeight: 400
    lineHeight: 1.45
  data:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "10px"
    fontWeight: 400
    lineHeight: 1.4
rounded:
  chip: "999px"
  control: "8px"
  card: "10px"
  panel: "14px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  xxl: "40px"
components:
  button:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "0 11px"
    height: "30px"
  button-hover:
    backgroundColor: "{colors.surface-2}"
  lane-chip:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.muted}"
    rounded: "{rounded.chip}"
    padding: "0 10px"
    height: "28px"
  lane-chip-active:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.bg}"
  card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.card}"
    padding: "11px 12px"
---

# Design System: Dispatch

## Overview

Dispatch is a DM client with a mission board. The person using it checks who needs a human, opens one thread, sees what the AI is doing, and closes it. The interface should feel like a tool left open in a second monitor, not a page that explains itself.

The default surface is dark charcoal. The conversation is the brightest part of the screen; the inbox is a list of people with avatars; goals are a row of small slots above or below the inbox depending on width. There is no left sidebar and no page-level right rail. Settings are separate views that reuse the same lane strip.

**Key characteristics:**

- Dark by default, with a real light theme.
- System sans everywhere. Mono only for times, counts, and IDs.
- One accent blue, plus green for live, amber for needs, red for stopped.
- People are identified by initials in muted color circles.
- Thread view fills the viewport and scrolls inside the message pane.
- No shadows, no gradients, no glass.

## Colors

### Dark

- **Ground** (#0f1013): the page.
- **Surface** (#17191f): cards, lists, inputs.
- **Surface 2** (#1d2027): hover and friend bubbles.
- **Surface 3** (#262a33): selected tabs and your own messages.
- **Ink** (#edeef2): text.
- **Muted** (#9aa0ac): previews, metadata.
- **Faint** (#858b98): timestamps, counts.
- **Rule** (#292d36) and **Strong Rule** (#3a3f4b): borders.
- **Accent** (#7d95ff): links, selected lane, AI bubbles, active goal.
- **Green** (#5fd6a4): live and armed.
- **Amber** (#ffb454): a message that needs a human.
- **Red** (#ff7a88): paused or failed.

### Light

Ground `#f3f3ef`, surface `#ffffff`, surface 2 `#ecece7`, surface 3 `#e1e1da`, ink `#15161a`, muted `#5f6470`, accent `#2f4fd8`, green `#0a7a55`, amber `#8a4b00`, red `#b3263a`. The light theme is a real token set, not a filter.

### Named Rules

**The One Signal Rule.** Blue is for the active control or the AI. Green is for live state. Amber is for a human decision. Red is for a stop. A row or card carries one signal color; the top bar may show live green and a red stop control at the same time.

**The No Costume Rule.** There are no gradients, glows, glass panels, or decorative grids. The only animation is a 1px scan line while a lane or voice is being read.

## Typography

**Family:** system UI sans for every heading, label, button, and message. System mono for timestamps, counts, and IDs.

**Scale:**

- Page title: 24px, 700, -0.035em.
- Section title: 16px, 650.
- Thread title: 16px, 650.
- Body and message: 13.5 to 14px, 1.45.
- Small: 11 to 12px.
- Data: 9 to 10px mono.

**The Data Rule.** Mono is not a label font. It appears where the column matters: times, counts, session numbers. Status tags use 9px sans with a tinted background, not tracked uppercase mono.

## Layout

A 52px sticky bar holds the brand, live state, send mode, voice, theme, and pause. The content is a single 1200px column with 20px gutters. The 46px lane strip appears on the Inbox only; it filters threads and the message log, never goals, needs, or voices. Lanes and Voices are global views, so the strip is hidden there.

The inbox is ordered by attention: `Needs you` first when present, then `Goals`, then `Threads`, then `Message log`. Goals are a global lane grid, not a filtered list. Below 1000px, Threads moves ahead of Goals so the inbox is not pushed below the fold.

Goals use a 3-column grid on wide screens and 2 columns below 1000px. Threads are a single bordered list. Each row is 56px: avatar and status dot, name and preview, age.

The thread view takes the full viewport under the top bar. The lane strip and footer disappear. The header and thread controls are fixed; only the message pane scrolls. On mobile the header actions take a second row and the message pane gets the rest.

## Elevation and Depth

There are no shadows. Depth comes from the surface steps: ground, surface, surface 2, surface 3. A 1px rule is used where two surfaces meet. The conversation has no card around it; it is the page.

## Shapes

Lane chips and the voice pill are full pills. Buttons and inputs use 8px. Goal cards and list containers use 10px. Settings panels use 14px. Avatars are circles because they identify a person, not a control. The state dot is a 10px circle with a 2px surface ring.

## Components

### Top Bar

Brand mark and `Dispatch` on the left. Right: live dot and `LIVE`, last poll, send mode, active voice, theme toggle, pause. On mobile the poll, platform, and voice readouts are hidden; live, theme, and pause remain.

### Lane Strip

A horizontal row of pills on the Inbox only: lane name, count, and a dot that reports armed state. The selected lane inverts to ink. The row scrolls, never wraps. `All lanes` clears the filter. The arm switches live in the Lanes view, not in the strip.

### Inbox

`Needs you` is an amber-bordered row with a person, their message, age, and `done`. `Goals` is a global grid of compact lane slots; a slot with a goal becomes a card with the goal text and run state (`SET`, `IDLE`, `QUEUED`, `HELD`, `RUNNING`, `DONE`, `OFF`). Clicking a slot opens one full-width editor below the grid, so the grid never leaves two empty columns beside a form. `Threads` is one row per conversation with an avatar, status dot, name, state tags, preview, and age.

### Conversation

Header: back, 38px avatar, name, message count and time range, run state, then the one primary action (`resume + reply`, `pause AI`, or `AI take over`). The goal line sits under the meta and opens the goal form.

Messages are bubbles. Friend messages are left, surface 2, with the author and time above. Your messages are right, surface 3. AI messages are right, accent-tinted, with an `AI` tag. Skipped notes are hidden until hover on desktop and hidden on touch; held and failed notes always show. Images cap at 300px, or 240px on a phone.

The hyper bar is a compact pill, not a full-width card. The proactive opener card has a 3px accent edge and shows the plan, step, opener, and actions. The message pane scrolls; the header and controls do not.

### Settings

Lanes and Voices are global full views, not filtered by the inbox lane strip. Lanes has its own lane picker next to `Add a lane`; the arm switch lives there. Voices is the same global voice list and detail panel. Content caps at 1100px. Cards use surface, 1px rule, 14px radius. Inputs are dark wells with 8px radius; on mobile the voice list becomes two columns of bordered rows.

### Message Log

A collapsed `<details>` at the bottom of the inbox. Summary is `Message log` and the count. The body has All, Important, Replied, Skipped filters and a search field. Rows are 54px time column plus message, reason, and verdict. Held rows get an amber edge.

## Do's and Don'ts

### Do

- Keep the conversation the brightest, most spacious part of the screen.
- Use an avatar whenever a person is the subject.
- Keep the lane strip to one row and let it scroll.
- Hide skip notes in the chat; keep them in the message log.
- Keep the thread header under 110px on a phone.
- Use the accent for one active thing per surface.

### Don't

- Add a left sidebar, a right rail, or a marketing hero.
- Use serif faces, tracked uppercase eyebrows, or mono labels.
- Put a shadow, gradient, or glass panel on a card.
- Show the same empty goal card six times at full height.
- Put a full goal form inside one grid cell and leave two cells blank beside it.
- Repeat `paused` in a tag and a sentence in the same row.
- Let a chat message run wider than 640px.
