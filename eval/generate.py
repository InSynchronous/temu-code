#!/usr/bin/env python3
"""Generate the baseline samples through the local OpenCode service.

Every test row gets one generation for its assigned condition. Results are
written as JSONL and the run is resumable: rerun with --run to fill gaps.
"""

import argparse
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from link_reader import extract_urls, format_links, read_many
from opencode_client import OpenCode
from prompts import blog_prompt, chat_prompt, load_card, load_profile

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
DATA = EVAL / "data"
LINK_FIELDS = ("url", "ok", "title", "site", "error")
PREAMBLE = re.compile(r"^(sure|here'?s|here is|as an ai|i can'?t|i cannot|i'?m sorry)\b", re.I)


def compact_links(links):
    return [{key: link.get(key, "") for key in LINK_FIELDS} for link in links]


def failed_link(url, exc):
    return {
        "url": url,
        "ok": False,
        "title": "",
        "site": "",
        "description": "",
        "text": "",
        "image": "",
        "error": str(exc)[:200],
    }


def fetch_links(rows, workers=4):
    """Read up to three links per chat row, one thread per row.

    Returns {row_id: [link, ...]}. Rows without URLs are absent. A failed fetch
    becomes an unreadable link instead of raising.
    """
    wanted = {}
    for row in rows:
        urls = extract_urls(
            [c.get("text", "") for c in row.get("context") or []], limit=3
        )
        if urls:
            wanted[row["id"]] = urls
    if not wanted:
        print("links  0 rows with urls")
        return {}
    found = {}
    with ThreadPoolExecutor(max_workers=min(workers, len(wanted))) as pool:
        futures = {
            pool.submit(read_many, urls, 3): row_id
            for row_id, urls in wanted.items()
        }
        for future in as_completed(futures):
            row_id = futures[future]
            try:
                found[row_id] = future.result()
            except Exception as exc:  # noqa: BLE001
                found[row_id] = [failed_link(url, exc) for url in wanted[row_id]]
    count = sum(len(links) for links in found.values())
    print(f"links  {len(wanted)} rows with urls, {count} fetched")
    return found


def clean_chat_messages(text, max_messages=3):
    text = text.strip()
    text = re.sub(r"^```[a-z]*\n?", "", text)
    text = re.sub(r"\n?```$", "", text)
    text = text.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    messages = []
    for line in lines:
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", line)
        line = re.sub(r"^(Ahsan|me)\s*:\s*", "", line, flags=re.I)
        line = line.strip().strip('"').strip("'")
        line = re.sub(r"\s+", " ", line).strip()
        if line:
            messages.append(line)
    return messages[:max_messages]


def clean_chat(text):
    messages = clean_chat_messages(text, 1)
    return messages[0] if messages else ""


