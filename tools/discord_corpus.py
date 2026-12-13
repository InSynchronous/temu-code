#!/usr/bin/env python3
"""
Build a writing-style corpus from a Discord export.

Three sources:

  package   the official "Request my data" download (zip or extracted folder).
            Contains only messages you sent, so no author filtering needed.

  dce       a single DiscordChatExporter JSON file. Contains the whole
            conversation, so this script keeps just your messages and pairs
            each of your replies with the messages before it.

  combined  a directory of DiscordChatExporter JSON files, one per DM. Writes
            per-conversation folders plus the aggregate files used for
            training: messages.jsonl, all-your-messages.txt, pairs.jsonl.

Examples:

  python3 discord_corpus.py package ~/Downloads/package.zip --list
  python3 discord_corpus.py package ~/Downloads/package.zip --channel 123456789 --out corpus
  python3 discord_corpus.py dce dm-with-someone.json --out corpus
  python3 discord_corpus.py combined data/discord/raw/full --out data/discord/corpus

Pair rows carry up to --context previous messages, not just one, so replies in
a burst (several messages of yours in a row) stay in the data. A context walk
stops at a gap longer than --max-gap-hours. Messages with no text (attachments,
custom emoji) appear in context as [media] / [emoji] / [mention], since the
export does not include attachment metadata.
"""

import argparse
import csv
import io
import json
import re
import statistics
import sys
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

URL_ONLY = re.compile(r"^https?://\S+$")
MENTION = re.compile(r"<@[!&]?\d+>")
CHANNEL = re.compile(r"<#\d+>")
CUSTOM_EMOJI = re.compile(r"<a?:[A-Za-z0-9_]+:\d+>")
TIMESTAMP_TAG = re.compile(r"<t:\d+(?::[A-Za-z])?>")


# ---------------------------------------------------------------- package data

def package_members(path):
    """Return {channel_id: member_name} for every messages.csv in the export."""
    members = {}
    if path.is_dir():
        for f in path.rglob("messages.csv"):
            m = re.search(r"c(\d+)$", f.parent.name)
            if m:
                members[m.group(1)] = f
        return members

    zf = zipfile.ZipFile(path)
    for name in zf.namelist():
        m = re.search(r"messages/c(\d+)/messages\.csv$", name)
        if m:
            members[m.group(1)] = name
    return members


def read_member(path, ref):
    if isinstance(ref, Path):
        return ref.read_text(encoding="utf-8-sig", errors="replace")
    with zipfile.ZipFile(path) as zf:
        return zf.read(ref).decode("utf-8-sig", errors="replace")


def read_index(path):
    """messages/index.json, tolerant of shape changes."""
    names = {}
    if path.is_dir():
        candidates = list(path.rglob("messages/index.json"))
        if not candidates:
            return names
        raw = candidates[0].read_text(encoding="utf-8")
    else:
        with zipfile.ZipFile(path) as zf:
            hits = [n for n in zf.namelist() if n.endswith("messages/index.json")]
            if not hits:
                return names
            raw = zf.read(hits[0]).decode("utf-8-sig")

    data = json.loads(raw)
    entries = data.values() if isinstance(data, dict) else data
    for e in entries:
        if not isinstance(e, dict):
            continue
        cid = str(e.get("id") or "")
        label = e.get("name")
        recipients = e.get("recipients") or []
        if not label and recipients:
            label = ", ".join(str(r) for r in recipients)
        if cid:
            names[cid] = label or ""
    return names


def parse_package_csv(text):
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return []
    fields = {f.lower(): f for f in reader.fieldnames}
    text_col = next((fields[k] for k in ("contents", "content", "text") if k in fields), None)
    time_col = next((fields[k] for k in ("timestamp", "date") if k in fields), None)
    if not text_col:
        return []
    out = []
    for row in reader:
        out.append({
            "text": row.get(text_col) or "",
            "ts": row.get(time_col) or "" if time_col else "",
        })
    return out


