---
name: Dispatch
description: Local control surface for the Discord DM harness
colors:
  paper: "#edf0ea"
  paper-raised: "#f8f9f5"
  ink: "#141815"
  muted: "#5f665d"
  rust: "#bd3d29"
  rust-dark: "#a63221"
  rust-wash: "#f7e7e2"
  line: "#d2d7ce"
  line-strong: "#b6bdb2"
  wash: "#e4e8e0"
  wash-strong: "#d8ded4"
  green: "#22734c"
  green-wash: "#e4f0e9"
  console: "#141815"
  console-ink: "#f1f4ee"
  console-muted: "#a3aaa0"
  console-line: "#333b34"
  console-live: "#6fd39d"
  console-warn: "#ff8a66"
typography:
  display:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "20px"
    fontWeight: 700
    lineHeight: 1
    letterSpacing: "-0.035em"
  title:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "18px"
    fontWeight: 650
    lineHeight: 1.3
  page-title:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "24px"
    fontWeight: 650
    lineHeight: 1.2
    letterSpacing: "-0.03em"
  body:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  message:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.45
  nav:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "12px"
    fontWeight: 500
    lineHeight: 1.25
  label:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "10px"
    fontWeight: 600
    lineHeight: 1.4
  data:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "10px"
    fontWeight: 400
    lineHeight: 1.4
rounded:
  tag: "2px"
  lane: "3px"
  control: "4px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  xxl: "40px"
components:
  button:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "30px"
  button-hover:
    backgroundColor: "{colors.wash}"
  button-pressed:
    backgroundColor: "{colors.rust}"
    textColor: "{colors.paper}"
    rounded: "{rounded.control}"
  chip:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.tag}"
    padding: "1px 4px"
---

# Design System: Dispatch

## Overview

Dispatch is the board you leave open while the harness runs. It answers four things without a click: whether the poll is live, which lanes are armed, which threads stopped because a human touched them, and what the AI is about to send. Everything below that is history.

The direction is a control room, not a logbook. A near-black bar carries the live state and the pause switch. The surface under it is cool paper, with one rust accent for human intervention and green for machine state. There is no serif, no cream ground, no tracked uppercase eyebrow on every block. Type is the system sans; mono is reserved for times, counts, and IDs.

**Key characteristics:**

- Dark chrome, light work surface.
- Rust marks the thing a human has to look at. Green reports live state and AI activity.
- Structure comes from 1px rules and tonal washes. Nothing floats and nothing casts a shadow.
- Dense thread rows, one right rail for goals, no hero and no marketing section.
- A phone gets the same board: a horizontal lane strip, one-line thread rows, a 96px conversation header.

## Colors

### Light