def clean_blog(text):
    text = text.strip()
    text = re.sub(r"^```[a-z]*\n", "", text)
    text = re.sub(r"\n```$", "", text)
    text = re.sub(r"^#+\s*.*$", "", text, flags=re.M)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    text = paragraphs[0] if paragraphs else ""
    text = re.sub(r"\s+", " ", text).strip()
    return text.strip('"').strip("'")


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).open()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", type=Path, help="existing run directory to resume")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, help="only run the first N items (debug)")
    ap.add_argument("--retry-errors", action="store_true")
    ap.add_argument("--no-links", dest="links", action="store_false",
                    help="do not fetch URLs found in chat contexts")
    args = ap.parse_args()

    chat_test = load_jsonl(DATA / "chat_test.jsonl")
    blog_test = load_jsonl(DATA / "blog_test.jsonl")
    chat_few = {}
    for path in DATA.glob("chat_fewshot_*.json"):
        friend = path.stem.removeprefix("chat_fewshot_")
        chat_few[friend] = json.loads(path.read_text())
    if not chat_few:
        fallback = json.loads((DATA / "chat_fewshot.json").read_text())
        friends = {row["conversation"] for row in chat_test}
        chat_few = {
            friend: [ex for ex in fallback if ex["conversation"] == friend]
            for friend in friends
        }
    profiles = {friend: load_profile(friend) for friend in chat_few}
    blog_few = json.loads((DATA / "blog_fewshot.json").read_text())
    chat_card = load_card("chat")
    blog_card = load_card("blog")

    tasks = []
    for row in chat_test:
        friend = row["conversation"]
        tasks.append({
            "id": row["id"],
            "mode": "chat",
            "condition": row["condition"],
            "source": friend,
            "friend": friend,
            "row": row,
        })
    for row in blog_test:
        tasks.append({
            "id": row["id"],
            "mode": "blog",
            "condition": row["condition"],
            "source": row["post"],
            "row": row,
        })

    if args.run:
        run_dir = args.run
    else:
        run_dir = EVAL / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    copies = ["chat_test.jsonl", "blog_test.jsonl", "chat_fewshot.json", "blog_fewshot.json"]
    copies += [p.name for p in DATA.glob("chat_fewshot_*.json")]
    for name in dict.fromkeys(copies):
        (run_dir / name).write_bytes((DATA / name).read_bytes())

    output = run_dir / "generations.jsonl"
    done = {}
    if output.exists():
        for row in load_jsonl(output):
            if row.get("error") and args.retry_errors:
                continue
            done[(row["id"], row["mode"])] = row
    tasks = [t for t in tasks if (t["id"], t["mode"]) not in done]
    if args.limit:
        tasks = tasks[: args.limit]

    links = {}
    if args.links:
        links = fetch_links([t["row"] for t in tasks if t["mode"] == "chat"], args.workers)
    for task in tasks:
        row = task.pop("row")
        if task["mode"] == "chat":
            friend = task["friend"]
            row_links = links.get(task["id"], [])
            task["links"] = compact_links(row_links)
            prompt, meta = chat_prompt(
                row, task["condition"], chat_card, chat_few.get(friend, []),
                profiles.get(friend), link_block=format_links(row_links),
            )
        else:
            prompt, meta = blog_prompt(row, task["condition"], blog_card, blog_few)
        task["prompt"] = prompt
        task["meta"] = meta

    manifest = {
        "started": datetime.now().isoformat(timespec="seconds"),
        "model": None,
        "agent": None,
        "run": str(run_dir),
        "links": args.links,
        "tasks": len(tasks) + len(done),
        "new": len(tasks),
    }
    print(f"run {run_dir}")
    print(f"tasks {len(tasks)} ({len(done)} already done)")

    client = OpenCode()
    manifest["model"] = client.model
    manifest["agent"] = client.agent
    warm = client.warmup()
    print(f"warmup {warm}")
    if not warm["ok"]:
        raise SystemExit("voice agent did not answer the warmup prompt")

    local = threading.local()
    sessions, sessions_lock = [], threading.Lock()

    def session():
        if not hasattr(local, "name"):
            local.name = str(threading.get_ident())
        if not hasattr(local, "id"):
            local.id = client.create_session(f"voice-{local.name}")
            with sessions_lock:
                sessions.append(local.id)
        return local.id

    def work(task):
        sid = session()
        try:
            result = client.generate(sid, task["prompt"])
        except Exception as exc:  # noqa: BLE001
            return task, {"error": str(exc)}
        raw = result["text"]
        cleaned = clean_chat(raw) if task["mode"] == "chat" else clean_blog(raw)
        return task, {
            "text_raw": raw,
            "text": cleaned,
            "tokens": result["tokens"],
            "elapsed_ms": result["elapsed_ms"],
            "preamble": bool(PREAMBLE.match(cleaned)),
            **task["meta"],
        }

    lock = threading.Lock()
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {}
        for i, task in enumerate(tasks):
            futures[pool.submit(work, task)] = task
        for n, future in enumerate(as_completed(futures), 1):
            task, extra = future.result()
            record = {
                "id": task["id"],
                "mode": task["mode"],
                "condition": task["condition"],
                "source": task["source"],
                "friend": task.get("friend"),
                "prompt": task["prompt"],
                **extra,
            }
            if task["mode"] == "chat":
                record["links"] = task["links"]
            with lock:
                with output.open("a") as f:
                    f.write(json.dumps(record, ensure_ascii=False) + "\n")
                preview = (extra.get("text") or extra.get("error") or "")[:70]
                print(f"[{n}/{len(tasks)}] {record['id']} {record['condition']}: {preview}")

    for sid in sessions:
        client.archive(sid)
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"done in {time.time() - started:.1f}s")
    print(f"wrote {output}")


if __name__ == "__main__":
    main()
