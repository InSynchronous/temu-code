#!/usr/bin/env python3
"""Generate a casual reply in the right friend lane, using the direct model API.

No OpenCode agent, no session, no tools. The lane cards and examples are read
from the eval directory so the harness and the practice chat stay in sync.
"""

import json
import logging
import os
import re
import sys
from pathlib import Path

import persona as personas
import store
import triage

log = logging.getLogger("harness.reply")
ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
sys.path.insert(0, str(EVAL))
from link_reader import extract_urls, format_links, read_image_data, read_many

NAMES = {
    "roger": "roger",
    "mynameisegg": "mynameisegg",
    "mynameisegg": "mynameisegg",
    "pivonka": "pivonka",
    "tomatofu": "tomatofu",
    "imnotthatsmart": "imnotthatsmart",
    "nimish": "imnotthatsmart",
    "not that smart": "imnotthatsmart",
}
DISPLAY = {
    "roger": "Roger",
    "mynameisegg": "MyNameIsEgg",
    "pivonka": "pivonka",
    "tomatofu": "Tomatofu",
    "imnotthatsmart": "Nimish",
}


GENERIC_LANE = (
    "You are texting someone in Ahsan's Discord DMs. Keep it short, lowercase, "
    "and specific to what they said. Match their message length. Do not explain "
    "yourself or introduce unrelated topics."
)
SAFETY = (
    "Never guess a person's gender or pronouns. Use their name or they/them when "
    "unsure. Never say you are an AI. Never sound like an essay, a researched "
    "summary, or a polished explanation. Short, casual, imperfect text only.\n\n"
)


def friend_for(thread_name):
    key = store.lane_for_name(thread_name)
    if key:
        return key
    name = (thread_name or "").lower()
    for key, friend in NAMES.items():
        if key in name:
            return friend
    return None


def display_for(friend):
    row = store.lane(friend) if friend else None
    if row and row.get("name"):
        return row["name"]
    return DISPLAY.get(friend) or friend or "them"


def allowed_lanes():
    try:
        value = store.get_state("reply:lanes")
    except Exception:
        value = None
    if value is not None:
        return {part.strip().lower() for part in value.split(",") if part.strip()}
    raw = os.environ.get("HARNESS_REPLY_LANES", "imnotthatsmart")
    return {part.strip().lower() for part in raw.split(",") if part.strip()}


def reply_enabled(thread_name):
    friend = friend_for(thread_name)
    return bool(friend and friend in allowed_lanes())


def read(path):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return ""


def load(friend):
    row = store.lane(friend) if friend else None
    lane = (row or {}).get("card") or ""
    if not lane:
        lane = read(EVAL / "style/people" / f"{friend}.md")
    if not lane:
        lane = GENERIC_LANE
    examples_path = EVAL / "data" / f"chat_fewshot_{friend}.json"
    bursts_path = EVAL / "data" / f"chat_bursts_{friend}.json"
    if not examples_path.exists():
        examples_path = EVAL / "data" / "chat_fewshot_generic.json"
    if not bursts_path.exists():
        bursts_path = EVAL / "data" / "chat_bursts_generic.json"
    try:
        examples = json.loads(examples_path.read_text())
    except (OSError, ValueError):
        examples = []
    try:
        bursts = json.loads(bursts_path.read_text())
    except (OSError, ValueError):
        bursts = []
    return lane, examples, bursts


GLOBAL = read(EVAL / "style/chat.md")

CLOSERS = {
    "ok", "okay", "kk", "k", "yea", "yeah", "yep", "yup", "sure", "cool",
    "nice", "bet", "alr", "alright", "fr", "lol", "lmao", "dang", "ic",
    "good", "great", "night", "gn", "bye", "cya", "ttyl", "later", "brb",
    "sleep", "gtg", "peace", "done", "word", "true",
}
PHRASES = {
    "i gotta go", "im gonna go", "i'm gonna go", "im going to sleep",
    "i'm going to sleep", "going to sleep", "talk later", "see ya",
    "see you", "that's it", "thats it", "im out", "i'm out", "good night",
}
REQUEST = {
    "can", "could", "would", "will", "when", "where", "what", "why", "how",
    "who", "come", "coming", "pick", "help", "need", "wanna", "want", "free",
    "time", "tomorrow", "today", "tonight", "bring", "send", "call", "meet",
    "pay", "money", "address", "plan",
}


