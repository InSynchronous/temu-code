#!/usr/bin/env python3
"""Pair each real held-out reply with its generated counterpart.

Writes items.json with labels, plus a deterministic A/B side per item. The
server strips the labels before sending anything to the browser.
"""

import argparse
import json
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).open()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    args = ap.parse_args()
    run = args.run

    chat = {r["id"]: r for r in load_jsonl(run / "chat_test.jsonl")}
    blog = {r["id"]: r for r in load_jsonl(run / "blog_test.jsonl")}
    gens = {g["id"]: g for g in load_jsonl(run / "generations.jsonl")}

    items, skipped = [], []
    for rid, row in chat.items():
        gen = gens.get(rid)
        if not gen or not gen.get("text"):
            skipped.append(rid)
            continue
        real, generated = row["reply"], gen["text"]
        if real.strip().lower() == generated.strip().lower():
            skipped.append(rid)
            continue
        side = "A" if random.Random(f"{rid}-side").random() < 0.5 else "B"
        items.append({
            "id": rid,
            "mode": "chat",
            "context": row["context"],
            "links": gen.get("links") or [],
            "optionA": real if side == "A" else generated,
            "optionB": generated if side == "A" else real,
            "real_side": side,
            "condition": row["condition"],
            "bucket": row["bucket"],
            "source": row["conversation"],
            "real_words": len(real.split()),
            "gen_words": len(generated.split()),
            "real": real,
            "generated": generated,
            "generated_raw": gen.get("text_raw"),
        })

    for rid, row in blog.items():
        gen = gens.get(rid)
        if not gen or not gen.get("text"):
            skipped.append(rid)
            continue
        real, generated = row["paragraph"], gen["text"]
        if real.strip().lower() == generated.strip().lower():
            skipped.append(rid)
            continue
        side = "A" if random.Random(f"{rid}-side").random() < 0.5 else "B"
        items.append({
            "id": rid,
            "mode": "blog",
            "context": {"title": row["title"], "previous": row["context"]},
            "optionA": real if side == "A" else generated,
            "optionB": generated if side == "A" else real,
            "real_side": side,
            "condition": f"blog_{row['condition']}",
            "bucket": "paragraph",
            "source": row["post"],
            "real_words": len(real.split()),
            "gen_words": len(generated.split()),
            "real": real,
            "generated": generated,
            "generated_raw": gen.get("text_raw"),
        })

    random.Random(11).shuffle(items)
    for position, item in enumerate(items, 1):
        item["position"] = position

    (run / "items.json").write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n")
    sides = {"A": sum(1 for i in items if i["real_side"] == "A"), "B": sum(1 for i in items if i["real_side"] == "B")}
    print(f"items {len(items)} | real side A/B {sides} | skipped {len(set(skipped))}")
    print("chat", sum(1 for i in items if i["mode"] == "chat"), "blog", sum(1 for i in items if i["mode"] == "blog"))
    print(f"wrote {run / 'items.json'}")


if __name__ == "__main__":
    main()
