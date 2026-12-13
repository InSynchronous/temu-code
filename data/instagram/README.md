# Instagram reels with Tamim

Read-only pull from the logged-in Instagram web session on 2026-12-11. No
messages, reactions, likes, saves, or follows were sent.

## Source

- DM: `this.the.real.tamim` (display name Tamim)
- Thread: `17856077139481408`
- Method: browser session, open the thread, scroll older messages, extract
  rendered reel cards and the next message from Ahsan. The inbox UI did not
  render, so the thread was opened directly.
- Window: 359 rendered messages, containing 27 reels sent by Tamim. Older
  history likely exists.
- No timestamps were exposed in the rendered cards. `timestamp` is null and
  `order` is the conversation order in the captured window.

## Files

- `tamim-reels.jsonl` — one row per Tamim reel.

Schema:

```json
{
  "reel_url": null,
  "reel_id": null,
  "reel_creator": "2dud3artz",
  "sender": "tamim",
  "order": 42,
  "timestamp": null,
  "has_reply": true,
  "replies": [{"text": "grows offline", "timestamp": null}],
  "sent_reel_back": false
}
```

`reel_creator` is the account that posted the reel. The reel URL and caption
were not present in the DM cards. A reply is counted only when Ahsan's next
message is a text message. A reel sent back is recorded separately and is not
counted as a reply.

## Counts

- 27 reels from Tamim
- 10 text replies, 17 ignored
- 37% reply rate
- 12 reply messages across the 10 replies: 9 single messages, one 3-message
  burst
- mean 3.4 words per reply message, median 2
- no emoji in the 12 reply messages
- 2 reels sent back instead of a text reply

This is a sample, not full history. The 63% ignore rate and the short replies
are the main signal.
