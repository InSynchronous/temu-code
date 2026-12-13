#!/usr/bin/env python3
"""
Build the readable blog artifacts from data/blog/posts/*.md.

Writes:

  all-posts.md    every post, frontmatter stripped, title as an H1
  blog-body.txt   body text, one paragraph per block: no headings, code,
                  images, link syntax, list markers, or emphasis markers
  index.json      metadata and counts derived from the files

Paragraphs follow the source line breaks. The posts use one line per paragraph
even when there is no blank line between them, which is how the index's old
paragraph counts were produced.

Examples:

  python3 tools/blog_corpus.py
  python3 tools/blog_corpus.py --posts data/blog/posts --out data/blog
"""

import argparse
import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

IMAGE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
BOLD = re.compile(r"\*\*|__")
EMPHASIS = re.compile(r"(?<!\*)\*([^*\n]+)\*(?!\*)")
HTML = re.compile(r"<[^>]+>")
LIST = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")
QUOTE = re.compile(r"^\s*>\s?")
RULE = re.compile(r"^\s*(?:---+|\*\*\*+|___+)\s*$")
CODE_FENCE = re.compile(r"^\s*```")
SCRATCH = re.compile(r"@scratch\[\d+\]")
ALERT = re.compile(r"^\s*\[![A-Z]+\]\s*")


def split_frontmatter(text):
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    raw = text[3:end].strip("\n")
    body = text[end + 4:]
    if body.startswith("\n"):
        body = body[1:]
    return parse_frontmatter(raw), body


def parse_frontmatter(raw):
    meta = {}
    for line in raw.splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        key, value = key.strip().lower(), value.strip()
        if value.startswith("[") and value.endswith("]"):
            value = [v.strip().strip("'\"") for v in value[1:-1].split(",") if v.strip()]
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        meta[key] = value
    return meta


def inline(text):
    text = IMAGE.sub("", text)
    text = LINK.sub(r"\1", text)
    text = text.replace("`", "")
    text = BOLD.sub("", text)
    text = EMPHASIS.sub(r"\1", text)
    text = HTML.sub("", text)
    text = SCRATCH.sub("", text)
    text = QUOTE.sub("", text)
    text = ALERT.sub("", text)
    text = LIST.sub("", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract(body):
    """Return (paragraphs, headings, code_words)."""
    paragraphs, headings, code_words = [], [], 0
    in_code = False

    for line in body.split("\n"):
        stripped = line.strip()
        if CODE_FENCE.match(line):
            in_code = not in_code
            continue
        if in_code:
            code_words += len(stripped.split())
            continue
        if not stripped:
            continue
        if stripped.startswith("#"):
            heading = stripped.lstrip("#").strip()
            if heading:
                headings.append(heading)
            continue
        if RULE.match(stripped):
            continue
        if stripped.startswith("Image:"):
            continue
        text = inline(stripped)
        if text:
            paragraphs.append(text)

    return paragraphs, headings, code_words


def build_post(path):
    meta, body = split_frontmatter(path.read_text(encoding="utf-8"))
    paragraphs, headings, code_words = extract(body)

    title = meta.get("title") or path.stem.replace("-", " ")
    summary = meta.get("summary") or ""
    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [tags] if tags else []

    words = sum(len(p.split()) for p in paragraphs)
    return {
        "path": path,
        "meta": meta,
        "body": body,
        "title": title,
        "summary": summary,
        "tags": tags,
        "paragraphs": paragraphs,
        "headings": headings,
        "code_words": code_words,
        "words": words,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--posts", type=Path, default=ROOT / "data/blog/posts")
    ap.add_argument("--out", type=Path, default=ROOT / "data/blog")
    args = ap.parse_args()

    paths = sorted(args.posts.glob("*.md"))
    if not paths:
        raise SystemExit(f"No posts in {args.posts}")

    args.out.mkdir(parents=True, exist_ok=True)
    posts = [build_post(p) for p in paths]
    posts.sort(key=lambda p: p["path"].name)

    index = []
    all_posts = []
    body_paragraphs = []

    for post in posts:
        try:
            rel = post["path"].relative_to(args.posts.parent).as_posix()
        except ValueError:
            rel = post["path"].name
        index.append({
            "file": rel,
            "title": post["title"],
            "date": post["meta"].get("date", ""),
            "summary": post["summary"],
            "tags": post["tags"],
            "words": post["words"],
            "paragraphs": len(post["paragraphs"]),
            "code_words": post["code_words"],
            "headings": len(post["headings"]),
            "lowercase_headings": sum(1 for h in post["headings"] if h[:1].islower()),
        })

        all_posts.append(f"# {post['title']}\n\n{post['body'].strip()}")
        body_paragraphs.extend(post["paragraphs"])

        print(
            f"{post['path'].name:26} {post['words']:5} words  "
            f"{len(post['paragraphs']):3} paragraphs  "
            f"{len(post['headings']):2} headings  {post['code_words']:3} code words"
        )

    (args.out / "all-posts.md").write_text("\n\n".join(all_posts) + "\n", encoding="utf-8")
    (args.out / "blog-body.txt").write_text("\n\n".join(body_paragraphs) + "\n", encoding="utf-8")
    (args.out / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")

    words = [len(p.split()) for p in body_paragraphs]
    print(
        f"\n{len(posts)} posts, {sum(words)} prose words, "
        f"{len(body_paragraphs)} paragraphs, mean {statistics.mean(words):.1f} words/paragraph"
    )
    print(f"wrote {args.out}/all-posts.md, blog-body.txt, index.json")


if __name__ == "__main__":
    main()
