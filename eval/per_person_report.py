#!/usr/bin/env python3
"""Compare generated chat replies with real ones, per friend.

Checks the things the global style card misses: slang rates, emoji rates, and
whether topics from one friend's lane leak into another's.
"""

import argparse
import json
import re
import statistics
from collections import Counter
from pathlib import Path

SIGNATURES = {
    "tomatofu": "vulkan shader render raytracer voxel kernel assembly compiler memory pointer thread mutex gpu ml neural classifier dataset inference token agent mcp opsec nimish drone limelight hackathon",
    "roger": "leetcode cp codeforces usaco amc aime usamo mop mathcounts ap calc precalc spring java wpilib frc swerve sat ela politics asians xi",
    "pivonka": "pipette ot-2 opentron abnova vacuum manifold gantry corexy gcode parts price 15k 25k ebay vendor retrofit clone kit flex",
    "mynameisegg": "barr mx quotation explication author permissions reflection ela essay quote dhruv seth jun tita zombie pronouns xe xyr vm mdm securley",
    "imnotthatsmart": "frc frcledger hcb grant grants ysws team season money buy purchase finance budget outreach sponsor robot lm3 tags website bot github repo org hardware software electrical orangepi throttle",
}
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).open()]


def hits(text, friend):
    lowered = text.lower()
    return sum(
        len(re.findall(r"\b" + re.escape(term) + r"\b", lowered))
        for term in SIGNATURES.get(friend, "").split()
    )


def rate(texts, pattern):
    return 100 * sum(1 for t in texts if re.search(pattern, t, re.I)) / len(texts) if texts else 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    args = ap.parse_args()

    run = args.run
    chat = load_jsonl(run / "chat_test.jsonl")
    gens = {g["id"]: g for g in load_jsonl(run / "generations.jsonl")}
    friends = sorted({r["conversation"] for r in chat})

    print(f"run {run}")
    for friend in friends:
        rows = [r for r in chat if r["conversation"] == friend and r["id"] in gens]
        real = [r["reply"] for r in rows]
        gen = [gens[r["id"]]["text"] for r in rows]
        own_real = sum(hits(t, friend) for t in real) / max(1, sum(len(t.split()) for t in real)) * 1000
        own_gen = sum(hits(t, friend) for t in gen) / max(1, sum(len(t.split()) for t in gen)) * 1000
        cross = []
        for other in friends:
            if other == friend:
                continue
            n = sum(1 for t in gen if hits(t, other))
            if n:
                cross.append(f"{other}:{n}")

        print(f"\n{friend} n={len(rows)}")
        print(f"  words   real {statistics.mean(len(t.split()) for t in real):4.1f}  gen {statistics.mean(len(t.split()) for t in gen):4.1f}")
        print(f"  bro     real {rate(real, 'bro'):4.0f}%  gen {rate(gen, 'bro'):4.0f}%")
        print(f"  yea     real {rate(real, 'yea'):4.0f}%  gen {rate(gen, 'yea'):4.0f}%")
        print(f"  like    real {rate(real, 'like'):4.0f}%  gen {rate(gen, 'like'):4.0f}%")
        print(f"  emoji   real {rate(real, EMOJI.pattern):4.0f}%  gen {rate(gen, EMOJI.pattern):4.0f}%")
        print(f"  own sig real {own_real:4.1f}/1k  gen {own_gen:4.1f}/1k")
        if cross:
            print(f"  other lanes in gen: {', '.join(cross)}")


if __name__ == "__main__":
    main()
