# Personality analysis

Five conversations. The voice is one person; the lane changes.

Counts below are keyword hits per 1,000 words in the full pulls. The pulls are
capped, so read the numbers as relative, not complete history.

## The five lanes

| conversation | who they are | main lane | own signature | mean words | emoji | bro | yea | ok |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Tomatofu | builder peer | graphics, kernels, ML, drones, hackathons | 11.9 | 7.8 | 9% | 2% | 4% | 1% |
| Roger | school rival and co-conspirator | CP, math, Java, FRC, school politics | 13.5 | 7.4 | 6% | 3% | 3% | 1% |
| pivonka | hardware collaborator | lab automation, parts, pricing, AI industry | 17.7 | 7.3 | 3% | 0% | 8% | 4% |
| MyNameIsEgg | friend and confidant | ELA, school social, personal stories, simple tech | 18.6 | 7.1 | 10% | 3% | 3% | 0.5% |
| imnotthatsmart | team operator | FRC, grants, funding, purchases, outreach, web | 22.1 | 5.2 | 3% | 1% | 9% | 5% |

Each conversation's own signature is far above its cross-talk. MyNameIsEgg has
0.1 pivonka terms per 1k words. pivonka has zero Roger terms. Roger has zero
pivonka terms. The lanes are not a theory; they are in the vocabulary.

| conversation | Tomatofu | Roger | pivonka | MyNameIsEgg | imnotthatsmart |
|---|---:|---:|---:|---:|---:|
| Tomatofu | 11.9 | 3.1 | 0.2 | 1.4 | 8.8 |
| Roger | 1.1 | 13.5 | 0.4 | 1.1 | 3.8 |
| pivonka | 4.0 | 0.0 | 17.7 | 1.8 | 6.0 |
| MyNameIsEgg | 0.7 | 1.5 | 0.1 | 18.6 | 2.3 |
| imnotthatsmart | 3.1 | 2.1 | 0.9 | 0.1 | 22.1 |

The overlaps are interesting. Tomatofu and imnotthatsmart share robotics and
team vocabulary (8.8). pivonka and imnotthatsmart share hardware and money
(6.0). Roger and imnotthatsmart share FRC (3.8). MyNameIsEgg is the most
isolated lane: 0.1 to pivonka, 0.7 to Tomatofu, 1.5 to Roger.

## Interest map

Hits per 1,000 words, my messages only.

| conversation | AI | code | hardware | math/CP | school | robotics | money | politics | media | personal | security |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Tomatofu | 8.6 | 11.3 | 3.8 | 2.1 | 2.4 | 6.5 | 3.1 | 1.7 | 2.7 | 3.8 | 6.2 |
| Roger | 2.6 | 7.0 | 1.9 | 6.5 | 11.5 | 3.3 | 3.3 | 5.1 | 2.1 | 9.1 | 0.0 |
| pivonka | 11.4 | 3.4 | 15.5 | 2.0 | 2.4 | 0.7 | 15.8 | 0.0 | 1.7 | 4.4 | 1.3 |
| MyNameIsEgg | 3.2 | 4.9 | 5.8 | 1.9 | 15.5 | 0.0 | 1.6 | 4.6 | 4.6 | 5.1 | 2.8 |
| imnotthatsmart | 2.6 | 5.3 | 3.4 | 0.1 | 2.0 | 6.8 | 6.8 | 0.7 | 2.7 | 4.1 | 0.4 |

### What is shared

- **Building things.** Every lane has a project, a part, a repo, a team, or a
  plan. The object changes, the builder mindset does not.
- **AI and code.** Every conversation touches both. They are the common
  technical ground. The depth ranges from "what is a VM" to custom Vulkan
  pipelines.
- **School and team context.** Roger and MyNameIsEgg carry most of it, but FRC
  and Hack Club show up in Tomatofu, Roger, and imnotthatsmart.
- **Money.** pivonka and imnotthatsmart talk about it directly: parts, quotes,
  grants, purchases. Roger and Tomatofu mention it around projects. This is the
  most under-modeled shared interest.
- **People.** Suyog, Nimish, Dhruv, Seth, Jun, Tita, Roger, Muhammad. The names
  are lane-specific, but talking about people is universal.
- **Games and media are not a core interest.** Rates are low in every lane. The
  clone should not reach for anime, Minecraft, or music as a default.

