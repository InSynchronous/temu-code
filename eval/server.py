#!/usr/bin/env python3
"""Local grading site for the baseline.

Serves the unlabelled items, records votes, and only reveals labels after all
items are graded. Everything stays on this machine.
"""

import argparse
import json
import math
import os
import sys
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
WEB = EVAL / "web"
TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
}


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.open()]


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def binom_p(k, n):
    if n == 0:
        return 1.0
    probs = [math.comb(n, i) * 0.5**n for i in range(n + 1)]
    obs = probs[k]
    return min(1.0, sum(p for p in probs if p <= obs + 1e-12))


def summarize(rows):
    decided = [r for r in rows if r["choice"] in ("A", "B")]
    correct = sum(1 for r in decided if r["correct"])
    n = len(decided)
    acc = correct / n if n else 0.0
    lo, hi = wilson(correct, n)
    return {
        "n": len(rows),
        "decided": n,
        "correct": correct,
        "ties": sum(1 for r in rows if r["choice"] == "tie"),
        "accuracy": round(acc, 4),
        "ci95": [round(lo, 4), round(hi, 4)],
        "p_value": round(binom_p(correct, n), 4) if n else 1.0,
    }


class Handler(BaseHTTPRequestHandler):
    run = None
    items = None
    public = None
    votes_path = None
    votes = None

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} {fmt % args}")

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status, message):
        self.send_json({"error": message}, status)

    def send_static(self, path):
        file = (WEB / path).resolve()
        if not str(file).startswith(str(WEB.resolve())) or not file.is_file():
            self.send_error_json(404, "not found")
            return
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(file.suffix, "application/octet-stream"))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return {}
        return json.loads(self.rfile.read(length) or b"{}")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self.send_static("index.html")
            return
        if path == "/api/items":
            self.send_json({
                "items": self.public,
                "progress": {
                    "voted": len(self.votes),
                    "voted_ids": sorted(self.votes),
                    "total": len(self.items),
                    "complete": len(self.votes) >= len(self.items),
                },
            })
            return
        if path == "/api/results":
            if len(self.votes) < len(self.items) and "force=1" not in self.path:
                self.send_error_json(409, f"not finished: {len(self.items) - len(self.votes)} left")
                return
            self.send_json(self.results())
            return
        if path == "/api/export":
            self.send_json({
                "run": str(self.run),
                "exported": datetime.now().isoformat(timespec="seconds"),
                "items": self.items,
                "votes": list(self.votes.values()),
                "results": self.results(),
            })
            return
        self.send_static(path.lstrip("/"))

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/api/vote":
            try:
                body = self.read_body()
            except ValueError:
                self.send_error_json(400, "invalid json")
                return
            item_id, choice = body.get("id"), body.get("choice")
            if choice not in ("A", "B", "tie"):
                self.send_error_json(400, "choice must be A, B, or tie")
                return
            if item_id not in {item["id"] for item in self.items}:
                self.send_error_json(400, "unknown item")
                return
            vote = {
                "id": item_id,
                "choice": choice,
                "grader": str(body.get("grader") or "anon")[:60],
                "ms": int(body.get("ms") or 0),
                "time": datetime.now().isoformat(timespec="seconds"),
            }
            with self.votes_path.open("a") as f:
                f.write(json.dumps(vote, ensure_ascii=False) + "\n")
            self.votes[item_id] = vote
            self.send_json({
                "ok": True,
                "progress": {
                    "voted": len(self.votes),
                    "total": len(self.items),
                    "complete": len(self.votes) >= len(self.items),
                },
            })
            return
        if path == "/api/reset":
            body = self.read_body()
            if body.get("confirm") != "reset":
                self.send_error_json(400, "send {\"confirm\":\"reset\"}")
                return
            if self.votes_path.exists():
                self.votes_path.unlink()
            self.votes.clear()
            self.send_json({"ok": True})
            return
        self.send_error_json(404, "not found")

    def results(self):
        return build_results(self.items, self.votes)


def build_results(items, votes):
    review = []
    for item in items:
        vote = votes.get(item["id"])
        choice = vote["choice"] if vote else None
        review.append({
            "id": item["id"],
            "position": item["position"],
            "mode": item["mode"],
            "condition": item["condition"],
            "bucket": item["bucket"],
            "source": item["source"],
            "real_side": item["real_side"],
            "choice": choice,
            "correct": choice == item["real_side"],
            "optionA": item["optionA"],
            "optionB": item["optionB"],
            "real": item["real"],
            "generated": item["generated"],
        })

    def group(key):
        out = {}
        for value in sorted({str(r[key]) for r in review}):
            rows = [r for r in review if str(r[key]) == value]
            out[value] = summarize(rows)
        return out

    overall = summarize(review)
    if overall["decided"] == 0:
        verdict = "no votes yet"
    elif overall["p_value"] <= 0.05 and overall["accuracy"] >= 0.65:
        verdict = "detectable: the grader can tell the real one apart"
    elif overall["accuracy"] >= 0.6:
        verdict = "weak signal: better than chance, not decisive"
    elif overall["accuracy"] <= 0.4:
        verdict = "inverted: the grader is picking the clone, check the labels"
    else:
        verdict = "at chance: the clone is hard to distinguish"

    return {
        "overall": overall,
        "verdict": verdict,
        "by_condition": group("condition"),
        "by_mode": group("mode"),
        "by_bucket": group("bucket"),
        "items": review,
    }


def latest_run():
    runs = sorted(
        (p.parent for p in (EVAL / "runs").glob("*/items.json")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not runs:
        raise SystemExit("No runs with items.json. Run build_items.py first.")
    return runs[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path)
    ap.add_argument("--port", type=int, default=int(os.environ.get("EVAL_PORT", "8787")))
    args = ap.parse_args()

    run = args.run or latest_run()
    items = json.loads((run / "items.json").read_text())
    Handler.run = run
    Handler.items = items
    Handler.public = [
        {
            k: item.get(k)
            for k in ("id", "mode", "context", "links", "optionA", "optionB", "position")
        }
        for item in items
    ]
    Handler.votes_path = run / "votes.jsonl"
    Handler.votes = {}
    for vote in load_jsonl(Handler.votes_path):
        Handler.votes[vote["id"]] = vote

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"run    {run}")
    print(f"items  {len(items)}")
    print(f"votes  {len(Handler.votes)}")
    print(f"open   http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