- **Paper** (#edf0ea): page ground.
- **Raised Paper** (#f8f9f5): inputs and bubbles.
- **Ink** (#141815): body text and structural rules.
- **Muted** (#5f665d): times, counts, previews, reasons.
- **Rust** (#bd3d29): paused threads, held messages, goals, the active tab underline, and the pause switch.
- **Rust Dark** (#a63221): hover on a rust control.
- **Rust Wash** (#f7e7e2): held rows and a stopped thread.
- **Rule** (#d2d7ce) and **Rule Strong** (#b6bdb2): dividers and input borders.
- **Wash** (#e4e8e0): hover.
- **Wash Strong** (#d8ded4): the selected lane.
- **Green** (#22734c): live, AI-controlled, sent.

### Dark

Paper `#0d0f0d`, raised `#151815`, ink `#edf0e9`, muted `#9ba298`, rust `#e3755c`, rule `#242a24`, strong rule `#3b423b`. The top bar goes to `#070907`; live green is `#6fd39d`.

### Console

The bar is the only large dark block: ground `#141815`, text `#f1f4ee`, muted `#a3aaa0`, rules `#333b34`. A dark bar in the light theme is deliberate; it separates the controls from the board and keeps the eye on the pause state.

### Named Rules

**The One Rust Rule.** Rust appears where a human decision or a stopped state is being marked. A row never carries two competing rust marks.

**The Hairline Rule.** Structure is drawn with one-pixel lines and paper tones. No element casts a shadow.

**The Console Rule.** Only the status bar and explicit console surfaces are dark in the light theme. Content never turns into a dark card.

## Typography

**Display:** system sans, 20px, 700, -0.035em. The wordmark only.
**Page titles:** 24px, 650, -0.03em.
**Thread titles:** 18px, 650.
**Body:** 14px, 1.45.
**Messages:** 13px.
**Labels:** 10px, 600, sentence case.
**Data:** system mono, 10 to 11px.

The old serif signature is gone. The wordmark is set in the same family as the interface, just heavier and tighter, because the header is a tool strip rather than a masthead. Labels are sentence case: `Lanes`, `Threads`, `Goals`, `Voice`, `Turn`, `Minutes`. There is no uppercase tracking except inside a status tag.

**The Data Rule.** Mono is for fixed-column data: times, counts, session IDs, and state tags. It is not a costume for headings, buttons, or section labels.

## Layout

A 54px sticky bar spans the page. Under it, a 1180px container holds a 200px lane rail and a flexible board with a 40px gap. At 1200px and up the board adds a 320px goals rail, sticky under the bar.

Thread rows are a three-column grid: a 6px state square, a flexible text block, and a right-aligned age. The text block carries the name, optional lane label, state tag, goal tag, and one line of the last message. Rows are 10 to 11px tall vertically and separated by hairlines.

At 960px the lane rail becomes a horizontal strip above the board. At 720px the strip is one 34px row of chips with the lane note and `add a lane` link hidden, the bar drops the poll and voice readouts, and thread rows keep the same three columns. The conversation header is 97px tall on a phone: back and title on the first row, actions on the second.

Spacing uses a 4px base: 4, 8, 12, 16, 24, 40. Section gaps run 24 to 40px. Inputs and buttons are 30px tall on desktop and at least 38px on touch.

## Elevation and Depth

No shadows, no gradients, no blur. Depth is tonal and structural: Raised Paper for an input, Wash for hover, Rust Wash for a held row. The dark bar sits above the page because it is chrome, not because it floats.

## Shapes

Corners are close to square. Tags use 2px, lane chips 3px, buttons and inputs 4px. Borders are always 1px. The recurring geometry is the 6px square lane marker and the 6px square state mark. There are no circles and no pills.

## Components

### Status Bar

54px tall, dark ground, sticky. Left: `Dispatch` and `DM harness`, with the wordmark acting as the home button. Right: a live square and `LIVE` or `PAUSED`, last poll, platform, send mode, `voice: Ahsan`, `dark`/`light`, and `pause`. The pause button fills rust when the harness is stopped.

On mobile the poll and voice pill are hidden. The theme and pause buttons stay visible at 36px.

### Lanes

A 200px rail. Each lane is a full-width row with a 6px marker, name, count, and an `ARM`/`OFF` switch. The selected lane gets a strong wash, a rust marker, and 600 weight. `Armed for ...` sits below the list and says which lanes can reply. `add a lane` opens Lane settings.

On mobile the rows become 34px chips in a horizontal scroller. The armed note disappears; the switches are hidden, because arming a lane is a settings action, not a board action.

### Threads

One row per conversation. The state square is green for AI, rust for paused, and grey for idle. The name is followed by the lane label and a `PAUSED`, `AI`, or `GOAL` tag. The preview is one truncated line. Age is right-aligned and tabular.

`clear N pauses` appears in the panel head when any thread is paused. It asks for confirmation and clears all thread pauses, not the global pause.

### Goals

A 320px right rail on wide screens. The row status is the goal's run state: `SET`, `IDLE`, `QUEUED`, `HELD`, `RUNNING`, `DONE`, or `OFF`. `IDLE` means the goal exists but has no opener. `HELD` means the opener is queued behind the 60-minute quiet window. A goal form opens inline, with `start goal` or `save goal`, `new opener`, `clear`, `done`, and `open`.

`start goal` writes a three-step plan and a short opener, then queues the opener in the same request. The harness sends it when the thread has been quiet for 60 minutes, unless the card's `send now` sets `force_send`. A queued opener is cancelled if the goal is cleared, the thread stops, the plan expires, the conversation moves, or a newer goal replaces it.

A goal steers replies from the moment it is set, with or without a sent opener. Editing a goal drops the previous plan; only a sent opener for the same goal text and newer than the goal update is used. After the last step the plan is marked exhausted and the goal keeps steering instead of going silent. A refusal clears it before generation. A call clears it only when the goal asks for a call and the call is newer than both the poll cursor and the goal. Otherwise the goal stays until `done` or `clear`.

Sending an opener starts a hyper session by default (`HARNESS_GOAL_HYPER=1`). The bar shows turns, minutes left, and nudges; `stop hyper` ends it.

### Conversation Header

Sticky under the status bar. Back, thread name, message count, date range, and the current goal. Actions are `AI take over` when a human owns the episode, `force takeover` for one forced reply, and `pause AI` or `resume & reply`. On mobile the actions move to a second row and the back button is 34px.

### Hyper Bar

`start hyper` reveals turns, minutes, nudge delay, and max nudges. A running session shows `3/24 turns · 18m left · 1/6 nudges` and `stop hyper`. Hyper sends one short line per turn, watches only that channel every 2 to 4 seconds, and stops on a human message, pause, closer, lane off, or limit.

### Proactive Card

The card shows the plan, the current step, the opener, and the run state. A queued card says `queued · sends on the next poll`, or `queued · held: thread active` when the quiet window is open, with `send now` and `cancel`. A draft, made with `new opener`, still has `queue` or `discard`. `regenerate` rewrites a draft from a one-off advice field; `remember` saves that advice to the lane. A draft says `queue starts a hyper session`.

### Voices

The `Voices` tab (URL still `view=personas`) leads with a bordered Active Voice card, then a list and a detail panel. A row shows the name, message count, and source. Picking a row only opens it; `use this voice` is the switch. Ahsan is read-only and points at `eval/style/chat.md`. Clone onboarding is a three-step form: source, profile, test line.

### Lane Settings

`Lane settings` is the second tab. A lane card holds name, aliases, tone, avoid, traits, interests, keywords, style card, and notes. `Add a lane` opens a thread picker, creates the lane with replies off, and scans the thread into a profile. The scan can return questions that fold into notes on save.

### Decisions and Harness Log

`Decisions` is a full-width `<details>` under the board. The summary carries the count and filters for All, Important, Replied, and Skipped, plus search. Held rows use Rust Wash. The footer holds `Harness log`, a monospace tail of the run loop.

## Do's and Don'ts

### Do

- Keep the bar dark and the work surface light.
- Use rust for one thing per row.
- Show the reason under a skip in 12px muted text.
- Keep thread rows to one preview line and a right-aligned age.
- Use the same 4px radius and 1px border on controls.
- Keep the phone header under 100px.

### Don't

- Add shadows, gradients, glass, or card grids.
- Set a heading in a serif face.
- Use uppercase tracking outside a state tag.
- Add a second accent hue; green reports state, not theme.
- Put a hero, marketing copy, or an onboarding tour on the board.
- Auto-refresh the feed while the reader is scrolled down; surface `new messages` instead.
- Make a skip look as urgent as a held message.
