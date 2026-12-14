#!/bin/sh
# Online SQLite backup of the deployed harness and agent databases.
# Keeps 14 days under ${DISPATCH_HOME:-$HOME/.dispatch}/backups/.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
DEPLOY="${DISPATCH_HOME:-$HOME/.dispatch}"
APP="$DEPLOY/app"
STAMP=$(date +%Y-%m-%dT%H-%M-%S)
DEST="$DEPLOY/backups/$STAMP"

mkdir -p "$DEST"
python3 - "$APP/harness/harness.db" "$DEPLOY/agent/agent.db" "$DEST" <<'PY'
import sqlite3
import sys
from pathlib import Path

dest = Path(sys.argv[3])
for raw in sys.argv[1:3]:
    source = Path(raw)
    if not source.exists():
        print(f"skip missing {source}")
        continue
    target = dest / source.name
    src = sqlite3.connect(str(source), timeout=15)
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    print(f"backed up {source} -> {target} ({target.stat().st_size} bytes)")
PY

find "$DEPLOY/backups" -mindepth 1 -maxdepth 1 -type d -mtime +14 -exec rm -rf {} +
echo "backup dir: $DEST"
