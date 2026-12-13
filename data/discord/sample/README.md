# Discord style sample

The first pass: 150 messages per conversation, four DMs, pulled 2026-12-11.
Superseded by `../corpus/`, which holds the full pull and context-window pairs.

- `all-your-messages.txt` — 517 unique messages, one per line.
- `messages.jsonl` — 517 messages with text, timestamp, conversation.
- `pairs.jsonl` — 231 single-turn pairs in the old schema (`prompt`, `reply`,
  `ts`, `conversation`). The full corpus adds a multi-message `context`.
- `<name>/` — per conversation.

Raw responses are in `../raw/`. They contain the other people's messages too;
keep them local.
