# Prompt-only baseline

A no-training baseline for the clone, plus a blind grading site.

The model is `opencode-go/deepseek-v4.1-flash` through the local OpenCode
service. No API key is needed: the desktop app is already authenticated. See
the privacy note at the bottom before sending real conversations through it.

## Conditions

| condition | what the model gets |
|---|---|
| `raw` | The conversation and "write the next message". No style or lane guidance. Control. |
| `card` | The global style card from `style/chat.md` plus the friend's lane card from `style/people/`. |
| `card_last` | The lane card and only the last message in the thread, regardless of who sent it. Minimal-context baseline. |
| `fewshot` | The lane card plus 6 real examples from the same friend. |
| `retrieved` | The lane card plus 3 examples from the same friend, picked by word overlap. |
| `raw` (blog) | Title and previous paragraphs. No style guidance. |
| `card` (blog) | The blog style card. |
| `fewshot` (blog) | The card plus 3 paragraphs from the other posts. |

Every generated row is one sample. There is no best-of-N and no post-editing.

All non-raw chat prompts get the friend's lane card. It lists what we actually
talk about with that person and what not to import. `fewshot` and `retrieved`
draw only from that friend's history. `card_last` uses the last message in the
thread, not the last message from the other person, because half the targets
are continuations.

`card_last` is the conversation baseline. If it fools the grader as often as
`card`, the extra context is not buying anything. `retrieved` uses word
overlap, not embeddings; it is the cheap version of the retrieval step.

## Data split

Chat test rows are real replies from Dec 1-11, 2026. Selection is greedy:
8 short (2-5 words), 9 medium (6-12), 8 long (13-40), at most 5 per
conversation, and 24 hours apart within a conversation where the pool allows
it. No test context contains another test row's real reply, and no few-shot
example shares a reply or context with a test row. The result is 25 rows, 5
per conversation, 5 per condition.

Blog test rows are 12 real paragraphs, 3 per post, 25-85 words. Examples for a
test paragraph come from the other three posts, so a post never sees its own
text.

The five lanes are in `personality-analysis.md`: Tomatofu gets deep systems,
Roger gets CP and school, pivonka gets lab hardware and pricing, MyNameIsEgg
gets ELA and personal, imnotthatsmart gets FRC operations and funding.

## Links

Chat rows can carry URLs. Before a chat prompt is built, `generate.py` pulls up
to three URLs from the row's context, fetches them with `link_reader.py`, and
appends a plain-text block (title, site, description, up to 1200 characters of
body) to the prompt, after the conversation and before the output instruction.
Each chat generation record carries a compact `links` list: `url`, `ok`,
`title`, `site`, `error`. `build_items.py` copies it into the grading item and
the site draws a small site + title strip above the conversation, linked to the
original URL.

Reading is on by default. `--no-links` skips it, which keeps a run independent
of the network:

```
python3 eval/generate.py --no-links --workers 4
```

`link_reader.py` is SSRF-guarded, text only, 7 seconds per URL. It reads
articles, Hacker News items plus their linked article, X/Twitter oEmbed,
YouTube oEmbed, GitHub pages, and plain text. It cannot read X posts whose
oEmbed endpoint refuses (protected or deleted accounts), YouTube
transcripts, text inside images, or PDF bodies. A failed URL still lands in the
record with `ok: false` and an `error`, and the prompt says the link could not
be read; generation continues.

URL-only messages survive in pair context. `tools/discord_corpus.py` drops them
as reply targets (`URL_ONLY` in `keep`) and from `your_messages`, because a bare
link says nothing about voice, but `build_context` keeps them in the context
window: the current corpus has 159 of them in `pairs.jsonl` contexts. None of
the 25 chat test rows has a URL today, so link reading is inert on this split.
The gap is link-only replies: 47 of Ahsan's messages are just a URL, and none
can be a test target or a few-shot example, so the clone never learns that move.

## Current automatic results

Run `eval/runs/20261211-133541`, from `auto_report.py`. It used 37 calls, 26.4k
uncached input tokens, 45.3k cached reads, and 1.4k output tokens. `eval/runs/`
is gitignored, so this run exists only on the machine that generated it; use
the pipeline below to rebuild it on a fresh clone.

