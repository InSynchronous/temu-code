#!/usr/bin/env python3
"""Build switchable personality clones from real message history.

A persona is a style card plus measurements and verbatim samples taken from one
person's side of a conversation. The default persona is Ahsan; clones are built
from a Discord export, a live thread, or pasted lines. Nothing here sends a
message. The reply module reads the active persona row at generation time.
"""

import json
import logging
import re
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path

import store
import triage

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "discord" / "raw" / "full"
SELF_ID = "848254459409596496"
log = logging.getLogger("harness.persona")

EMOJI = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F"
    "\U0001F0A0-\U0001F0FF\U0001F100-\U0001F1FF\U0001F200-\U0001F2FF]"
)
CUSTOM_EMOJI = re.compile(r"<a?:[A-Za-z0-9_]+:\d+>")
URL = re.compile(r"https?://\S+")
WORD = re.compile(r"[A-Za-z0-9']+")

STOP = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "do", "for",
    "from", "get", "got", "had", "has", "have", "he", "her", "him", "his",
    "how", "i", "if", "im", "in", "is", "it", "its", "just", "like", "me",
    "my", "no", "not", "of", "on", "or", "our", "out", "she", "so", "that",
    "the", "their", "them", "then", "there", "they", "this", "to", "up", "us",
    "was", "we", "were", "what", "when", "who", "why", "will", "with", "you",
    "your", "u", "ur", "yo", "yea", "yeah", "ok", "okay", "lol", "lmao",
}


def _clean(text):
    text = str(text or "").replace("\u200b", " ").replace("\n", " ")
    text = re.sub(r"<@[!&]?\d+>", " ", text)
    text = re.sub(r"<#\d+>", " ", text)
    text = CUSTOM_EMOJI.sub(" ", text)
    text = URL.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _words(text):
    return WORD.findall(text or "")


def _pct(part, whole):
    return round(100.0 * part / whole, 1) if whole else 0.0


def _pct_round(values):
    return round(100.0 * sum(values) / len(values), 1) if values else 0.0


def _ts(value):
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError):
        return 0.0


def _slug(value):
    return re.sub(r"[^a-z0-9_]+", "_", (value or "").strip().lower()).strip("_")


def catalog():
    """Export files available for cloning, with the other author's count."""
    items = []
    for path in sorted(RAW.glob("*.json")):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        messages = data.get("messages") if isinstance(data, dict) else data
        if not isinstance(messages, list):
            continue
        authors = Counter()
        names = {}
        for message in messages:
            author = message.get("author") or {}
            if author.get("isBot"):
                continue
            ident = str(author.get("id") or "")
            if not ident or ident == SELF_ID:
                continue
            authors[ident] += 1
            names[ident] = author.get("nickname") or author.get("name") or ""
        if not authors:
            continue
        ident, total = authors.most_common(1)[0]
        lane_key = path.stem.replace("dm-", "").replace("-", "_")
        lane = store.lane(lane_key)
        items.append({
            "kind": "export",
            "ref": path.name,
            "lane": lane["key"] if lane else "",
            "name": (lane or {}).get("name") or names.get(ident) or lane_key,
            "messages": total,
        })
    return items