def load_package(path, channel):
    members = package_members(path)
    if not members:
        sys.exit("No messages.csv found. Point this at the folder or zip Discord sent you.")

    rows = {cid: parse_package_csv(read_member(path, ref)) for cid, ref in members.items()}

    if channel is None:
        index = read_index(path)
        print(f"{len(rows)} conversations in this export\n")
        print(f"{'channel id':>20}  {'msgs':>6}  {'last message':<24}  preview")
        order = sorted(rows, key=lambda c: max((r["ts"] for r in rows[c]), default=""), reverse=True)
        for cid in order:
            msgs = rows[cid]
            last = max((r["ts"] for r in msgs), default="")[:19]
            preview = next((r["text"] for r in msgs if r["text"].strip()), "")
            preview = re.sub(r"\s+", " ", preview)[:60]
            label = index.get(cid, "")
            print(f"{cid:>20}  {len(msgs):>6}  {last:<24}  {label or preview}")
        print("\nPick one with --channel <id>")
        return None

    if channel not in rows:
        sys.exit(f"Channel {channel} not in this export. Run with --list to see them.")
    return rows[channel]


# ------------------------------------------------------ DiscordChatExporter

def conversation_name(path):
    name = Path(path).stem
    return name[3:] if name.startswith("dm-") else name


def parse_dce(data, me=None, announce=True):
    raw = data.get("messages") or []
    msgs = []
    for m in raw:
        a = m.get("author") or {}
        msgs.append({
            "text": m.get("content") or "",
            "ts": m.get("timestamp") or "",
            "author_id": str(a.get("id") or ""),
            "author": a.get("nickname") or a.get("name") or "?",
        })

    if not msgs:
        sys.exit("No messages in that JSON file.")

    if me is None:
        counts = Counter(m["author_id"] for m in msgs)
        me = counts.most_common(1)[0][0]
        if announce:
            who = next((m["author"] for m in msgs if m["author_id"] == me), "?")
            print(f"Inferred your account id {me} ({who}). Use --me <id> if that's wrong.\n")

    for m in msgs:
        m["mine"] = m["author_id"] == me
    return msgs


def load_dce(path, me):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return parse_dce(data, me)


def load_dce_dir(path, me):
    """Load every *.json in a directory. Infer --me once across all of them."""
    files = sorted(Path(path).glob("*.json"))
    if not files:
        sys.exit(f"No JSON files in {path}.")

    dumps = {}
    for f in files:
        dumps[f] = json.loads(f.read_text(encoding="utf-8"))

    if me is None:
        counts = Counter()
        for data in dumps.values():
            for m in data.get("messages") or []:
                a = m.get("author") or {}
                counts[str(a.get("id") or "")] += 1
        me = counts.most_common(1)[0][0]
        who = next(
            ((m.get("author") or {}).get("name") or "?"
             for data in dumps.values() for m in data.get("messages") or []
             if str((m.get("author") or {}).get("id")) == me),
            "?",
        )
        print(f"Inferred your account id {me} ({who}). Use --me <id> if that's wrong.\n")

    convs = {}
    for f, data in dumps.items():
        convs[conversation_name(f)] = parse_dce(data, me, announce=False)
    return convs


# ------------------------------------------------------------------ cleaning

def clean(text):
    text = text.replace("\u200b", "").replace("\ufeff", "")
    text = MENTION.sub("", text)
    text = CHANNEL.sub("", text)
    text = CUSTOM_EMOJI.sub("", text)
    text = TIMESTAMP_TAG.sub("", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"[ \t]*\n[ \t]*", " ", text)
    return text.strip()


def keep(text, min_chars, drop_urls):
    if len(text) < min_chars:
        return False
    if drop_urls and URL_ONLY.match(text):
        return False
    return True