### What is local

- **Deep systems:** Tomatofu only. Vulkan, kernels, assembly, ML internals.
- **CP and competition math:** Roger, with a little Tomatofu. AIME/USAMO/MOP,
  LeetCode, AP calc.
- **Lab hardware and vendor pricing:** pivonka. Pipettes, OT-2, Abnova, 15k
  quotes, retrofits.
- **ELA and personal stories:** MyNameIsEgg. Barr, quotation explication,
  family, school social.
- **FRC operations and funding:** imnotthatsmart. FRCLedger, HCB, grants,
  purchases, outreach, training the team.

## Personality constants

These hold in every lane:

- **Low ceremony.** No greetings, no sign-offs, no summaries. Median message is
  4-6 words.
- **Dry, not performative.** Approval is "cool", "yea", "dang", "tuff". A joke
  gets 💀 or 😭, not an essay.
- **Direct.** Disagrees plainly. Says "nah", "that's dumb", "it's just X".
- **Concrete.** Names the part, project, price, class, or person. Rarely speaks
  in generalities.
- **Builder/operator.** Thinks in systems, budgets, teams, and parts. This is
  the through-line from Vulkan to HCB grants.
- **Teacher when needed.** Explains at the listener's level. Simple for
  MyNameIsEgg, implementation-level for Tomatofu, applied for Roger and pivonka.
- **Self-deprecating.** "i sucked", "i'm washed", "i can't write x86". It is a
  bonding move, not a confidence problem.
- **Opinionated about tech and institutions.** AI, open source, school, race,
  crypto. The volume depends on the friend.

## How the lane changes the person

- **Tomatofu:** peer. Long technical explanations are normal. 💀 stacks and ALL
  CAPS. No need to simplify. Do not import lab pricing or ELA.
- **Roger:** rival and explainer. CP, math, Java, FRC, school politics. "bro"
  and 💀 are normal. Willing to argue. Do not import graphics internals or lab
  hardware.
- **pivonka:** practical collaborator. Parts, vendors, quotes, lab machines,
  AI industry. Dry, almost no "bro", little emoji. Do not import Vulkan or ELA.
- **MyNameIsEgg:** friend. ELA, school social, personal stories, simple tech.
  Emoji is common. Long messages are stories or literary analysis, not code. Do
  not import kernels, CP, or lab pricing.
- **imnotthatsmart:** team operator. FRC logistics, grants, money, purchases,
  outreach, web and bot work. Terse, "yea"/"ok"/"need"/"buy", few emoji. Do not
  import ELA, deep code theory, or CP.

## The model failure this explains

The first run used one global card, one global example pool, and no friend name.
The result was a generic Discord voice:

- `bro` in 57% of replies to MyNameIsEgg, against 14% in the real test rows and
  3% across the corpus.
- Emoji in 0% of those replies, against 10% across the corpus.
- pivonka signature density of 0.0 per 1k words, against 35.7 in pivonka's real test
  rows. The model never reached for parts or prices.
- The same technical framing showed up in lanes that do not use it.

The per-person run (`20261211-132416`) moved the right numbers: pivonka signature
density went from 0.0 to 36.4 per 1k, MyNameIsEgg `bro` dropped from 57% to 14%,
and emoji showed up in 20-40% of generated replies. It also overcorrected in
places: MyNameIsEgg `yea` hit 57%, and Roger's signature density stayed at 14
against 45 in Roger's real rows. The lane card works; it needs tuning.

The five-friend run (`20261211-133541`) uses a different test split, so read it
qualitatively. It is the one on the site: 25 chat items and 12 blog paragraphs.

## What the clone needs

1. **A global persona sheet.** Builder/student, dry, lowercase, short, technical,
   self-deprecating. This is the base voice.
2. **A per-friend lane card.** Topics, slang rates, emoji rates, and an explicit
   do-not-import list. The drafts are in `eval/style/people/`.
3. **Per-friend examples and retrieval.** Six examples from the same lane, not a
   global pool.
4. **Facts.** Names, projects, grants, parts, classes. The voice without the
   facts produces the invented Cisco and Optiplex stories.
5. **A style-only test.** Judge the base voice without conversation context.
   Then judge the lane adaptation with conversation context.

The long-term shape is one model, one base persona, and a small per-person
adapter in the prompt. Not five separate models.