| chat | n | mean words | under 10 | lowercase start | no end punct | emoji |
|---|---|---|---|---|---|---|
| real | 25 | 9.5 | 60% | 60% | 92% | 8% |
| raw | 5 | 13.6 | 40% | 100% | 100% | 0% |
| card | 5 | 10.0 | 40% | 60% | 100% | 20% |
| card_last | 5 | 7.8 | 80% | 80% | 100% | 40% |
| fewshot | 5 | 9.6 | 60% | 100% | 100% | 0% |
| retrieved | 5 | 8.0 | 60% | 100% | 100% | 20% |

| blog | n | mean words | mean sentence |
|---|---|---|---|
| real | 12 | 47.7 | 16.8 |
| raw | 4 | 131.0 | 26.2 |
| card | 4 | 45.2 | 18.1 |
| fewshot | 4 | 45.0 | 20.0 |

What this says:

- The lane cards fixed the obvious personality leaks. pivonka outputs reach
  for Abnova quotes and 1099s. Tomatofu reaches for Vulkan validation layers
  and Claude limits. imnotthatsmart answers with build times, drills, DNS, and
  "what time tomorrow". MyNameIsEgg gets essay structure and sleep jokes.
- Chat length is now close. `card` averages 10.0 words against the real 9.5.
  `card_last` is 7.8, `fewshot` 9.6, `retrieved` 8.0.
- The `card` condition now matches the real capitalization split: 60% lowercase
  against 60%. `card_last`, `fewshot`, and `retrieved` still start lowercase
  every time. The few-shot examples need capitalized starts.
- `bro` and `yea` still overcorrect. MyNameIsEgg and Tomatofu get `bro` in 40%
  of replies, against 0% in their test rows and 2-3% in the corpus. The global
  card now defers to the friend card, but the model still reaches for "bro".
- Emoji ranges from 0% in `fewshot` to 40% in `card_last`, against 8% real. The
  per-friend rates need to be checked after grading.
- Blog `card` is close on sentence length (18.1 against 16.8); `fewshot` runs
  long at 20.0. `raw` is still about triple the length.
- No refusals, no preambles, no banned words, no duplicate outputs.

## Run it

```
python3 eval/select_data.py
python3 eval/generate.py --workers 4
python3 eval/auto_report.py eval/runs/<run>
python3 eval/build_items.py eval/runs/<run>
python3 eval/server.py --run eval/runs/<run>
```

Open `http://127.0.0.1:8787`. Grade 37 items. Run `20261211-133541` has no
votes yet. Votes append to `runs/<run>/votes.jsonl`, so a refresh or server
restart resumes. Labels are only served after every item has a vote.
`GET /api/export` returns the full labelled set.

The site is designed for one grader. Put a name in the optional field if more
than one person will use it; votes carry the name. To clear the run and grade
again, stop the server and delete `runs/<run>/votes.jsonl`, or call:

```
curl -X POST http://127.0.0.1:8787/api/reset \
  -H 'content-type: application/json' -d '{"confirm":"reset"}'
```

Reading the result: accuracy is how often the grader picked the real text.
50% means the clone is indistinguishable. On 37 items, about 65% (24 correct)
is needed for p < 0.05. Look at `card`, `fewshot`, and `retrieved` separately;
`raw` is a sanity check and should be easy. If `card_last` is much worse than
`card`, the conversation window is doing real work. If `fewshot` beats `card`,
examples help more than instructions.

## Practice

The practice app is separate from the blind test. Start it on 8788:

```
python3 eval/practice_server.py
```

Open `http://127.0.0.1:8788`. Pick a friend, type as them, and the clone answers
as ahsan using that friend's lane card, six real examples, and two real
multi-message bursts. Replies can come back as one message or a burst of up to
three. `load a real thread` pulls a held-out conversation, and `reveal the real
reply` shows what Ahsan actually wrote. `show prompt` exposes the exact prompt
for that reply.

If the message contains a URL, the practice app fetches up to three links and
shows a small site + title strip above the chat. Hacker News items include the
linked article, X posts use oEmbed, and YouTube gives title and author. Images
and PDFs are identified, not read.

