#!/bin/sh
# Stop and remove the Dispatch LaunchAgents. Data, logs, and the database stay.
set -eu

UID_NUM=$(id -u)
DEST="$HOME/Library/LaunchAgents"

for name in ai.dispatch.dashboard ai.dispatch.harness ai.dispatch.agent; do
  launchctl bootout "gui/$UID_NUM/$name" 2>/dev/null || true
  rm -f "$DEST/$name.plist"
done

echo "stopped and removed ai.dispatch.dashboard, ai.dispatch.harness, and ai.dispatch.agent"
