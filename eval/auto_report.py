#!/usr/bin/env python3
"""Compare generated samples with the real held-out replies.

This is the automatic half of the test: length, casing, punctuation, emoji,
refusals, banned words. The human half is the grading site.
"""

import argparse
import json
import re
import statistics
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
BANNED = re.compile(r"\b(delve|robust|crucial|seamless|leverage|comprehensive|notably|moreover|furthermore)\b", re.I)
TERMINAL = re.compile(r"[.!?]$")


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).open()]


def chat_stats(texts):
    n = len(texts)
    words = [len(t.split()) for t in texts]
    return {
        "n": n,
        "mean_words": round(statistics.mean(words), 1) if words else 0,
        "median_words": statistics.median(words) if words else 0,
        "under10_pct": round(100 * sum(1 for x in words if x < 10) / n, 1) if n else 0,
        "lowercase_start_pct": round(100 * sum(1 for t in texts if t[:1].islower()) / n, 1) if n else 0,
        "no_terminal_pct": round(100 * sum(1 for t in texts if not TERMINAL.search(t)) / n, 1) if n else 0,
        "emoji_pct": round(100 * sum(1 for t in texts if EMOJI.search(t)) / n, 1) if n else 0,
        "question_pct": round(100 * sum(1 for t in texts if "?" in t) / n, 1) if n else 0,
        "empty": sum(1 for t in texts if not t.strip()),
        "banned": sum(1 for t in texts if BANNED.search(t)),
        "duplicate_pct": round(100 * (n - len({t.lower() for t in texts})) / n, 1) if n else 0,
    }


def blog_stats(texts):
    n = len(texts)
    words = [len(t.split()) for t in texts]
    sentences = [s for t in texts for s in re.split(r"(?<=[.!?])\s+", t) if s.strip()]
    lengths = [len(s.split()) for s in sentences]
    return {
        "n": n,
        "mean_words": round(statistics.mean(words), 1) if words else 0,
        "median_words": statistics.median(words) if words else 0,
        "mean_sentence": round(statistics.mean(lengths), 1) if lengths else 0,
        "sentences": len(sentences),
        "question_pct": round(100 * sum(1 for t in texts if "?" in t) / n, 1) if n else 0,
        "exclamation": sum(t.count("!") for t in texts),
        "em_dash": sum(t.count("—") for t in texts),
        "banned": sum(1 for t in texts if BANNED.search(t)),
        "lowercase_start_pct": round(100 * sum(1 for t in texts if t[:1].islower()) / n, 1) if n else 0,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    args = ap.parse_args()

    run = args.run
    chat = load_jsonl(run / "chat_test.jsonl")
    blog = load_jsonl(run / "blog_test.jsonl")
    gens = load_jsonl(run / "generations.jsonl")
    by_id = {g["id"]: g for g in gens}

    print(f"run {run.name}: {len(gens)} generations")
    tokens = Counter()
    for g in gens:
        t = g.get("tokens") or {}
        tokens["input"] += t.get("input", 0)
        tokens["output"] += t.get("output", 0)
        tokens["cache_read"] += (t.get("cache") or {}).get("read", 0)
    print(f"tokens: {dict(tokens)}")
    print("\nCHAT")
    print(f"{'condition':11} {'n':>2} {'mean':>5} {'med':>3} {'<10w':>5} {'lower':>6} {'nopunct':>8} {'emoji':>6} {'pre':>4} {'banned':>6} {'dup':>5}")
    real = [r["reply"] for r in chat]
    rs = chat_stats(real)
    print(f"{'real':11} {rs['n']:2} {rs['mean_words']:5} {rs['median_words']:3} {rs['under10_pct']:5} {rs['lowercase_start_pct']:6} {rs['no_terminal_pct']:8} {rs['emoji_pct']:6} {'-':>4} {rs['banned']:6} {rs['duplicate_pct']:5}")
    report = {"real_chat": rs, "conditions": {}, "tokens": dict(tokens)}
    for condition in ["raw", "card", "card_last", "fewshot", "retrieved"]:
        texts = [by_id[r["id"]]["text"] for r in chat if r["condition"] == condition and r["id"] in by_id]
        if not texts:
            continue
        s = chat_stats(texts)
        s["preamble"] = sum(1 for r in chat if r["condition"] == condition and r["id"] in by_id and by_id[r["id"]].get("preamble"))
        print(f"{condition:11} {s['n']:2} {s['mean_words']:5} {s['median_words']:3} {s['under10_pct']:5} {s['lowercase_start_pct']:6} {s['no_terminal_pct']:8} {s['emoji_pct']:6} {s['preamble']:4} {s['banned']:6} {s['duplicate_pct']:5}")
        report["conditions"][condition] = s

    print("\nBLOG")
    print(f"{'condition':11} {'n':>2} {'mean':>5} {'med':>3} {'sents':>5} {'sentlen':>7} {'?%':>4} {'!':>3} {'emdash':>6} {'banned':>6}")
    bs = blog_stats([r["paragraph"] for r in blog])
    print(f"{'real':11} {bs['n']:2} {bs['mean_words']:5} {bs['median_words']:3} {bs['sentences']:5} {bs['mean_sentence']:7} {bs['question_pct']:4} {bs['exclamation']:3} {bs['em_dash']:6} {bs['banned']:6}")
    report["real_blog"] = bs
    report["blog_conditions"] = {}
    for condition in ["raw", "card", "fewshot"]:
        texts = [by_id[r["id"]]["text"] for r in blog if r["condition"] == condition and r["id"] in by_id]
        if not texts:
            continue
        s = blog_stats(texts)
        print(f"{condition:11} {s['n']:2} {s['mean_words']:5} {s['median_words']:3} {s['sentences']:5} {s['mean_sentence']:7} {s['question_pct']:4} {s['exclamation']:3} {s['em_dash']:6} {s['banned']:6}")
        report["blog_conditions"][condition] = s

    flags = []
    for g in gens:
        if g.get("error"):
            flags.append((g["id"], "error", g["error"][:100]))
        elif not g.get("text"):
            flags.append((g["id"], "empty", ""))
        elif g.get("preamble"):
            flags.append((g["id"], "preamble", g["text"][:80]))
        elif BANNED.search(g.get("text", "")):
            flags.append((g["id"], "banned", BANNED.search(g["text"]).group(0)))
    if flags:
        print(f"\nflags ({len(flags)})")
        for row in flags[:20]:
            print(" ", row)

    report["flags"] = flags
    (run / "auto_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(f"\nwrote {run / 'auto_report.json'}")


if __name__ == "__main__":
    main()