def is_closer(text):
    raw = (text or "").strip()
    if not raw or "?" in raw:
        return False
    if not re.search(r"[A-Za-z]", raw):
        return True
    clean = re.sub(r"[^a-z0-9' ]+", " ", raw.lower())
    clean = re.sub(r"\s+", " ", clean).strip()
    if clean in CLOSERS or clean in PHRASES:
        return True
    words = clean.split()
    if len(words) <= 2 and all(w in CLOSERS for w in words):
        return True
    if any(w in REQUEST for w in words):
        return False
    return False


def profile_block(friend):
    row = store.lane(friend) if friend else None
    if not row:
        return ""
    parts = []
    for label, key in (
        ("Traits", "traits"),
        ("Interests", "interests"),
        ("Keywords they use", "keywords"),
        ("Tone", "tone"),
        ("Avoid", "avoid"),
        ("Notes", "notes"),
    ):
        value = (row.get(key) or "").strip()
        if value:
            parts.append(f"{label}: {value}")
    return "\n".join(parts)


def context_block(context):
    lines = []
    for item in context[-8:]:
        if not isinstance(item, dict):
            continue
        who = "me" if item.get("who") == "me" else "them"
        text = (item.get("text") or "").strip()
        if item.get("media"):
            text = f"{text} [media]".strip()
        if text:
            lines.append(f"{who}: {text}")
    return "\n".join(lines)


def media_of(message):
    media = message.get("media")
    if isinstance(media, str):
        try:
            media = json.loads(media)
        except ValueError:
            media = {}
    return media if isinstance(media, dict) else {}


def image_urls(message):
    media = media_of(message)
    urls = []
    for item in media.get("attachments") or []:
        if (item.get("type") or "").startswith("image/") and item.get("url"):
            urls.append(item["url"])
    for item in media.get("embeds") or []:
        if item.get("image"):
            urls.append(item["image"])
        if item.get("thumbnail"):
            urls.append(item["thumbnail"])
    return list(dict.fromkeys(urls))[:3]


def link_urls(message):
    media = media_of(message)
    texts = [message.get("text") or ""]
    for item in media.get("embeds") or []:
        if item.get("url"):
            texts.append(item["url"])
    for item in media.get("attachments") or []:
        if not (item.get("type") or "").startswith("image/") and item.get("url"):
            texts.append(item["url"])
    return extract_urls(texts, limit=2)


def media_block(message):
    images = len(image_urls(message))
    parts = []
    if images:
        parts.append(f"{images} image{'s' if images > 1 else ''} attached")
    media = media_of(message)
    for item in media.get("embeds") or []:
        if item.get("title"):
            parts.append(f"embed: {item['title']}")
    return "\n".join(parts)


def examples_block(examples):
    blocks = []
    for index, example in enumerate(examples, 1):
        context = "\n".join(
            f"{'me' if c.get('role') == 'me' else 'them'}: {c.get('text', '')}"
            for c in example.get("context", [])
        )
        blocks.append(f"Example {index}:\n{context}\nAhsan: {example.get('reply', '')}")
    return "\n\n".join(blocks)


def bursts_block(bursts):
    blocks = []
    for index, example in enumerate(bursts, 1):
        context = "\n".join(
            f"{'me' if c.get('role') == 'me' else 'them'}: {c.get('text', '')}"
            for c in example.get("context", [])
        )
        lines = "\n".join(f"Ahsan: {text}" for text in example.get("burst", []))
        blocks.append(f"Burst {index}:\n{context}\n{lines}")
    return "\n\n".join(blocks)


def fallback_hyper(text):
    lower = (text or "").strip().lower()
    if any(word in lower for word in ("confused", "wat", "huh", "what do you mean", "what do u mean")):
        return "wait what do u mean"
    if lower in {"yes", "yea", "yeah", "yep", "yup", "sure", "ok", "okay", "bet", "alright"}:
        return "what u up to"
    if lower in {"no", "nah", "nope", "can't", "cant"}:
        return "how come"
    if "?" in lower:
        return "idk tbh, what u think"
    return "wait what happened"


