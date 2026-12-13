#!/usr/bin/env python3
"""Print the grading results for a run, and save them as results.json."""

import argparse
import json
from pathlib import Path

from server import build_results, load_jsonl


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", type=Path)
    ap.add_argument("--json", action="store_true", help="print the full JSON")
    args = ap.parse_args()

    run = args.run
    items = json.loads((run / "items.json").read_text())
    votes = {}
    for vote in load_jsonl(run / "votes.jsonl"):
        votes[vote["id"]] = vote
    results = build_results(items, votes)
    (run / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return

    overall = results["overall"]
    print(f"run {run}")
    print(
        f"overall: {overall['correct']}/{overall['decided']} decided, "
        f"{overall['accuracy'] * 100:.1f}% accurate, {overall['ties']} ties"
    )
    lo, hi = overall["ci95"]
    print(f"95% CI {lo * 100:.0f}-{hi * 100:.0f}%, p={overall['p_value']:.4g}")
    print(results["verdict"])

    for title, key in (("condition", "by_condition"), ("mode", "by_mode"), ("bucket", "by_bucket")):
        print(f"\n{title}")
        for name, s in results[key].items():
            print(
                f"  {name:12} {s['correct']:2}/{s['decided']:2}  "
                f"{s['accuracy'] * 100:5.1f}%  ties {s['ties']}"
            )
    print(f"\nwrote {run / 'results.json'}")


if __name__ == "__main__":
    main()
