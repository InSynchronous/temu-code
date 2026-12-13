---
name: Dispatch
description: Local triage console for the Discord DM harness
colors:
  paper: "#f7f4ed"
  paper-raised: "#fffdf8"
  ink: "#1d1c19"
  muted: "#6f6a60"
  rust: "#b5431f"
  rust-dark: "#983516"
  rust-wash: "#fbeee8"
  line: "#ddd5c6"
  line-strong: "#c9bfad"
  wash: "#efe9dd"
  wash-strong: "#e7dfd0"
  green: "#2f6b4f"
typography:
  display:
    fontFamily: "Georgia, 'Times New Roman', Times, serif"
    fontSize: "21px"
    fontWeight: 400
    lineHeight: 1
    letterSpacing: "-0.015em"
  title:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 600
    lineHeight: 1.3
  body:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
  message:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.45
  nav:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.25
  body-small:
    fontFamily: "system-ui, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.45
  label:
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace"
    fontSize: "11px"
    fontWeight: 400
    lineHeight: 1.4
    letterSpacing: "0.08em"
rounded:
  sm: "2px"
  xs: "3px"
  md: "4px"
  lg: "6px"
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
    rounded: "{rounded.md}"
    padding: "0 12px"
    height: "30px"
  button-hover:
    backgroundColor: "{colors.wash}"
  button-pressed:
    backgroundColor: "{colors.rust}"
    textColor: "{colors.paper}"
    rounded: "{rounded.md}"
  filter:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.md}"
    padding: "0 10px"
    height: "27px"
  filter-active:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    rounded: "{rounded.md}"
  chip:
    backgroundColor: "transparent"
    textColor: "{colors.muted}"
    rounded: "{rounded.sm}"
    padding: "1px 5px"
---

# Design System: Dispatch

## Overview

**Creative North Star: "The Dispatch Logbook"**

Dispatch is a working log, not a dashboard. It inherits the warm paper and rust
ink of the practice UI, then removes the playfulness: hairlines instead of
cards, a running log instead of panels, and one stamp of rust where something
needs a human. The page should read like a desk someone actually uses, with the
current state always visible and the history underneath it.

The interface is deliberately quiet because the content is not. Messages,
model reasons, and replies are set in the same voice as the labels, separated
by rules rather than containers. Depth comes from paper tones and one-pixel
lines. Nothing floats.

The paper ground is inherited from `eval/practice/`, where it was already the
committed material. It is not a neutral default chosen here; the dashboard
would lose its family resemblance if it switched grounds.

**Key Characteristics:**

- Warm paper ground, ink text, one rust accent.
- Hairline rules and tonal washes, no shadows.
- Georgia for the wordmark, the system sans for everything else, mono for
  time, status, and identifiers.
- A single vertical reading column under a fixed status bar.
- Needs you first, then one thread row per person, compact lane goals, and a
  collapsed decision log.

## Colors

A restrained palette: warm neutrals, one rust accent, one green state color.

### Primary

