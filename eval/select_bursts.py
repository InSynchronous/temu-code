#!/usr/bin/env python3
"""Pick two real multi-message bursts per friend for the practice prompt."""

import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data/discord/raw/full"
OUT = ROOT / "eval/data"
ME = "848254459409596496"

SIGNATURES = {
    "tomatofu": "vulkan shader render raytracer voxel kernel assembly compiler memory pointer thread mutex gpu ml neural classifier dataset inference token agent mcp opsec nimish drone limelight hackathon",
    "roger": "leetcode cp codeforces usaco amc aime usamo mop mathcounts ap calc precalc spring java wpilib frc swerve sat ela politics asians xi",
    "pivonka": "pipette ot-2 opentron abnova vacuum manifold gantry corexy gcode parts price 15k 25k ebay vendor retrofit clone kit flex",
    "mynameisegg": "barr mx quotation explication author permissions reflection ela essay quote dhruv seth jun tita zombie pronouns xe xyr vm mdm securley",
    "imnotthatsmart": "frc frcledger hcb grant grants ysws team season money buy purchase finance budget outreach sponsor robot lm3 tags website bot github repo org hardware software electrical orangepi throttle",
}


def hits(text, friend):
    lowered = text.lower()
    return sum(
        len(re.findall(r"\b" + re.escape(term) + r"\b", lowered))
        for term in SIGNATURES.get(friend, "").split()
    )


def main():
    OUT.mkdir(exist_ok=True)
    selected = {}
    for path in sorted(RAW.glob("dm-*.json")):
        friend = path.stem.removeprefix("dm-")
        msgs = json.load(open(path))["messages"]
        candidates = []
        i = 0
        while i < len(msgs):
            if msgs[i]["author"]["id"] != ME or not (msgs[i]["content"] or "").strip():
                i += 1
                continue
            j, run = i, []
            while j < len(msgs) and msgs[j]["author"]["id"] == ME and len(run) < 3:
                text = (msgs[j]["content"] or "").strip()
                if not text:
                    break
                run.append(text)
                j += 1
            if 2 <= len(run) <= 3:
                words = [len(x.split()) for x in run]
                context = msgs[max(0, i - 3):i]
                has_them = any(m["author"]["id"] != ME for m in context)
                usable = all(1 <= w <= 15 for w in words) and sum(words) <= 30
                no_media = all((m["content"] or "").strip() for m in context)
                if has_them and usable and no_media:
                    score = hits(" ".join(run), friend) * 3
                    score += 3 if len(run) == 3 else 0
                    score -= abs(sum(words) - 12)
                    candidates.append((score, len(run), run, context))
            i = max(j, i + 1)

        picked = []
        for want in (3, 2):
            options = [c for c in candidates if c[1] == want]
            options.sort(key=lambda c: (-c[0], c[2]))
            if options:
                picked.append(options[0])
        if len(picked) < 2:
            for candidate in sorted(candidates, key=lambda c: -c[0]):
                if candidate not in picked:
                    picked.append(candidate)
                    break
        selected[friend] = [{
            "conversation": friend,
            "context": [{
                "role": "me" if m["author"]["id"] == ME else "them",
                "text": (m["content"] or "").strip(),
            } for m in context],
            "burst": run,
        } for _, _, run, context in picked]

        payload = selected[friend]
        (OUT / f"chat_bursts_{friend}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        print(f"{friend:16} {len(payload)} bursts")
        for item in payload:
            print("  ", item["burst"])

    print("wrote", len(selected), "files")


if __name__ == "__main__":
    main()