`Tamim (reels)` always replies here so you can inspect the reply branch. Paste
a reel description or URL. It keeps to 1-4 words, no emoji, and occasionally a
2-3 message burst. The corpus sample says 63% of reels are ignored; the
analysis is in `instagram-analysis.md`, but the practice mode does not simulate
the silence.

This is the place to feel the per-friend voice. The blind test is the place to
measure it.

## Files

- `style/chat.md`, `style/blog.md` — the global cards.
- `style/people/<friend>.md` — per-friend lane cards: topics, slang, emoji, do-not-import.
- `personality-analysis.md` — the five-lane analysis and the common interests.
- `instagram-analysis.md` — Tamim reel behavior: 63% ignored, 37% short replies.
- `research-similar-products.md` — product and paper research, ranked next steps.
- `select_data.py` — test split and per-friend few-shot examples.
- `select_bursts.py` — real multi-message bursts per friend for practice.
- `prompts.py` — condition prompts and per-friend retrieval.
- `link_reader.py` — fetches articles, Hacker News items and their linked article, X/Twitter oEmbed, YouTube oEmbed, Instagram oEmbed, GitHub/plain HTML, and identifies image and PDF links for chat prompts.
- `generate.py` — calls the local OpenCode service, resumable.
- `auto_report.py` — style stats against the real held-out rows.
- `per_person_report.py` — per-friend slang, emoji, and topic-leak check.
- `build_items.py` — pairs real and generated into A/B items.
- `server.py`, `web/` — grading site.
- `practice_server.py`, `practice/` — per-friend practice chat.
- `report.py` — prints results and saves `results.json` from `votes.jsonl`.
- `runs/<timestamp>/` — local, gitignored prompts, generations, test data, items, votes.

## Caveats

OpenCode still adds roughly 1,100 tokens of its own system prompt before the
voice agent's prompt, despite the custom voice agent in
`eval/.opencode/opencode.json` denying tools. `eval/opencode_client.py` and
`analysis-20261211.md` both record this overhead as a confound; token counts
match it. This is not a bare provider call. Removing it means calling the
provider directly or running a local model, which needs a different setup and
is outside what the local service does.

The generation path sends real chat contexts and blog paragraphs to OpenCode
Go and DeepSeek. DeepSeek V4.1 Flash is listed as 0-day retention, but it is
still a hosted call, which breaks the project's "local first" rule. If that
matters, run the same prompts against a local model and swap `opencode_client.py`.

The test set is small. At 37 items, roughly 65% accuracy is needed before the
result is significant at p < 0.05. Treat the first round as a diagnostic, not
a verdict.

## Next

1. Grade this run. The per-condition split says whether the lane card, the
   examples, retrieval, or the conversation window is doing the work.
2. Build the persona sheet and fact ledger with provenance
   (`eval/persona/ahsan.md`, `eval/persona/facts.jsonl`), then add a
   "if it is not in the sheet or retrieved facts, ask or deflect" rule.
3. Split the conversation test into reply rows and continuation rows, add a
   style-only suite (standalone messages and paragraphs), and expand toward
   100 chat + 60 blog items with two overlapping graders. At 37 items a 55%
   clone cannot be separated from chance.
4. Tune the lane cards and example selection from `per_person_report.py`: cut
   `bro` and `yea` where the corpus does not use them, raise emoji where it
   does, fix 100% lowercase starts, and add missing topics for Roger and
   imnotthatsmart.
5. Add per-friend relationship state (`eval/state/<friend>.json`) with open
   loops, promises, recent topics, and do-not-ask notes.
6. Replace Jaccard retrieval with scene-level embeddings and hybrid scoring,
   then compare 3 and 6 examples while keeping Jaccard as a control.
7. Add a reply/silence action policy and timed burst pacing; make Tamim
   practice simulate the 63% ignore rate instead of always replying.
8. Build a real/generated classifier once there are a few hundred samples. At
   37 items it would memorize the split, not learn the style.
9. Remove the OpenCode prompt overhead and run the same prompts against a
   local model or direct provider call. The client is one file; only the
   transport changes.