def context_text(raw):
    """Text for a context slot. Falls back to a factual placeholder."""
    t = clean(raw or "")
    if t:
        return t
    raw = (raw or "").strip()
    if not raw:
        return "[media]"
    if CUSTOM_EMOJI.search(raw):
        return "[emoji]"
    if MENTION.search(raw) or CHANNEL.search(raw) or TIMESTAMP_TAG.search(raw):
        return "[mention]"
    return "[media]"


# ------------------------------------------------------------------ building

def write_corpus(messages, out_dir, min_chars, drop_urls):
    out_dir.mkdir(parents=True, exist_ok=True)

    mine = [m for m in messages if m.get("mine", True)]
    seen, kept = set(), []
    for m in mine:
        t = clean(m["text"])
        if not keep(t, min_chars, drop_urls):
            continue
        key = t.lower()
        if key in seen:
            continue
        seen.add(key)
        kept.append({"ts": m["ts"], "text": t})

    (out_dir / "your_messages.txt").write_text(
        "\n".join(m["text"] for m in kept) + ("\n" if kept else ""), encoding="utf-8"
    )
    with (out_dir / "your_messages.jsonl").open("w", encoding="utf-8") as f:
        for m in kept:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")

    report = [f"messages kept: {len(kept)} of {len(mine)}"]
    if kept:
        words = [len(m["text"].split()) for m in kept]
        report.append(f"mean words: {statistics.mean(words):.1f}, median: {statistics.median(words):.0f}")
        stamps = sorted(m["ts"][:19] for m in kept if m["ts"])
        if stamps:
            report.append(f"range: {stamps[0]} to {stamps[-1]}")
    print("\n".join(report))
    return kept


def parse_ts(ts):
    try:
        return datetime.fromisoformat(ts)
    except (TypeError, ValueError):
        return None


def session_start(msgs, idx, max_gap):
    """First message of the uninterrupted block that ends at idx."""
    start = idx
    while start > 0:
        a, b = parse_ts(msgs[start - 1]["ts"]), parse_ts(msgs[start]["ts"])
        if a and b and (b - a).total_seconds() > max_gap:
            break
        start -= 1
    return start


def build_context(msgs, idx, max_context, max_gap):
    """Previous messages, newest last, capped at max_context unless a wider
    window is needed to include at least one message from the other person."""
    start = session_start(msgs, idx, max_gap)
    if start == idx:
        # The message you answered came after a long silence; it still counts.
        start = idx - 1
    lo = max(start, idx - max_context)
    window = msgs[lo:idx]
    if window and not any(not m["mine"] for m in window):
        lo = max(start, idx - max_context * 2)
        window = msgs[lo:idx]

    return [
        {"role": "me" if m["mine"] else "them", "text": context_text(m["text"])}
        for m in window
    ]


def build_pairs(messages, conversation, max_context, max_gap, min_chars, drop_urls):
    """One row per message you sent that has something before it."""
    pairs = []
    no_prompt = 0
    for i, m in enumerate(messages):
        if not m.get("mine") or i == 0:
            continue
        reply = clean(m["text"])
        if not keep(reply, min_chars, drop_urls):
            continue
        ctx = build_context(messages, i, max_context, max_gap)
        if not ctx:
            continue
        prompt = next((c["text"] for c in reversed(ctx) if c["role"] == "them"), "")
        if not prompt:
            no_prompt += 1
        pairs.append({
            "conversation": conversation,
            "ts": m["ts"],
            "context": ctx,
            "prompt": prompt,
            "reply": reply,
        })

    if pairs:
        mean_ctx = statistics.mean(len(p["context"]) for p in pairs)
        print(f"pairs: {len(pairs)}, mean context {mean_ctx:.1f} messages")
        if no_prompt:
            print(f"  rows with no message from them in the window: {no_prompt}")
    return pairs


def write_pairs(pairs, out_dir):
    with (out_dir / "pairs.jsonl").open("w", encoding="utf-8") as f:
        for p in pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    print(f"prompt/reply pairs: {len(pairs)}")


