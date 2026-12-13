# Per-person patterns

The four current DMs are not one audience. Each has its own topic lane, and
the current prompt ignores that. These numbers come from the full pulls in
`data/discord/raw/full/`.

## Topic signatures

Counts are hits per 1,000 words across both sides of the conversation.

| conversation | tomatofu terms | roger terms | pivonka terms | mynameisegg terms |
|---|---:|---:|---:|---:|
| Tomatofu | 11.9 | 3.1 | 0.2 | 1.4 |
| Roger | 1.1 | 13.5 | 0.4 | 1.1 |
| pivonka | 4.0 | 0.0 | 17.7 | 1.8 |
| MyNameIsEgg | 0.7 | 1.5 | 0.1 | 18.6 |

Each conversation peaks on its own vocabulary and is close to zero on the
others. Tomatofu has 4x the graphics/kernel/ML vocabulary of MyNameIsEgg.
pivonka has zero Roger terms. Roger has zero pivonka terms. The lanes are real.

## What each lane contains

- **Tomatofu:** Vulkan, renderers, voxel engines, kernels, assembly, ML/CV,
  drones, robotics, hackathons, security. Implementation details are normal.
  12% of messages run over 15 words, the highest of the four.
- **Roger:** LeetCode/CP, AIME/USAMO/MOP, AP calc/stats, Java/Spring,
  FRC/WPilib, AI industry, school politics and race, football, SAT. Technical,
  but mostly school or applied.
- **pivonka:** lab automation hardware (OpenTrons, OT-2, pipettes, vacuum
  manifold, gantry, gcode), sourcing and price negotiation (Abnova, 15k,
  eBay, vendor, retrofit), AI industry, small apps, client work. Practical and
  commercial, not code theory.
- **MyNameIsEgg:** ELA and literature (Barr, quotation explication, author,
  pronouns), school social drama, personal stories (Tita Chato, Jun, Seth,
  Dhruv), phone/MDM/VM tech support, security news. The least technical lane.

## Style by person

My messages only.

| conversation | mean words | lowercase start | no end punct | any emoji | bro | yea | like | ALLCAPS |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| MyNameIsEgg | 7.1 | 67% | 95% | 10% | 3% | 3% | 6% | 4% |
| pivonka | 7.3 | 72% | 94% | 3% | 0% | 8% | 12% | 4% |
| Roger | 7.4 | 64% | 97% | 6% | 3% | 3% | 9% | 5% |
| Tomatofu | 7.8 | 65% | 96% | 9% | 2% | 4% | 10% | 7% |

The syntax is similar. The differences that matter:

- pivonka gets almost no "bro" (1 message in 405) and little emoji. "yea" and
  "like" carry the agreement.
- MyNameIsEgg gets more emoji, about 4% 💀 and 4% 😭.
- Roger gets "bro" and 💀, plus more ALL CAPS.
- Tomatofu gets 💀 more than 😭 and the most ALL CAPS.

## What the current model does wrong

Generated chat rates in the 24-item run, compared with the real rates above:

- `bro` appears in 57% of generated replies to MyNameIsEgg, against 14% in
  that test set and 3% across the corpus. It appears in 40% of Tomatofu
  replies and 29% of Roger replies. The global card says "bro" is fair game,
  so the model sprinkles it everywhere.
- Emoji is missing. Generated replies have 0% 💀 and 0% 😭 for MyNameIsEgg and
  Tomatofu, while the real test rows have 💀 or 😭 in 14% and 20% of those
  rows.
- Topics leak. The model has no friend name and no lane, so it imports
  technical framing into conversations that do not use it. The few-shot
  examples are global, which makes the leak worse.

## Prompt fix

Every non-raw chat prompt should get:

1. The friend's name, not just "them".
2. A short lane card: what we actually discuss, what not to bring up.
3. Per-friend slang and emoji rates.
4. Per-friend few-shot examples, not a global pool.
5. Per-friend retrieval for the `retrieved` condition.

The global style card stays for length, casing, and punctuation. The lane card
handles personality.

Suggested card content is in `eval/style/people/<friend>.md`. Examples are
split per friend by `select_data.py`.

## Expected effect

The model should stop writing a generic Discord voice and start writing a
different one for each person. The measurable checks:

- `bro` rate per friend moves toward 0-3%, except where the friend uses it.
- Emoji rate moves toward 3-10% by friend, not 0%.
- Technical terms stay in the Tomatofu/Roger lanes and drop out of
  MyNameIsEgg/pivonka unless the context is about them.
- Names from one conversation do not appear in another.

This is a prompt and retrieval fix, not a training fix. It fits the plan's
first two steps.
