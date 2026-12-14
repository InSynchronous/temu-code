"""Identity, memory context, and local skills for the orchestrator prompt."""

from __future__ import annotations

import re
from pathlib import Path

from . import config, db


def read_file(path, fallback=""):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return fallback


def load_identity():
    return {
        "name": "Dispatch",
        "soul": read_file(config.IDENTITY_DIR / "SOUL.md"),
        "identity": read_file(config.IDENTITY_DIR / "IDENTITY.md"),
        "user": read_file(config.IDENTITY_DIR / "USER.md"),
    }


def load_skills():
    items = []
    root = config.SKILLS_DIR
    if not root.exists():
        return items
    for path in sorted(root.glob("*.md")):
        text = read_file(path)
        if not text:
            continue
        name = path.stem
        description = ""
        body = text
        if text.startswith("---"):
            parts = text.split("---", 2)
            if len(parts) == 3:
                front, body = parts[1], parts[2].strip()
                for line in front.splitlines():
                    if line.lower().startswith("name:"):
                        name = line.split(":", 1)[1].strip() or name
                    elif line.lower().startswith("description:"):
                        description = line.split(":", 1)[1].strip()
        items.append({"name": name, "description": description, "body": body, "path": str(path)})
    return items


def skill_public(item):
    return {"name": item["name"], "description": item["description"], "path": item["path"]}


def skill_block():
    skills = load_skills()
    if not skills:
        return ""
    lines = ["Local skills. Follow one when it matches the task:"]
    for skill in skills:
        lines.append(f"\n## {skill['name']}\n{skill['description']}\n{skill['body']}")
    return "\n".join(lines)


def memory_block(query="", limit=12):
    items = db.list_memories(query=query, limit=limit) if query else db.list_memories(limit=limit)
    if not items:
        return ""
    lines = ["Things Ahsan told you to remember:"]
    for item in items:
        lines.append(f"- {item['content']}")
    return "\n".join(lines)


def full_context(query=""):
    identity = load_identity()
    parts = [identity["soul"], identity["identity"], identity["user"], skill_block(), memory_block(query)]
    return "\n\n".join(part for part in parts if part)
