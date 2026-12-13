# Full Discord corpus

Five DMs, pulled 2026-12-11. Four pulls are capped at 700 messages you sent per
conversation. The imnotthatsmart pull is capped at 2,000 total messages, so it
likely has older history. Roger and MyNameIsEgg hit the 700 cap; Tomatofu,
pivonka, and imnotthatsmart are otherwise complete for the window.

Rebuild from the raw export:

```
python3 tools/discord_corpus.py combined data/discord/raw/full --out data/discord/corpus
```

## Files

- `all-your-messages.txt` — 2,446 unique messages, one per line. Use this for
  style stats and prompt examples.
- `messages.jsonl` — 2,568 messages with `ts`, `text`, `conversation`. A line
  sent in two DMs appears twice here; the unique file collapses those.
- `pairs.jsonl` — 2,832 rows, one per message you sent that has something
  before it. Each row carries up to 6 previous messages, so replies inside a
  burst are kept instead of dropped.
- `<name>/` — per conversation: `your_messages.txt`,
  `your_messages.jsonl`, `conversation.txt`, `pairs.jsonl`.

## Pair schema

```json
{
  "conversation": "roger",
  "ts": "2026-09-15T05:31:05.582000+00:00",
  "context": [
    {"role": "them", "text": "do you like CP 💀"},
    {"role": "me", "text": "Competitive Programming?"}
  ],
  "prompt": "do you like CP 💀",
  "reply": "Competitive Programming?"
}
```

`context` is the field to train on. `prompt` is the last message from the other
person in the window, kept for simple prompt/reply pipelines. It is empty in
153 rows: conversation openings and monologues where no message from them is
in the window. Context stops at a silence longer than 6 hours.

Pairs are built from the raw export before per-conversation dedupe, so a line
you repeated can appear as a reply more than once. That is why there are 2,832
pairs for 2,568 kept messages.

Messages with no text (attachments, custom emoji, bare mentions) appear in
context as `[media]`, `[mention]`, or `[emoji]`. The export has no attachment
metadata, so the image itself is not recoverable.

## Stats

- 2,568 messages, 18,316 words. 2,446 unique messages, 18,096 unique words.
- Mean 7.1 words, median 6. 75.1% under 10 words, 4 over 40, longest 140.
- 2,832 pairs, 2,444 unique replies, mean context 5.6 messages.
- 1,401 pairs have one of your own messages immediately before the reply. The
  old strict-alternation build threw those away.
- 561 of your 3,129 raw messages do not survive cleaning. 254 raw messages
  have no text; the rest are URL-only, under two characters, or repeat a line
  already kept in the same conversation.

## Cleaning

Duplicates collapsed within each conversation. `messages.jsonl` keeps
cross-conversation repeats, `all-your-messages.txt` collapses them. URL-only and
attachment-only messages dropped from the text files. Discord mention, channel,
and custom emoji IDs stripped. Line breaks flattened so one message stays on
one line.

Do not split train/test by random message. Adjacent messages come from the same
evening and the corpus is heavily weighted to Sep–Dec 2026. Hold out whole days
or whole conversations.