def write_transcript(messages, out_dir):
    lines = [f"{m['author']}: {m['text']}" for m in messages if m["text"].strip()]
    (out_dir / "conversation.txt").write_text(
        "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8"
    )


def write_combined(kept_by_conv, pairs, out_dir):
    """Aggregate files: every kept message, unique lines, and all pairs."""
    rows = []
    for conv, kept in kept_by_conv:
        for m in kept:
            rows.append({"ts": m["ts"], "text": m["text"], "conversation": conv})
    rows.sort(key=lambda m: m["ts"])

    with (out_dir / "messages.jsonl").open("w", encoding="utf-8") as f:
        for m in rows:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")

    seen, unique = set(), []
    for m in rows:
        key = m["text"].lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(m["text"])
    (out_dir / "all-your-messages.txt").write_text(
        "\n".join(unique) + ("\n" if unique else ""), encoding="utf-8"
    )

    pairs.sort(key=lambda p: p["ts"])
    with (out_dir / "pairs.jsonl").open("w", encoding="utf-8") as f:
        for p in pairs:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    words = [len(m["text"].split()) for m in rows]
    unique_words = [len(t.split()) for t in unique]
    starts = sorted(m["ts"][:19] for m in rows if m["ts"])
    print(
        f"\ncombined: {len(rows)} messages ({len(unique)} unique), "
        f"{sum(words)} words ({sum(unique_words)} unique)"
    )
    if words:
        print(f"mean words: {statistics.mean(words):.1f}, median: {statistics.median(words):.0f}")
    if starts:
        print(f"range: {starts[0]} to {starts[-1]}")
    print(f"pairs: {len(pairs)} ({len({p['reply'].lower() for p in pairs})} unique replies)")


# --------------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", choices=["package", "dce", "combined"])
    ap.add_argument("path", type=Path)
    ap.add_argument("--channel", help="channel id for the package source")
    ap.add_argument("--me", help="your Discord user id (dce and combined, inferred if omitted)")
    ap.add_argument("--out", type=Path, default=Path("corpus"))
    ap.add_argument("--list", action="store_true", help="list conversations and exit")
    ap.add_argument("--min-chars", type=int, default=2)
    ap.add_argument("--keep-urls", action="store_true", help="keep messages that are just a link")
    ap.add_argument("--context", type=int, default=6, help="max previous messages per pair (default 6)")
    ap.add_argument("--max-gap-hours", type=float, default=6.0,
                    help="stop context at a silence longer than this (default 6)")
    args = ap.parse_args()

    drop_urls = not args.keep_urls

    if args.source == "package":
        messages = load_package(args.path, args.channel)
        if messages is None:
            return
        args.out.mkdir(parents=True, exist_ok=True)
        write_corpus(messages, args.out, args.min_chars, drop_urls)
        print(f"\nwrote {args.out}/")
        return

    if args.source == "dce":
        convs = {conversation_name(args.path): load_dce(args.path, args.me)}
    else:
        convs = load_dce_dir(args.path, args.me)
        args.out.mkdir(parents=True, exist_ok=True)

    kept_by_conv, all_pairs = [], []
    for conv, messages in convs.items():
        out = args.out / conv if args.source == "combined" else args.out
        out.mkdir(parents=True, exist_ok=True)
        print(f"\n{conv}:")
        write_transcript(messages, out)
        kept_by_conv.append((conv, write_corpus(messages, out, args.min_chars, drop_urls)))
        pairs = build_pairs(
            messages, conv, args.context, args.max_gap_hours * 3600,
            args.min_chars, drop_urls,
        )
        write_pairs(pairs, out)
        all_pairs.extend(pairs)

    if args.source == "combined":
        write_combined(kept_by_conv, all_pairs, args.out)

    print(f"\nwrote {args.out}/")


if __name__ == "__main__":
    main()
