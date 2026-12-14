#!/usr/bin/env python3
"""Logging for the harness: a readable log plus a JSONL event stream."""

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

LOGDIR = Path(__file__).resolve().parent / "logs"
LOG = logging.getLogger("harness")


def logdir():
    """Resolve at call time so HARNESS_LOG_DIR can come from .env or a test."""
    return Path(os.environ.get("HARNESS_LOG_DIR") or LOGDIR)


def setup(level="INFO"):
    LOGDIR = logdir()
    LOGDIR.mkdir(parents=True, exist_ok=True)
    LOG.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    LOG.handlers.clear()
    formatter = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    file_handler = logging.FileHandler(LOGDIR / "harness.log")
    file_handler.setFormatter(formatter)
    LOG.addHandler(file_handler)
    if sys.stdout.isatty():
        console = logging.StreamHandler(sys.stdout)
        console.setFormatter(formatter)
        LOG.addHandler(console)
    LOG.propagate = False
    return LOG


def event(name, **fields):
    LOGDIR = logdir()
    LOGDIR.mkdir(parents=True, exist_ok=True)
    record = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": name}
    for key, value in fields.items():
        if isinstance(value, str) and len(value) > 400:
            value = value[:400]
        record[key] = value
    with (LOGDIR / "events.jsonl").open("a") as handle:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
