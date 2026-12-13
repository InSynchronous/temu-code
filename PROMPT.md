# ahsan clone

A project to build an AI that writes and talks like me. Data collection is the only active phase.

## goal

Two modes, because my writing splits in two:

- **long-form**: blog posts, essays, technical explanations. Judged on structure, opinions, and pacing, not just vocabulary.
- **chat**: Discord replies. Short, lowercase, dry, fast.

Success is a blind test: mix ten of my real paragraphs or messages with ten generated ones, hand them to someone who knows me, and see if they can sort them. A clone that places "💀" correctly but has nothing to say has failed.

The clone also needs to know what I think and what I've built. That is retrieval or a persona document, not training.

## state

- Data collected. Nothing trained.
- Prompt-only baseline generated with per-friend lane cards, waiting on a blind grade. Practice chat runs from `eval/practice_server.py`.
- Link reading and multi-message pacing are wired into the practice chat. The eval harness has link reading behind `--no-links`.
- Instagram reel behavior with Tamim is sampled and analyzed. Passive replies are wired into the practice chat: 63% left on read, 37% short replies.
- No base model chosen; the baseline uses `opencode-go/deepseek-v4.1-flash` through the local OpenCode service.
- Do not fine-tune until the gaps below are closed or I say otherwise.

## data

| source | volume | shape |
|---|---|---|
| Discord, 5 DMs | 2,568 messages (2,446 unique), 18,316 words, 2,832 reply pairs | 75.1% under 10 words; pairs carry up to 6 messages of context; Sep–Dec 2026, one thread back to Nov 2025 |
| Blog | 4 posts, 5,219 body words | ~1,300 body words per post, edited, Dec 2026 |

Discord conversations: Roger, pivonka, Tomatofu, MyNameIsEgg, imnotthatsmart. Per-person folders and a combined file live in `data/discord/corpus/`. Raw API dumps are in `data/discord/raw/`, including the other person's side of each conversation; `raw/full/` holds the pulls the corpus is built from. Four are capped at 700 messages I sent; imnotthatsmart is capped at 2,000 total messages.

Blog posts are in `data/blog/posts/`, with `all-posts.md` for reading and `blog-body.txt` for paragraph-level analysis.

The split matters. Chat teaches cadence, slang, casing, and how I open and close. The blog teaches how I build an argument and explain a system. Averaging them produces a voice that exists nowhere.

## gaps

- Long messages. Only 4 Discord messages over 40 words.
- Registers outside friends and blog posts: emails, server discussions, school writing, project READMEs.
- Older history. Four pulls are capped at 700 messages I sent; Roger and MyNameIsEgg hit it. imnotthatsmart is capped at 2,000 total messages, so older history likely exists.
- No attachments. 254 raw messages have no text and the export has no attachment metadata, so pair context shows those turns as `[media]` or `[mention]`.
- 153 pairs have no message from the other person in the window (conversation openings and long monologues). Train on `context`, not just `prompt`.
- The per-friend lanes are real: deep CS with Tomatofu, CP and school with Roger, lab hardware and pricing with pivonka, ELA and personal with MyNameIsEgg, FRC operations and funding with imnotthatsmart. Do not average them.
- Reels are a separate mode. In the Tamim sample, 63% of reels were ignored, 37% got a short reply, the mean reply was 3.4 words, and none used emoji. See `eval/instagram-analysis.md`.
- The clone still has no fact ledger. It invents projects and anecdotes. The research memo ranks a sourced persona sheet and facts ahead of retrieval and training.

## path

1. **Prompt only.** Style card (length distribution, punctuation, casing, repeated phrases) plus 100–200 examples per mode, kept separate. This is the baseline. If a hosted model with a good system prompt gets 80% there, stop.
2. **Retrieval.** Embed the corpus, pull nearest examples at generation time. Better than stuffing everything into context, and the one place classic ML clearly earns its keep.
3. **LoRA, optional.** Train on `pairs.jsonl` for chat, on blog posts for long-form. Use the `context` field for chat, not the single `prompt`. Rank 16–32, one to three epochs. It buys consistency. It does not buy facts.

Do not train from scratch. Do not use n-grams or an RNN.

## evaluation

- Blind A/B: 20 samples, someone who knows me, tally how many they get right.
- Train a small classifier to separate my text from the clone's. If it wins above chance, iterate.
- Track style stats: mean words per message, punctuation rate, lowercase rate, emoji rate. Compare distributions instead of eyeballing.
- Split by day or conversation, never by random message. The corpus is 95% Sep–Dec 2026 and adjacent messages come from the same evening.
- Prompt baseline: `eval/` holds five chat conditions (`raw`, `card`, `card_last`, `fewshot`, `retrieved`) and three blog conditions, each with a per-friend lane card. Grade the 37 held-out items at `python3 eval/server.py`; 50% accuracy means the clone is indistinguishable.

## constraints

- Local first. These are my friends' messages, not something to upload.
- Keep the two modes separate.
- Technical terms must be exact. No invented benchmarks or stories.
- For the blog register, load the `AhsanWrite` skill.

## files

- `data/discord/corpus/` full chat corpus, per conversation
- `data/discord/sample/` first 150-message pass
- `data/discord/raw/` raw API JSON
- `data/blog/` posts and combined text
- `tools/discord_corpus.py` rebuilds the corpus from raw JSON
- `tools/blog_corpus.py` rebuilds `all-posts.md`, `blog-body.txt`, and `index.json`
- `eval/` prompt baseline, per-friend lane cards, practice chat, grading site, and run outputs
- `data/instagram/` Tamim reel/reply sample and method
- `eval/instagram-analysis.md` passive reel behavior: 63% ignored, 37% short replies
- `eval/research-similar-products.md` product and paper research, ranked next steps

## open questions

- One model with two prompts, or two small models?
- How much of "me" should live in weights versus retrieval?
- Writing assistant, reply bot, or a chatbot that answers as me? Each needs different data.
