#!/usr/bin/env python3
"""Pick the held-out chat and blog examples for the prompt baseline.

Chat test rows are real reply pairs from Dec 1-11, 2026, split into three
length buckets and five conditions. The greedy selector currently yields 25
rows (8 short, 9 medium, 8 long; 5 per conversation; 5 per condition) and
6 few-shot examples per friend from before Dec 1. Selection is deterministic;
--seed is accepted but unused.

Blog test rows are real paragraphs from the four posts. Examples for a test
paragraph come from the other three posts.
"""

import argparse
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
CORPUS = ROOT / "data/discord/corpus/pairs.jsonl"
POSTS = ROOT / "data/blog/posts"

CHAT_CONDITIONS = ["raw", "card", "card_last", "fewshot", "retrieved"]
BLOG_CONDITIONS = ["raw", "card", "fewshot"]
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
PLACEHOLDER = re.compile(r"^\[(media|mention|emoji)\]$")

SIGNATURES = {
    "tomatofu": "vulkan shader render raytracer voxel kernel assembly compiler memory pointer thread mutex gpu ml neural classifier dataset inference token agent mcp opsec nimish drone limelight hackathon",
    "roger": "leetcode cp codeforces usaco amc aime usamo mop mathcounts ap calc precalc spring java wpilib frc swerve sat ela politics asians xi",
    "pivonka": "pipette ot-2 opentron abnova vacuum manifold gantry corexy gcode parts price 15k 25k ebay vendor retrofit clone kit flex",
    "mynameisegg": "barr mx quotation explication author permissions reflection ela essay quote dhruv seth jun tita zombie pronouns xe xyr vm mdm securley",
}


def signature_hits(text, friend):
    terms = SIGNATURES.get(friend, "")
    lowered = text.lower()
    return sum(
        len(re.findall(r"\b" + re.escape(term) + r"\b", lowered))
        for term in terms.split()
    )


def word_bucket(n):
    if 2 <= n <= 5:
        return "short"
    if 6 <= n <= 12:
        return "medium"
    if 13 <= n <= 40:
        return "long"
    return None


def has_placeholder(row):
    return any(PLACEHOLDER.match(c["text"]) for c in row["context"])


def context_key(row):
    return tuple(c["text"].lower() for c in row["context"])


def select_test_rows(pool, total=30):
    """Greedy pick up to total, capped at 10 per length bucket and 8 per
    conversation, with no leaks. The current pool yields 25 rows.

    Two rows in the same conversation must be 24 hours apart, and no row's
    context may contain another row's real reply. Without that, one eval item
    hands the grader (and the model) the answer to another.
    """
    from datetime import datetime

    def stamp(row):
        return datetime.fromisoformat(row["ts"]).timestamp()

    buckets, convs = Counter(), Counter()
    selected, times = [], defaultdict(list)
    selected_replies = set()

    def leaks(row):
        if any(c["text"].lower() in selected_replies for c in row["context"]):
            return True
        return any(
            c["text"].lower() == row["reply"].lower()
            for other in selected for c in other["context"]
        )

    def near(row, hours):
        return any(abs(stamp(row) - t) < hours * 3600 for t in times[row["conversation"]])

    for hours in (48, 24, 6, 1, 0):
        while len(selected) < total:
            best, best_score = None, -1
            for row in pool:
                if row in selected or buckets[row["bucket"]] >= 10 or convs[row["conversation"]] >= 8:
                    continue
                if hours and near(row, hours):
                    continue
                if leaks(row):
                    continue
                score = 100 - 10 * buckets[row["bucket"]] - 5 * convs[row["conversation"]]
                score += 3 if row["words"] <= 12 else 0
                if score > best_score:
                    best, best_score = row, score
            if best is None:
                break
            selected.append(best)
            buckets[best["bucket"]] += 1
            convs[best["conversation"]] += 1
            times[best["conversation"]].append(stamp(best))
            selected_replies.add(best["reply"].lower())

    return selected


