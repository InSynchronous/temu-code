#!/bin/sh
# Deploy Dispatch to ~/.dispatch and run dashboard + harness as LaunchAgents.
# launchd cannot read ~/Documents on macOS without Full Disk Access, so the
# deployed copy and its runtime state live under ~/.dispatch.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
UID_NUM=$(id -u)
DEST="$HOME/Library/LaunchAgents"
DEPLOY="${DISPATCH_HOME:-$HOME/.dispatch}"
APP="$DEPLOY/app"
PY="$APP/harness/.venv/bin/python"

if [ ! -x "$ROOT/harness/.venv/bin/python" ] && [ ! -x "$PY" ]; then
  echo "missing $ROOT/harness/.venv/bin/python; create harness/.venv first" >&2
  exit 1
fi

for name in ai.dispatch.dashboard ai.dispatch.harness ai.dispatch.agent; do
  launchctl bootout "gui/$UID_NUM/$name" 2>/dev/null || true
done
sleep 1

if curl -fsS --max-time 2 http://127.0.0.1:8789/api/status >/dev/null 2>&1; then
  echo "port 8789 is still in use; stop the manually started dashboard first" >&2
  exit 1
fi
if curl -fsS --max-time 2 http://127.0.0.1:8792/health >/dev/null 2>&1; then
  echo "port 8792 is still in use; stop the manually started agent first" >&2
  exit 1
fi

mkdir -p "$APP/harness/logs" "$DEST" "$DEPLOY/projects"

# Sync code and assets. Runtime state (DB, logs, media, profiles, .venv) stays.
rsync -a --delete \
  --exclude '.venv' --exclude 'profiles' --exclude 'media' --exclude 'logs' \
  --exclude '__pycache__' --exclude '*.pyc' \
  --exclude 'harness.db' --exclude 'harness.db-*' \
  --exclude 'notifications.log' \
  "$ROOT/harness/" "$APP/harness/"

rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' \
  "$ROOT/dashboard/" "$APP/dashboard/"

rsync -a --delete --exclude '.cache' --exclude 'runs' \
  --exclude '__pycache__' --exclude '*.pyc' \
  "$ROOT/eval/" "$APP/eval/"

rsync -a --exclude '__pycache__' --exclude '*.pyc' "$ROOT/data/" "$APP/data/"

rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "$ROOT/agent/" "$APP/agent/"

rsync -a --delete --exclude '__pycache__' --exclude '*.pyc' "$ROOT/mcp_server/" "$APP/mcp_server/"

if [ -f "$ROOT/.env" ]; then
  cp "$ROOT/.env" "$APP/.env"
  chmod 600 "$APP/.env"
fi

if [ ! -d "$DEPLOY/projects/ahsan-clone/.git" ] && [ -d "$ROOT/.git" ]; then
  echo "cloning project for coding jobs to $DEPLOY/projects/ahsan-clone ..."
  git clone -q --local "$ROOT" "$DEPLOY/projects/ahsan-clone" || true
elif [ -d "$DEPLOY/projects/ahsan-clone/.git" ] && [ -d "$ROOT/.git" ]; then
  if [ -z "$(git -C "$DEPLOY/projects/ahsan-clone" status --porcelain 2>/dev/null)" ]; then
    git -C "$DEPLOY/projects/ahsan-clone" fetch -q origin || true
    git -C "$DEPLOY/projects/ahsan-clone" merge --ff-only -q origin/main >/dev/null 2>&1 || true
  fi
fi

if [ ! -x "$PY" ]; then
  echo "copying Python virtualenv to $APP/harness/.venv ..."
  rsync -a "$ROOT/harness/.venv/" "$APP/harness/.venv/"
fi

# First deploy: move a copy of the live database, logs, media, and profile into
# the deployed app. Later deploys preserve this runtime state.
if [ ! -f "$APP/harness/harness.db" ]; then
  if [ -f "$ROOT/harness/harness.db" ]; then
    cp -a "$ROOT/harness/harness.db" "$APP/harness/harness.db"
    for suffix in -wal -shm; do
      if [ -f "$ROOT/harness/harness.db$suffix" ]; then
        cp -a "$ROOT/harness/harness.db$suffix" "$APP/harness/harness.db$suffix"
      fi
    done
  fi
  if [ -f "$ROOT/harness/notifications.log" ]; then
    cp -a "$ROOT/harness/notifications.log" "$APP/harness/notifications.log"
  fi
  if [ -d "$ROOT/harness/logs" ]; then
    rsync -a "$ROOT/harness/logs/" "$APP/harness/logs/"
  fi
  if [ -d "$ROOT/harness/media" ]; then
    rsync -a "$ROOT/harness/media/" "$APP/harness/media/"
  fi
  if [ -d "$ROOT/harness/profiles" ]; then
    rsync -a "$ROOT/harness/profiles/" "$APP/harness/profiles/"
  fi
fi

mkdir -p "$APP/harness/logs"

for name in ai.dispatch.dashboard ai.dispatch.harness ai.dispatch.agent; do
  src="$ROOT/deploy/$name.plist.in"
  out="$DEST/$name.plist"
  sed -e "s|__APP__|$APP|g" -e "s|__HOME__|$HOME|g" "$src" > "$out"
  plutil -lint "$out" >/dev/null
done

launchctl bootstrap "gui/$UID_NUM" "$DEST/ai.dispatch.dashboard.plist"
launchctl bootstrap "gui/$UID_NUM" "$DEST/ai.dispatch.harness.plist"
launchctl bootstrap "gui/$UID_NUM" "$DEST/ai.dispatch.agent.plist"
for name in ai.dispatch.dashboard ai.dispatch.harness ai.dispatch.agent; do
  launchctl enable "gui/$UID_NUM/$name"
done

i=0
while [ "$i" -lt 80 ]; do
  if curl -fsS --max-time 1 http://127.0.0.1:8789/api/status >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
  i=$((i + 1))
done

if ! curl -fsS --max-time 1 http://127.0.0.1:8789/api/status >/dev/null 2>&1; then
  echo "dashboard did not answer on 127.0.0.1:8789; check $APP/harness/logs/dashboard.error.log" >&2
  exit 1
fi

i=0
while [ "$i" -lt 80 ]; do
  if curl -fsS --max-time 1 http://127.0.0.1:8792/health >/dev/null 2>&1; then
    break
  fi
  sleep 0.25
  i=$((i + 1))
done

if ! curl -fsS --max-time 1 http://127.0.0.1:8792/health >/dev/null 2>&1; then
  echo "agent did not answer on 127.0.0.1:8792; check $APP/harness/logs/agent.error.log" >&2
  exit 1
fi

echo "deployed: $APP"
for name in ai.dispatch.dashboard ai.dispatch.harness ai.dispatch.agent; do
  pid=$(launchctl print "gui/$UID_NUM/$name" 2>/dev/null | awk '/^[[:space:]]*pid = /{print $3; exit}')
  echo "  $name pid=${pid:-starting}"
done
echo "dashboard: http://127.0.0.1:8789"
echo "agent api: http://127.0.0.1:8792 (token: $DEPLOY/agent/agent.token)"
echo "logs: $APP/harness/logs/dashboard.log, harness.log, agent.log"
