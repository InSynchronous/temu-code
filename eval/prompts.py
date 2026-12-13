#!/usr/bin/env python3
"""Prompt construction for the baseline conditions.

Conditions share the same output contract and differ only in what they give
the model: nothing (raw), the style card, the card plus few-shot examples, the
card plus retrieved examples, or the card with only the message being answered
(card_last).
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STYLE = ROOT / "eval/style"
STOP = set("""a an the and or but if then that this these those i you he she it we they me my your
his her its our their to of in on at for with from by as is are was were be been being do does
did have has had not no yes so just like about up out what who how why when where get got
can could would should will i'm im ur u cuz""".split())


def load_card(name):
    return (STYLE / f"{name}.md").read_text().strip()


def load_profile(friend):
    path = STYLE / "people" / f"{friend}.md"
    if path.exists():
        return path.read_text().strip()
    return f"You are texting {friend}."


def words(text):
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if w not in STOP and len(w) > 1}


def format_context(context, last_only=False):
    if last_only:
        last = next((c for c in reversed(context) if c["role"] == "them"), None)
        return f"them: {last['text']}" if last else ""
    return "\n".join(f"{c['role']}: {c['text']}" for c in context)


def format_examples(examples):
    blocks = []
    for i, ex in enumerate(examples, 1):
        blocks.append(
            f"Example {i}:\n{format_context(ex['context'])}\nAhsan: {ex['reply']}"
        )
    return "\n\n".join(blocks)


def format_bursts(examples):
    blocks = []
    for i, ex in enumerate(examples, 1):
        lines = "\n".join(f"Ahsan: {text}" for text in ex["burst"])
        blocks.append(f"Example {i}:\n{format_context(ex['context'])}\n{lines}")
    return "\n\n".join(blocks)


def retrieve(test_row, pool, k=4):
    target = words(" ".join(c["text"] for c in test_row["context"]))
    scored = []
    for ex in pool:
        source = words(" ".join(c["text"] for c in ex["context"]) + " " + ex["reply"])
        union = target | source
        score = len(target & source) / len(union) if union else 0.0
        scored.append((score, ex))
    scored.sort(key=lambda x: (-x[0], x[1]["ts"]))
    picked = [ex for score, ex in scored[:k]]
    return picked, [round(score, 3) for score, _ in scored[:k]]


def chat_prompt(row, condition, card, pool, profile=None, link_block="", burst_examples=None, can_end=False):
    context = format_context(row["context"])
    friend = row["conversation"]
    profile = profile or load_profile(friend)
    links = f"\n{link_block}\n" if link_block else ""
    bursts = (
        f"\nExamples of Ahsan sending two or three messages in a row, each line a separate message:\n{format_bursts(burst_examples)}\n"
        if burst_examples else ""
    )
    if condition == "raw":
        return (
            "Write the next Discord message in this conversation.\n\n"
            f"Conversation so far:\n{context}\n"
            f"{links}\n"
            "Write only the next message. One message. No quotes, no labels, no explanation."
        ), {}

    if condition == "card_last":
        last = row["context"][-1]
        if last["role"] == "me":
            instruction = "Continue this Discord conversation as Ahsan, starting from your last message."
        else:
            instruction = "Reply to this Discord message as Ahsan."
        return (
            f"{instruction}\n\n"
            f"{card}\n\n"
            f"{profile}\n\n"
            f"Last message:\n{last['role']}: {last['text']}\n"
            f"{links}\n"
            "Write only Ahsan's next message. Most of the time one message. "
            "If you send more than one, put each on its own line, up to 3. No quotes, no labels, no explanation."
        ), {}

    examples = []
    meta = {}
    if condition == "fewshot":
        examples = pool
    elif condition == "retrieved":
        examples, scores = retrieve(row, pool, k=3)
        meta["retrieval_scores"] = scores

    example_block = (
        f"\nExamples of Ahsan replying to {friend}:\n{format_examples(examples)}\n"
        if examples else ""
    )
    return (
        "Write the next Discord message as Ahsan.\n\n"
        f"{card}\n\n"
        f"{profile}\n"
        f"{example_block}\n"
        f"{bursts}\n"
        f"Conversation so far:\n{context}\n"
        f"{links}\n"
        "Write only Ahsan's next message. Most of the time one message. "
        "If you send more than one, put each on its own line, up to 3. No quotes, no labels, no explanation."
        + (" If the conversation is clearly over, output exactly [end] instead of a message." if can_end else "")
    ), meta


def blog_examples(test_row, pool, k=3):
    others = [ex for ex in pool if ex["post"] != test_row["post"]]
    if not others:
        return []
    # One example per other post, then fill.
    by_post = {}
    for ex in others:
        by_post.setdefault(ex["post"], []).append(ex)
    picked = []
    for post in sorted(by_post):
        picked.append(by_post[post][0])
        if len(picked) == k:
            return picked
    for ex in others:
        if ex not in picked:
            picked.append(ex)
        if len(picked) == k:
            break
    return picked


def format_blog_examples(examples):
    blocks = []
    for i, ex in enumerate(examples, 1):
        previous = "\n\n".join(ex["context"])
        blocks.append(
            f"Example {i} ({ex['title']}):\nPrevious:\n{previous}\n\nNext paragraph:\n{ex['paragraph']}"
        )
    return "\n\n".join(blocks)


def blog_prompt(row, condition, card, pool):
    previous = "\n\n".join(row["context"])
    if condition == "raw":
        return (
            "Continue this blog post.\n\n"
            f"Title: {row['title']}\n\n"
            f"Previous paragraphs:\n{previous}\n\n"
            "Write the next paragraph only. One paragraph. No heading, no code, no quotes, no explanation."
        ), {}

    examples = []
    if condition == "fewshot":
        examples = blog_examples(row, pool, k=3)
    example_block = (
        f"\nExamples from Ahsan's other posts:\n{format_blog_examples(examples)}\n"
        if examples else ""
    )
    return (
        "Continue this blog post in Ahsan's voice.\n\n"
        f"{card}\n"
        f"{example_block}\n"
        f"Title: {row['title']}\n\n"
        f"Previous paragraphs:\n{previous}\n\n"
        "Write the next paragraph only. Prose, one paragraph, roughly 30-50 words. "
        "No heading, no code, no quotes, no explanation."
    ), {}