- **Dispatch Rust** (#b5431f): held messages, skipped stamps, the active pause
  state, and focus rings. It never decorates a neutral surface.
- **Deep Rust** (#983516): hover on a pressed rust control only.

### Neutral

- **Paper** (#f7f4ed): page ground.
- **Raised Paper** (#fffdf8): slip and input surfaces that need to sit above
  the ground.
- **Ink** (#1d1c19): body text, rules that carry structure, the active filter.
- **Muted Ink** (#6f6a60): reasons, timestamps, counts, secondary labels.
- **Hairline** (#ddd5c6): row dividers and the day rule.
- **Strong Hairline** (#c9bfad): the status bar, section rules, input borders.
- **Wash** (#efe9dd): hover ground and the log tail.
- **Strong Wash** (#e7dfd0): selected lane.
- **Rust Wash** (#fbeee8): the held row in the full log.

### Secondary

- **Sent Green** (#2f6b4f): the replied chip and the live mark only.

### Named Rules

**The One Stamp Rule.** Rust appears only where a human decision or a stopped
state is being marked. If a surface has two rust marks competing for the same
attention, one is wrong.

**The Hairline Rule.** Structure is drawn with one-pixel lines and paper tones.
No element casts a shadow.

### Dark Theme

The toggle switches `data-theme="dark"` on the document. The system preference
sets the first paint; an explicit toggle wins and is stored in localStorage.
Dark is monochrome first: near-black greys, warm-white ink, and the same two
state marks.

- **Night Paper** (#0d0e0f): page ground.
- **Night Raised** (#151617): slips and inputs.
- **Night Ink** (#ecebe7): text.
- **Night Muted** (#a29d93): reasons, times, counts.
- **Night Rule** (#242527) and **Night Rule Strong** (#3f4043): dividers and
  control borders.
- **Night Wash** (#17181a) and **Night Wash Strong** (#212225): hover and the
  selected lane.
- **Night Rust** (#e07a52): held marks, pause, focus rings.
- **Night Green** (#7fc4a2): sent marks and the live square.

**The Monochrome Rule.** The dark theme uses no hue beyond the rust and green
state marks. Surfaces are grey; color only reports state.

## Typography

**Display Font:** Georgia (with Times New Roman, serif)
**Body Font:** system UI sans (with Helvetica, Arial, sans-serif)
**Label/Mono Font:** system mono (SF Mono, Menlo, Consolas)

**Character:** A single serif wordmark against workhorse UI type. The serif is a
signature, not a display voice; it never appears in a label, button, or row.
Mono is reserved for data that benefits from fixed columns: times, counts,
status, IDs.

### Hierarchy

- **Display** (400, 21px, 1.0, -0.015em): the wordmark only.
- **Title** (600, 15px, 1.3): section headings, thread names, message text
  weight shifts.
- **Body** (400, 15px, 1.5): message text and page copy. Feed rows cap near
  72ch; the page container caps at 1180px.
- **Message** (400, 14px, 1.45): the text of a DM inside the log.
- **Nav** (400, 13px, 1.25): lane names in the rail.
- **Body Small** (400, 12px, 1.45): model reasons, skip explanations, footer
  notes.
- **Label** (400, 11px, 1.4, 0.08em uppercase): status, chips, lane names,
  timestamps, and the log summary.

### Named Rules

**The Two-Voice Rule.** Georgia speaks once per page, in the wordmark. Every
other word is set in the system sans or the data mono.

## Layout

A 56px sticky status bar spans the page. Under it, a 1180px container holds a
200px lane rail and a flexible logbook with a 40px gap. The logbook opens with
the open AI threads, then all threads, then the feed with its filter row and a
single-column log.

Spacing follows a 4px base: 4, 8, 12, 16, 24, 40. Rows use 12px vertical
padding and a hairline divider. Section gaps are 28 to 40px; tight groups stay
under 12px.

At 960px the rail becomes a wrapping strip of lane buttons above the log. At
720px the status bar wraps to two lines, the filter row becomes full width, and
feed rows stack time above text. The page scrolls as one column below 960px.

## Elevation & Depth

There are no shadows. Depth is tonal: the page sits on Paper, raised slips and
inputs use Raised Paper, hover uses Wash, and held content uses Rust Wash. Crisp
one-pixel rules do the work shadows would do elsewhere. This is a flat system
by intent, not an unfinished one.

## Shapes

Corners are nearly square: 2px for status chips and stamps, 4px for buttons,
inputs, slips, and the filter buttons. Borders are always 1px. The only
recurring geometry is the 6px square lane marker and the 7px square state mark;
there are no circles, pills, or rounded cards.

## Components

### Buttons

- **Shape:** 30px tall, 4px radius, 1px Ink border, transparent ground.
- **Primary:** Ink border, Ink text; padding 0 12px.
- **Hover / Focus:** Wash ground on hover; a 2px rust focus ring offset 2px.
- **Pressed:** `aria-pressed="true"` fills with Rust and switches text to Paper.
  Used for pause/resume and the lane filters.

### Theme Toggle

A 30px text button in the status bar reads `dark` in the light theme and
`light` in the dark theme. It stores the choice in localStorage and falls back
to the system preference when nothing is stored. The label is the theme it
switches to, not the current one.

### Chips and Stamps

- **Style:** 1px border in the state color, 2px radius, 11px mono uppercase,
  0.05em tracking, 1px 5px padding.
- **States:** green for replied, rust for held and send failed, muted for
  skipped, logged, and pending. A chip is a verdict, never a button.

### Lanes

- **Style:** full-width text button, 13px, 6px square marker, count in mono on
  the right.
- **States:** hover Wash; selected Strong Wash with a Rust marker and 600
  weight. On mobile the list wraps into bordered chips.

### Inputs

- **Style:** 29px tall, 1px Strong Hairline border, 4px radius, Raised Paper
  ground, 12px text.
- **Focus:** rust border plus the global 2px focus ring.
- **Placeholder:** Muted Ink.

### Conversation Header

Sticky under the status bar at `top: var(--bar-h)`. A back button, the thread
name and time range, then the per-episode controls. `let AI take over` appears
only on a current, human-controlled episode. `stop thread` becomes
`resume thread` and appears only on a current AI-controlled episode. Older
episodes and group threads are read-only. The header stays visible while the
conversation scrolls.

### Proactive Opener

A `Lane goals` panel sits above the thread list, one row per lane: name,
message count, a single-line goal input, `set goal`, and `clear`. The intro
gives the register: `convince him to come over today at 5`. The goal is stored
per lane, not per episode. A conversation shows it as a read-only `goal:
<text>` line under the title; clicking it returns to the lane row and focuses
the input.

Setting a goal drafts immediately and replaces the line with a bordered draft
card: the plan in 11px mono, the message in 14px body, then `send opener` and a
quiet `discard`. Sending queues the opener for the harness; it does not send
from the page. A queued draft shows `queued` disabled until the harness sends
it. Groups, stopped conversations, and history do not show the form.

An active goal row carries `draft now` beside `clear` and `done`. It forces a
new opener draft even when the thread is not quiet yet; the draft still needs
`queue DM` before anything sends. A completed goal is cleared. The lane row
returns to `set`, the banner disappears, and the conversation goal line is
removed. The audit keeps the `done_reason`; the UI does not.

`Lane settings` is a tab next to `Board`. It is an editorial settings surface:
a serif page title, a lane profile card, and tagged fields for traits,
interests, and keywords. `Lane onboarding` opens a thread picker and creates a
lane, then scans the conversation into a profile. The scan is a thin animated
rust line. The scan returns 2 to 4 questions, each with an answer field that is
folded into notes on save. A new lane appears in the rail with its switch off,
so onboarding never starts replies.

The conversation header names the lane state. When the AI is off for a lane it
says so; when the last message is older than the 15-minute reply window it says
`last message too old for auto-reply`. That line exists because the most common
"why did nothing happen" is one of those two states.

An active goal form carries a second line for persistent advice. Saved advice
appears as small chips with an `×`; the planner receives every chip on the next
draft. The opener draft card has its own advice field and `regenerate`, which
rewrites the same draft and bumps its revision without sending.

When a lane is on but the thread is not explicitly taken over, the header shows
`take over thread` beside `pause AI here`. Takeover is the override for the
direct-reply, hands-off, and question guards, and it forces one reply to the
newest incoming message. A paused thread shows `resume & reply` instead.

The Board opens with a one-line Automation strip: live or paused, lanes armed,
active goals, hyper state, and a bulk `clear thread pauses` action. The strip is
read-only when there is nothing to clear; the topbar pause is the only harness
control. Lanes are described as armed, not on, so a global pause cannot be
mistaken for an active sender. Thread rows say `held` while the harness is
paused and `paused` when that thread was stopped by a human message.

A thread uses a sticky sub-header. Back, name, state, and the one primary action
stay visible while the messages scroll. On mobile the lane rail is hidden in a
thread, so the reading column gets the full width.

The conversation header has a Hyper bar. `start hyper` opens four fields, turns, minutes, nudge delay, and max nudges, and the bar then shows `3/24 turns · 18m left · 1/6 nudges`. The thread row
carries a small `hyper` badge. Starting another session stops the first. A human
message, pause, closer, lane off, or limit ends it. `stop hyper` is always one
click.

`Personas` is the third tab. It leads with a bordered Active Voice card, then a
two-column layout: a narrow voice list and a profile. Each clone shows its
sample count, source, and an `active` badge. A clone profile carries the same
tagged fields as a lane, plus measurement chips (median words, lowercase rate,
question rate, emoji rate) and a column of verbatim messages. Ahsan's profile
is read-only and points at `eval/style/chat.md`.

Picking a voice in the list only opens its profile. The hint under the Active
Voice card says so, and `make active` is the only switch.

`Clone onboarding` is a three-step form. Step one picks a Discord export, a
live thread, or pasted lines, and names the persona. The scan prints the
measurement chips and a rust scanline, then drafts the voice card. Step two
edits the card, tone, avoid, traits, interests, and keywords next to the real
messages. Step three sends a test line, shows the clone's reply in a rust-edged
block, and saves with an optional `make this the active voice` switch. This is
the only place a voice changes. The header pill always names the active voice
and opens this tab.

The thread list shows one row per lane, not one row per episode. Threads with
no message in 72 hours collapse behind `show old threads`. The Dispatch
wordmark is a button that returns to all lanes and clears filters.

### Log Entry

A two-column row: 58px mono time, then thread, message, reason, and verdict.
Held rows carry a Rust Wash ground and a rust chip. Skipped rows hide the model
reason because the skip reason already explains the outcome. Nothing is a card;
rows are separated by a 1px Hairline.

### Open Threads

The first section lists current conversation episodes the AI is in: takeover
enabled, or a reply in the last 30 minutes, and not stopped. Each row is one
episode, split from the channel after 90 minutes of silence. Rows reuse the
thread row: a 6px state square, the thread name, a state label, the last
message, and a mono count and time range. Clicking one opens the conversation.
The full episode list follows below.

### Log Drawer

A `<details>` block at the foot. Summary is 11px mono uppercase; the tail is
11.5px mono on Wash with a 1px Hairline, capped at 320px and scrollable.

## Do's and Don'ts

### Do:

- **Do** keep rust to one mark per surface; the held row and the paused state
  are the loudest things on the page.
- **Do** show the reason under every decision, in 12px Muted Ink.
- **Do** keep the feed newest-first with day rules and 24-hour local times.
- **Do** use the same 4px radius and 1px border on every control.
- **Do** leave the page still: only hover, focus, and the pause state change.
- **Do** keep the dark theme monochrome, with rust and green reporting state
  only.

### Don't:

- **Don't** add shadows, gradients, glass, or cards.
- **Don't** introduce a second accent color; green is a state, not a theme.
- **Don't** set a label, button, or table value in Georgia.
- **Don't** auto-refresh the feed while the reader is scrolled down; surface a
  "new activity" button instead.
- **Don't** make a skip look as urgent as a held message.
- **Don't** add a second accent hue in dark mode.