def clean(text, name="Ahsan"):
    messages = []
    label = re.escape((name or "Ahsan").strip()) or "Ahsan"
    for line in (text or "").splitlines():
        line = re.sub(r"^(?:[-*•]|\d+[.)])\s*", "", line.strip())
        line = re.sub(rf"^({label}|me)\s*:\s*", "", line, flags=re.I)
        line = line.strip().strip('"').strip("'")
        line = re.sub(r"\s+", " ", line).strip()
        if line and line.lower() not in ("[end]", "[no reply]", "no reply"):
            messages.append(line)
    return messages[:3]


def goal_prompt(goal):
    """Goal and plan. A goal steers replies as soon as it is set."""
    if not goal:
        return ""
    if isinstance(goal, dict):
        text = (goal.get("goal") or "").strip()
        if not text:
            return ""
        steps = [s for s in (goal.get("steps") or []) if str(s).strip()]
        step = int(goal.get("step") or 0)
        exhausted = bool(goal.get("exhausted"))
        if steps:
            step = max(0, min(step, len(steps) - 1))
            current = steps[step]
            if exhausted:
                step_line = ""
            else:
                step_line = f"Current step ({step + 1}/{len(steps)}): {current}\n"
        else:
            step_line = ""
        plan = (goal.get("plan") or "").strip()
        opener = (goal.get("opener") or "").strip()
        if opener:
            opener_line = f"Opener already sent: {opener}\n"
            repeat_line = "Never repeat the opener.\n"
        else:
            opener_line = "No opener has been sent yet. You are answering their message.\n"
            repeat_line = ""
        if exhausted:
            guidance = (
                "The plan is finished. Answer their last message, keep the goal in "
                "mind, and do not repeat the final step. "
            )
        elif opener:
            guidance = (
                "Answer their last message first. Only advance the plan if the last "
                "message clearly gives you that opening. "
            )
        else:
            guidance = (
                "Answer their last message first. If it gives you an opening, move "
                "toward the goal without forcing it. "
            )
        return (
            f"Conversation goal: {text}\n"
            + opener_line
            + (f"Opener plan: {plan}\n" if plan else "")
            + step_line
            + guidance
            + "If they decline, change topic, or sound confused, drop the goal and "
            "reply normally. Never force the goal into unrelated banter. "
            + repeat_line
            + "\n"
        )
    text = str(goal).strip()
    if not text:
        return ""
    return (
        f"Conversation goal: {text}\n"
        "Use it only if the last message clearly relates to it or gives you an opening. "
        "If they decline or change topic, ignore the goal and reply normally. "
        "Do not force it into unrelated banter.\n\n"
    )