def collect(source, ref="", text=""):
    """Return the target person's messages from one of the three sources."""
    messages = []
    name = ""
    lane_key = ""
    source = (source or "text").strip().lower()
    if source == "export":
        path = RAW / Path(ref).name
        if not path.is_file():
            raise ValueError("export not found")
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise ValueError(f"could not read export: {exc}") from exc
        rows = data.get("messages") if isinstance(data, dict) else data
        if not isinstance(rows, list):
            raise ValueError("export has no messages")
        authors = Counter()
        names = {}
        for message in rows:
            author = message.get("author") or {}
            if author.get("isBot"):
                continue
            ident = str(author.get("id") or "")
            if not ident or ident == SELF_ID:
                continue
            authors[ident] += 1
            names[ident] = author.get("nickname") or author.get("name") or ""
        if not authors:
            raise ValueError("export has no other-person messages")
        ident = authors.most_common(1)[0][0]
        for message in rows:
            author = message.get("author") or {}
            if str(author.get("id") or "") != ident:
                continue
            clean = _clean(message.get("content"))
            if clean:
                messages.append({"text": clean[:600], "ts": message.get("timestamp") or ""})
        lane_key = path.stem.replace("dm-", "").replace("-", "_")
        name = (store.lane(lane_key) or {}).get("name") or names.get(ident) or lane_key
    elif source == "thread":
        rows = store.thread_messages_for(ref, 4000)
        for row in rows:
            if row.get("is_me") or row.get("is_ai"):
                continue
            clean = _clean(row.get("text"))
            if clean:
                messages.append({"text": clean[:600], "ts": row.get("ts") or ""})
        thread_name = (rows[0].get("thread_name") or "") if rows else ""
        lane_key = (
            store.lane_for_name(thread_name)
            or store.lane_for_name(ref)
            or ""
        )
        lane = store.lane(lane_key) if lane_key else None
        name = (lane or {}).get("name") or (rows[0].get("author") if rows else "") or "this person"
    elif source == "text":
        for line in (text or "").splitlines():
            clean = _clean(re.sub(r"^[-*•]\s*", "", line))
            if clean:
                messages.append({"text": clean[:600], "ts": ""})
        name = "this person"
    else:
        raise ValueError("source must be export, thread, or text")
    messages = [m for m in messages if m["text"]]
    if len(messages) < 8:
        raise ValueError("need at least 8 messages from this person to clone a voice")
    return {
        "source": source,
        "ref": Path(ref).name if source == "export" else ref,
        "lane": lane_key,
        "suggested_name": name,
        "messages": messages,
    }


def stats(messages):
    texts = [_clean(m["text"]) for m in messages if _clean(m["text"])]
    total = len(texts)
    lengths = [len(_words(text)) for text in texts]
    emojis = Counter()
    for text in texts:
        for match in EMOJI.findall(text) + CUSTOM_EMOJI.findall(text):
            emojis[match] += 1

    openers = Counter()
    closers = Counter()
    phrases = Counter()
    for text in texts:
        words = [word.lower() for word in _words(text)]
        if len(words) >= 2:
            openers[" ".join(words[:2])] += 1
        if words:
            closers[words[-1]] += 1
        for size in (2, 3):
            for index in range(len(words) - size + 1):
                chunk = words[index:index + size]
                if not any(word not in STOP for word in chunk):
                    continue
                phrases[" ".join(chunk)] += 1

    bursts = []
    current = []
    previous = 0.0
    for message in messages:
        stamp = _ts(message.get("ts"))
        text = _clean(message.get("text"))
        if not text:
            continue
        if current and stamp and previous and stamp - previous > 120:
            if 2 <= len(current) <= 4:
                bursts.append(current)
            current = []
        current.append(text)
        previous = stamp or previous
    if 2 <= len(current) <= 4:
        bursts.append(current)

    return {
        "messages": total,
        "words_mean": round(statistics.mean(lengths), 1) if lengths else 0,
        "words_median": statistics.median(lengths) if lengths else 0,
        "under6": _pct_round([length <= 5 for length in lengths]),
        "lowercase_start": _pct_round(
            [text[:1].islower() for text in texts if text[:1].isalpha()]
        ),
        "question": _pct_round([text.rstrip().endswith("?") for text in texts]),
        "exclaim": _pct_round([text.rstrip().endswith("!") for text in texts]),
        "period_end": _pct_round([text.rstrip().endswith(".") for text in texts]),
        "ellipsis": _pct_round(["..." in text for text in texts]),
        "emoji": _pct_round([bool(EMOJI.search(text) or CUSTOM_EMOJI.search(text)) for text in texts]),
        "caps_words": _pct_round(
            [any(word.isupper() and len(word) > 1 for word in _words(text)) for text in texts]
        ),
        "links": _pct_round([bool(URL.search(text)) for text in texts]),
        "top_emojis": [item for item, count in emojis.most_common(6)],
        "openers": [item for item, count in openers.most_common(6) if count > 1],
        "closers": [item for item, count in closers.most_common(8) if count > 1],
        "phrases": [item for item, count in phrases.most_common(10) if count > 2][:8],
        "bursts": bursts[:5],
        "span": [
            next((m.get("ts") for m in messages if m.get("ts")), ""),
            next((m.get("ts") for m in reversed(messages) if m.get("ts")), ""),
        ],
    }