def select_friend_examples(pool, friend, n=6):
    """Six examples for one friend, with a length and topic mix."""
    rows = sorted((r for r in pool if r["conversation"] == friend), key=lambda r: r["ts"])
    targets = {"short": 2, "medium": 2, "long": 2}
    buckets = Counter()
    selected, sig_n, emoji_n, burst_n = [], 0, 0, 0

    while len(selected) < n and len(selected) < len(rows):
        best, best_score = None, -10**9
        for row in rows:
            if row in selected:
                continue
            if row["burst"] and burst_n >= 2:
                continue
            text = " ".join(c["text"] for c in row["context"]) + " " + row["reply"]
            has_sig = signature_hits(text, friend) > 0
            score = 0
            score += 30 if buckets[row["bucket"]] < targets[row["bucket"]] else 0
            score += 25 if has_sig and sig_n < 2 else 0
            score += 10 if row["emoji"] and emoji_n < 1 else 0
            score += 5 if 3 <= row["words"] <= 8 else 0
            score -= max(0, row["words"] - 12)
            if score > best_score:
                best, best_score = row, score
        if best is None:
            break
        selected.append(best)
        buckets[best["bucket"]] += 1
        text = " ".join(c["text"] for c in best["context"]) + " " + best["reply"]
        sig_n += 1 if signature_hits(text, friend) > 0 else 0
        emoji_n += best["emoji"]
        burst_n += best["burst"]

    return selected


