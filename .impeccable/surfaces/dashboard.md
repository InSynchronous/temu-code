---
version: 1
slug: "dashboard"
primary_target: "dashboard"
related_targets: []
---

# Dashboard

Mode: Operate. Route: the dashboard root served on port 8789.

Audience: Ahsan, on the Mac that runs the harness or on a phone on the same
network. Job: see what needs him, audit what the harness did, and pause it.

Constraints: reads `harness/harness.db` and the log files. The only write is
pause and resume. No message sending, no editing decisions. No login; the LAN
is trusted. Standard web controls, keyboard reachable, AA contrast.

Chosen composition: logbook timeline. A list of open AI threads sits above the
full thread list and the chronological feed, with a narrow lane rail carrying
per-friend counts. Status bar across the top. The memorable moment is a
conversation where the AI's messages carry an AI chip and a per-thread switch
hands the thread over or stops it.

Unresolved: whether the feed auto-refreshes while scrolled up. Planned: only
when the reader is near the top.

## Direction contract

THESIS: A dispatch logbook, not a metrics dashboard. It refuses the big-number
strip and the card grid; the feed is the product.

OWN-WORLD: Warm paper `#f7f4ed`, ink `#1d1c19`, rust `#b5431f`, hairline rules
`#ddd5c6`, a barely-there wash `#efe9dd`. Georgia for the wordmark only, system
sans for every control and label, tabular mono for times and IDs. No shadows,
6px radius maximum, status set as ink stamps.

STORY: The reader learns what needs them, then what happened, then whether the
harness is alive and when it last checked. Pausing is one click.

FIRST VIEWPORT: A 56px status bar holds the wordmark, live state, last poll,
send mode, theme, and pause. Below, a 200px lane rail on the left and the
logbook on the right. The page opens with the open AI threads, then all
threads, then today's entries under a date rule.

FORM: Logbook timeline, third of seven grounded structures. Seed: none
(unavailable).

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