def samples(messages, limit=36):
    """Evenly spread, deduplicated, mostly short verbatim messages."""
    seen = set()
    pool = []
    for message in messages:
        text = _clean(message.get("text"))
        if not text or len(text) > 240:
            continue
        key = text.lower()
        if key in seen:
            continue
        seen.add(key)
        pool.append(text)
    if len(pool) <= limit:
        return pool
    step = len(pool) / float(limit)
    picked = []
    for index in range(limit):
        text = pool[min(len(pool) - 1, int(index * step))]
        if text not in picked:
            picked.append(text)
    return picked


def _lines(items, count):
    return ", ".join(items[:count]) if items else "none clear"


def fallback_card(name, measured):
    return (
        f"You are texting as {name}. Match the shape of their real messages: "
        f"a median of {measured['words_median']:g} words, with "
        f"{measured['under6']:g}% at five words or fewer. "
        f"{measured['lowercase_start']:g}% of messages start lowercase and "
        f"{measured['period_end']:g}% end with a period; "
        f"{measured['question']:g}% are questions and "
        f"{measured['emoji']:g}% carry an emoji. "
        f"Typical openers: {_lines(measured['openers'], 4)}. "
        f"Typical last words: {_lines(measured['closers'], 5)}. "
        f"Recurring phrases: {_lines(measured['phrases'], 5)}. "
        "Keep replies casual and concrete. Do not write like an assistant, do "
        "not explain yourself, and do not use words this person never uses."
    )


def draft(name, messages, measured=None):
    """Ask the model for a style card, then fall back to measurements."""
    measured = measured or stats(messages)
    picked = samples(messages, 70)
    evidence = "\n".join(f"- {text[:220]}" for text in picked)
    prompt = (
        f"Build a voice card for a text-message clone of {name}, using only their "
        "own messages below. The card is a system prompt that will make another "
        "model write new messages as this person. Describe rhythm, length, casing, "
        "punctuation, emoji use, slang, openers, how they ask and answer, how they "
        "joke, and recurring topics. Do not invent biography, jobs, school, or "
        "private facts. Do not quote whole messages. Write 110-180 words in second "
        "person (\"You are ...\").\n\n"
        f"Measurements:\n{json.dumps(measured, ensure_ascii=False)}\n\n"
        f"Real messages from {name}:\n{evidence}\n\n"
        "Return one JSON object and nothing else:\n"
        '{"card":"110-180 word voice card",'
        '"traits":["3-6 lowercase adjectives"],'
        '"interests":["3-8 recurring topics"],'
        '"keywords":["5-12 words or phrases they actually use"],'
        '"tone":"one line",'
        '"avoid":"one line describing what would break the impression",'
        '"questions":["2-3 specific questions for the owner of this clone"]}'
    )
    def attempt(text, temperature=0.5):
        body = {
            "model": triage.MODEL,
            "messages": [
                {"role": "system", "content": "Return one JSON object and nothing else."},
                {"role": "user", "content": text},
            ],
            "temperature": temperature,
            "max_tokens": 4000,
        }
        data = triage.post(body)
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.S).strip()
        if not raw:
            return raw, {}
        try:
            return raw, json.loads(raw)
        except ValueError:
            start, end = raw.find("{"), raw.rfind("}")
            if start >= 0 and end > start:
                try:
                    return raw, json.loads(raw[start:end + 1])
                except ValueError:
                    return raw, {}
            return raw, {}

    try:
        raw, parsed = attempt(prompt)
        if not parsed:
            retry_prompt = (
                f"Write a text-message voice card for {name} from these real messages. "
                "Return valid compact JSON only. Keep the card under 130 words.\n\n"
                f"Measurements:\n{json.dumps(measured, ensure_ascii=False)}\n\n"
                f"Messages:\n{evidence}\n\n"
                '{"card":"voice card","traits":["3-5 lowercase adjectives"],'
                '"interests":["3-6 topics"],"keywords":["5-10 phrases they use"],'
                '"tone":"one line","avoid":"one line","questions":["2 questions"]}'
            )
            raw, parsed = attempt(retry_prompt, temperature=0.2)
        if not parsed and len(raw) > 80 and not raw.startswith("{"):
            parsed = {"card": raw[:3000]}
    except Exception as exc:  # noqa: BLE001
        log.warning("persona draft failed for %s: %s", name, str(exc)[:200])
        parsed = {}

    def tag_list(value, cap=12):
        if not isinstance(value, list):
            return []
        out = []
        for item in value:
            text = " ".join(str(item).strip().lower().replace("-", " ").split())[:40]
            if text and text not in out:
                out.append(text)
        return out[:cap]

    def line(value, cap=240):
        if isinstance(value, list):
            value = ", ".join(str(item) for item in value)
        return " ".join(str(value or "").split())[:cap]

    card = line(parsed.get("card"), 4000)
    if len(card) < 60:
        card = fallback_card(name, measured)
    traits = tag_list(parsed.get("traits"))
    keywords = tag_list(parsed.get("keywords"))
    if not traits:
        traits = ["casual", "lowercase" if measured.get("lowercase_start", 0) > 60 else "measured"]
        if measured.get("under6", 0) > 50:
            traits.append("short")
        if measured.get("emoji", 0) > 8:
            traits.append("expressive")
    if not keywords:
        keywords = (measured.get("openers") or [])[:4] + (measured.get("phrases") or [])[:4]
    return {
        "card": card,
        "traits": traits,
        "interests": tag_list(parsed.get("interests")),
        "keywords": keywords,
        "tone": line(parsed.get("tone"), 300) or "casual, fast, lowercase",
        "avoid": line(parsed.get("avoid"), 300) or "formal phrasing, long explanations, invented facts",
        "questions": [
            str(item).strip()[:200]
            for item in (parsed.get("questions") or [])
            if str(item).strip()
        ][:4] or [
            f"When would {name} actually text first, and what would they say?",
            f"What topics should this clone never bring up?",
        ],
        "stats": measured,
        "samples": samples(messages, 36),
    }