def generate(message, goal=None, voice=None, hyper=False, followup=False):
    if is_closer(message.get("text")):
        return []
    friend = friend_for(message.get("thread_name")) or "generic"
    lane, examples, bursts = load(friend)
    recent = message.get("recent") or "[]"
    try:
        recent = json.loads(recent) if isinstance(recent, str) else recent
    except ValueError:
        recent = []
    conversation = context_block(recent)
    if not conversation:
        conversation = f"them: {(message.get('text') or '')[:1500]}"

    link_block = ""
    urls = link_urls(message)
    if urls and os.environ.get("HARNESS_REPLY_LINKS", "1") not in ("0", "false", "no"):
        links = read_many(urls, limit=2)
        if not any(link.get("ok") for link in links):
            return []
        link_block = "\n" + format_links(links) + "\n"

    audio_block = media_block(message)
    display = display_for(friend) or message.get("thread_name") or "them"
    if display == "generic":
        display = message.get("thread_name") or "them"
    try:
        active = voice or store.active_persona()
    except Exception:  # noqa: BLE001
        log.warning("persona lookup failed; using the default voice")
        active = None
    cloned = bool(active and active.get("kind") != "self")
    followup_instruction = (
        "They have not replied for a while. Send one short follow-up that "
        "continues the conversation. Do not repeat your last message, do not "
        "ask 'u there', and do not start a new topic. One message only."
    )
    hyper_instruction = (
        "This is a fast back-and-forth. Write one short message that answers "
        "their last message first and moves the conversation forward. Add one "
        "concrete thought or a short question. No line breaks. Never return empty."
    )

    if cloned:
        profile = profile_block(friend)
        known = f"What you know about {display}:\n{profile}\n\n" if profile else ""
        goal_block = goal_prompt(goal)
        prompt = (
            f"You are texting {display}. Write the next Discord message as "
            f"{active.get('name') or 'this person'}.\n\n"
            f"{personas.profile_block(active)}\n\n"
            f"{SAFETY}"
            f"{known}"
            f"{goal_block}"
            f"Conversation:\n{conversation}\n"
            f"{link_block}"
            f"{audio_block}\n"
            + (
                followup_instruction if followup else
                hyper_instruction if hyper else
                f"Write only {active.get('name') or 'their'} next message. "
                "Most of the time one message. If you send more than one, put each "
                "on its own line, up to 3. No quotes, labels, or explanation."
            )
        )
        name = active.get("name") or "Ahsan"
    else:
        goal_block = goal_prompt(goal)
        prompt = (
            f"You are texting {display}. Write the next Discord message as Ahsan.\n\n"
            f"{GLOBAL}\n\n"
            f"{SAFETY}"
            f"{lane}\n\n"
            f"{profile_block(friend)}\n\n"
            f"{goal_block}"
            f"Examples of Ahsan replying to {display}:\n{examples_block(examples)}\n\n"
            f"Examples of Ahsan sending two or three messages in a row:\n{bursts_block(bursts)}\n\n"
            f"Conversation:\n{conversation}\n"
            f"{link_block}"
            f"{audio_block}\n"
            + (
                followup_instruction if followup else
                hyper_instruction if hyper else
                "Write only Ahsan's next message. Most of the time one message. "
                "If you send more than one, put each on its own line, up to 3. "
                "No quotes, labels, or explanation."
            )
        )
        name = "Ahsan"

    parts = [{"type": "text", "text": prompt}]
    for url in image_urls(message):
        data = read_image_data(url)
        if data:
            parts.append({"type": "image_url", "image_url": {"url": data}})
    content = parts if len(parts) > 1 else prompt
    body = {
        "model": triage.MODEL,
        "messages": [
            {"role": "system", "content": "Output only the requested chat message or messages."},
            {"role": "user", "content": content},
        ],
        "temperature": 0.85 if hyper else 0.8,
        "max_tokens": 220 if hyper else 500,
    }
    try:
        data = triage.post(body)
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
        messages = clean(content, name)
        if not messages and hyper:
            log.warning("empty hyper generation; retrying once")
            data = triage.post(body)
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
            messages = clean(content, name)
        if not messages and hyper:
            last_text = (message.get("text") or "").strip()
            if followup:
                simple_prompt = (
                    "They have not replied for a while. Write one short Discord "
                    "nudge as Ahsan. One line. No filler."
                )
            else:
                simple_prompt = (
                    f"Write one short Discord reply as Ahsan to this message: "
                    f"{last_text!r}. Answer it directly. One line. No filler."
                )
            simple_body = {
                "model": triage.MODEL,
                "messages": [
                    {"role": "system", "content": "Output one short chat message only."},
                    {"role": "user", "content": simple_prompt},
                ],
                "temperature": 0.9,
                "max_tokens": 80,
            }
            data = triage.post(simple_body)
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content")
            messages = clean(content, name)
        if not messages and hyper:
            messages = [
                "what u up to" if followup else fallback_hyper(message.get("text"))
            ]
        return messages[:1] if hyper else messages
    except Exception as exc:  # noqa: BLE001
        log.warning("reply generation failed: %s", str(exc)[:160])
        if hyper:
            return [
                "what u up to" if followup else fallback_hyper(message.get("text"))
            ]
        return []


if __name__ == "__main__":
    sample = {
        "thread_name": sys.argv[1] if len(sys.argv) > 1 else "Roger",
        "text": sys.argv[2] if len(sys.argv) > 2 else "did you do the cf round",
        "recent": "[]",
    }
    print(json.dumps(generate(sample), indent=2))
