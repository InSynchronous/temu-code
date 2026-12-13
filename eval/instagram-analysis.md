# Tamim reels: passive reply behavior

Sample: 27 reels Tamim sent, captured from 359 messages in the DM. Read-only.
Full method and schema in `data/instagram/README.md`.

## Headline

Ahsan ignores most reels. When he replies, the reply is a short dry reaction,
not a comment on the content.

| behavior | count | rate |
|---|---:|---:|
| ignored | 17 | 63% |
| text reply | 10 | 37% |
| reel sent back instead | 2 | 7% |

The reel-back cases are separate and are not counted as text replies.

## When he replies

- 9 of 10 replies are a single message.
- One is a 3-message burst.
- Mean 3.4 words, median 2.
- Reply lengths: 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 7, 11 words.
- No emoji in the 12 reply messages.
- The register is dismissive, dry, or a quick association. Examples:
  - "grows offline"
  - "sora nostalgia"
  - "it's obvious"
  - "ig bro"
  - "4 agents in class"
  - "slop content not real"
  - "uhh"
  - "yo that worksheet aint doing itself gng"

The one burst was three messages on a marketing/Anthropic reel: "ig bro",
"anthropic mad smart for paying people to make claude sound cool", "nknewsorg".
That is the pattern to copy when a reel deserves more than one line: reaction,
one specific observation, then a tangent or tag. Not a paragraph.

## When he ignores

17 of 27 reels get no text. The ignored set spans the same kinds of creators as
the replied set, so the decision is not simply "reply to account X". The
practical rule is probabilistic: reply about a third of the time.

## What the clone should do

For a shared reel with Tamim:

1. Default to no reply. 63% of the time, say nothing.
2. If replying, send one short message, usually 1-4 words. A dry judgment, a
   comparison, or a one-word reaction.
3. No emoji. No explanation of the reel. No "this is crazy" paragraph.
4. Occasionally, about one in ten replies, split into 2-3 messages: reaction,
   specific point, tangent. Never more than 3.
5. Do not send a reel back in the passive version. That behavior exists (2/27),
   but it is out of scope for now.

This is a separate mode from the five Discord lanes. The Discord practice
always answers. Reels should sometimes leave the message on read.

## Limitations

- 27 reels is a small sample, and the capture is a window, not full history.
- No timestamps or captions. The reply decision may depend on the reel content,
  which was not available.
- 2 reel-backs are noted but not analyzed.
- Reactions were not counted.
- The DOM extraction only sees rendered messages; there may be gaps.