def profile_block(row, max_samples=14):
    """Prompt block for an active cloned persona."""
    if not row:
        return ""
    measured = {}
    try:
        measured = json.loads(row.get("stats") or "{}")
    except ValueError:
        measured = {}
    try:
        picked = json.loads(row.get("samples") or "[]")
    except ValueError:
        picked = []
    parts = [
        f"You are writing as {row.get('name') or 'this person'}, not as Ahsan. "
        "Stay in their voice and message shape.",
    ]
    if row.get("card"):
        parts.append(row["card"].strip())
    if measured:
        parts.append(
            "Measurements from their real messages: "
            f"median {measured.get('words_median', '?')} words, "
            f"{measured.get('under6', '?')}% at five words or fewer, "
            f"{measured.get('lowercase_start', '?')}% start lowercase, "
            f"{measured.get('question', '?')}% are questions, "
            f"{measured.get('emoji', '?')}% carry an emoji."
            + (
                f" Openers: {_lines(measured.get('openers') or [], 5)}."
                if measured.get("openers") else ""
            )
            + (
                f" Recurring phrases: {_lines(measured.get('phrases') or [], 6)}."
                if measured.get("phrases") else ""
            )
        )
    for label, key in (("Traits", "traits"), ("Interests", "interests"),
                       ("Words they use", "keywords"), ("Tone", "tone"),
                       ("Avoid", "avoid"), ("Notes", "notes")):
        value = (row.get(key) or "").strip()
        if value:
            parts.append(f"{label}: {value}")
    if picked:
        lines = "\n".join(f"- {text}" for text in picked[:max_samples])
        parts.append(f"Real messages from {row.get('name') or 'them'}:\n{lines}")
    bursts = measured.get("bursts") or []
    if bursts:
        shaped = " / ".join(f'"{text}"' for text in bursts[0][:4])
        parts.append(f"One real burst: {shaped}")
    return "\n\n".join(parts)