def select_chat(seed):
    # seed is unused; the greedy selection below is deterministic.
    rows = [json.loads(line) for line in CORPUS.open()]
    test_pool, few_pool = [], []
    seen_replies, seen_few = set(), set()

    cutoff = "2026-12-01"
    for row in rows:
        words = len(row["reply"].split())
        bucket = word_bucket(words)
        if (
            not row.get("prompt")
            or bucket is None
            or len(row["context"]) < 2
            or len(re.findall(r"[A-Za-z]", row["reply"])) < 2
            or any(PLACEHOLDER.match(c["text"]) for c in row["context"])
            or row["reply"].lower() in seen_replies
        ):
            continue
        row["bucket"] = bucket
        row["words"] = words
        row["emoji"] = bool(EMOJI.search(row["reply"]))
        row["burst"] = row["context"][-1]["role"] == "me"

        if row["ts"] >= cutoff:
            seen_replies.add(row["reply"].lower())
            test_pool.append(row)
        elif words <= 25 and row["reply"].lower() not in seen_few:
            seen_few.add(row["reply"].lower())
            few_pool.append(row)

    # Cap at 30 before constraints (10 per length bucket, at most eight per
    # conversation); the current corpus yields 25 rows. No overlapping
    # contexts or leaked replies.
    test = select_test_rows(test_pool, 30)
    if len(test) < 30:
        print(f"warning: only {len(test)} chat test rows", file=sys.stderr)

    # Cycle conditions inside each bucket so every condition sees each length.
    test.sort(key=lambda r: (r["bucket"], r["conversation"], r["ts"]))
    for i, row in enumerate(test):
        row["condition"] = CHAT_CONDITIONS[i % len(CHAT_CONDITIONS)]
    test = test[:30]
    test.sort(key=lambda r: r["ts"])
    for i, row in enumerate(test, 1):
        row["id"] = f"chat-{i:03d}"

    test_contexts = {context_key(r) for r in test}
    test_replies = {r["reply"].lower() for r in test}
    few_pool = [
        r for r in few_pool
        if context_key(r) not in test_contexts and r["reply"].lower() not in test_replies
    ]
    friend_examples = {}
    for friend in sorted({r["conversation"] for r in few_pool}):
        examples = select_friend_examples(few_pool, friend, 6)
        friend_examples[friend] = examples
        if len(examples) < 6:
            print(f"warning: only {len(examples)} examples for {friend}", file=sys.stderr)

    for examples in friend_examples.values():
        for row in examples:
            row.pop("emoji", None)
            row.pop("burst", None)
    for row in test:
        row.pop("emoji", None)
        row.pop("burst", None)

    EVAL.joinpath("data").mkdir(exist_ok=True)
    with EVAL.joinpath("data/chat_test.jsonl").open("w") as f:
        for row in test:
            f.write(json.dumps({
                "id": row["id"],
                "conversation": row["conversation"],
                "ts": row["ts"],
                "bucket": row["bucket"],
                "condition": row["condition"],
                "words": row["words"],
                "context": row["context"],
                "reply": row["reply"],
            }, ensure_ascii=False) + "\n")

    for friend, examples in friend_examples.items():
        payload = [{
            "conversation": row["conversation"],
            "ts": row["ts"],
            "context": row["context"],
            "reply": row["reply"],
        } for row in examples]
        EVAL.joinpath(f"data/chat_fewshot_{friend}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        )

    selected = [row for friend in sorted(friend_examples) for row in friend_examples[friend]]
    EVAL.joinpath("data/chat_fewshot.json").write_text(
        json.dumps([{
            "conversation": row["conversation"],
            "ts": row["ts"],
            "context": row["context"],
            "reply": row["reply"],
        } for row in selected], ensure_ascii=False, indent=2) + "\n"
    )

    print(f"chat test: {len(test)}")
    print("  buckets:", dict(Counter(r["bucket"] for r in test)))
    print("  conditions:", dict(Counter(r["condition"] for r in test)))
    print("  conversations:", dict(Counter(r["conversation"] for r in test)))
    print(f"chat few-shot: {len(selected)} total")
    for friend, examples in friend_examples.items():
        print(
            f"  {friend:12} {len(examples)} examples  "
            f"buckets {dict(Counter(r['bucket'] for r in examples))}  "
            f"emoji {sum(1 for r in examples if EMOJI.search(r['reply']))}  "
            f"bursts {sum(1 for r in examples if r['context'][-1]['role'] == 'me')}"
        )
    return test, selected


def load_blog_module():
    spec = importlib.util.spec_from_file_location("blog_corpus", ROOT / "tools/blog_corpus.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def select_blog():
    bc = load_blog_module()
    posts = []
    for path in sorted(POSTS.glob("*.md")):
        meta, body = bc.split_frontmatter(path.read_text())
        paragraphs, _, _ = bc.extract(body)
        title = meta.get("title") or path.stem
        posts.append({
            "post": path.stem,
            "title": title,
            "paragraphs": paragraphs,
        })

    selected = []
    for post in posts:
        candidates = [
            i for i, p in enumerate(post["paragraphs"])
            if i >= 2 and 25 <= len(p.split()) <= 85 and "Image:" not in p
        ]
        if len(candidates) < 3:
            continue
        chosen = [candidates[0], candidates[len(candidates) // 2], candidates[-1]]
        # Keep the three apart so their contexts do not overlap the target.
        for a, b in zip(chosen, chosen[1:]):
            if b - a < 3:
                alt = [i for i in candidates if a + 3 <= i and i not in chosen]
                if alt:
                    chosen[chosen.index(b)] = alt[0]
        for i in sorted(set(chosen)):
            selected.append({
                "post": post["post"],
                "title": post["title"],
                "index": i,
                "context": post["paragraphs"][max(0, i - 2):i],
                "paragraph": post["paragraphs"][i],
            })

    selected.sort(key=lambda r: (r["post"], r["index"]))
    for i, row in enumerate(selected):
        row["condition"] = BLOG_CONDITIONS[i % len(BLOG_CONDITIONS)]
        row["id"] = f"blog-{i + 1:03d}"
        row["words"] = len(row["paragraph"].split())

    # Two examples per post, not the selected paragraphs and not adjacent.
    examples = []
    for post in posts:
        chosen = {r["index"] for r in selected if r["post"] == post["post"]}
        candidates = [
            i for i, p in enumerate(post["paragraphs"])
            if i >= 2 and 25 <= len(p.split()) <= 80
            and i not in chosen
            and all(abs(i - c) >= 2 for c in chosen)
            and "Image:" not in p
        ]
        for i in candidates[:2]:
            examples.append({
                "post": post["post"],
                "title": post["title"],
                "context": post["paragraphs"][max(0, i - 2):i],
                "paragraph": post["paragraphs"][i],
            })

    with EVAL.joinpath("data/blog_test.jsonl").open("w") as f:
        for row in selected:
            f.write(json.dumps({
                "id": row["id"],
                "post": row["post"],
                "title": row["title"],
                "condition": row["condition"],
                "words": row["words"],
                "context": row["context"],
                "paragraph": row["paragraph"],
            }, ensure_ascii=False) + "\n")
    EVAL.joinpath("data/blog_fewshot.json").write_text(
        json.dumps(examples, ensure_ascii=False, indent=2) + "\n"
    )

    print(f"blog test: {len(selected)}")
    print("  conditions:", dict(Counter(r["condition"] for r in selected)))
    print("  posts:", dict(Counter(r["post"] for r in selected)))
    print(f"blog few-shot: {len(examples)}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42,
                    help="accepted for compatibility; current selection is deterministic")
    args = ap.parse_args()
    select_chat(args.seed)
    select_blog()


if __name__ == "__main__":
    main()
