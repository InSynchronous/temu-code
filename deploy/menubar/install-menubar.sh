#!/bin/sh
# Build and install the TemuBot menu bar toggle to ~/Applications/TemuBot.app
# and start it at login via a LaunchAgent (ai.temubot.toggle). Quit from the
# menu bar item to stop the toggle until next login; the TemuBot services
# themselves are unaffected by quitting the toggle.
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
SRC="$ROOT/deploy/menubar/TemuBotToggle.swift"
BUILD="$ROOT/deploy/menubar/build/TemuBot.app"
BIN_DIR="$BUILD/Contents/MacOS"
DEST="$HOME/Applications/TemuBot.app"
TOGGLE_LABEL="ai.temubot.toggle"
TOGGLE_PLIST="$HOME/Library/LaunchAgents/$TOGGLE_LABEL.plist"
UID_NUM=$(id -u)

mkdir -p "$BIN_DIR"
swiftc -swift-version 4.2 -O -framework Cocoa "$SRC" -o "$BIN_DIR/TemuBotToggle"

cat > "$BUILD/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>CFBundleDevelopmentRegion</key>
	<string>en</string>
	<key>CFBundleExecutable</key>
	<string>TemuBotToggle</string>
	<key>CFBundleIdentifier</key>
	<string>ai.temubot.toggle</string>
	<key>CFBundleInfoDictionaryVersion</key>
	<string>6.0</string>
	<key>CFBundleName</key>
	<string>TemuBot</string>
	<key>CFBundlePackageType</key>
	<string>APPL</string>
	<key>CFBundleShortVersionString</key>
	<string>1.0</string>
	<key>LSUIElement</key>
	<true/>
	<key>NSPrincipalClass</key>
	<string>NSApplication</string>
</dict>
</plist>
PLIST

# Stop any existing toggle instance, then replace the app bundle.
pkill -f "TemuBot.app/Contents/MacOS/TemuBotToggle" 2>/dev/null || true
launchctl bootout "gui/$UID_NUM/$TOGGLE_LABEL" 2>/dev/null || true
sleep 1

mkdir -p "$(dirname "$DEST")"
rm -rf "$DEST"
cp -R "$BUILD" "$DEST"
xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || true

cat > "$TOGGLE_PLIST" <<AGENT
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>Label</key>
	<string>$TOGGLE_LABEL</string>
	<key>ProgramArguments</key>
	<array>
		<string>$DEST/Contents/MacOS/TemuBotToggle</string>
	</array>
	<key>RunAtLoad</key>
	<true/>
	<key>KeepAlive</key>
	<false/>
</dict>
</plist>
AGENT
plutil -lint "$TOGGLE_PLIST" >/dev/null

launchctl bootstrap "gui/$UID_NUM" "$TOGGLE_PLIST"
launchctl enable "gui/$UID_NUM/$TOGGLE_LABEL" 2>/dev/null || true
sleep 2

if pgrep -f "TemuBot.app/Contents/MacOS/TemuBotToggle" >/dev/null; then
  echo "installed: $DEST"
  echo "toggle is running in the menu bar (top right). Click TemuBot to start/stop the services."
else
  echo "toggle app did not stay running; check logs: log show --predicate 'process == \"TemuBotToggle\"'" >&2
  exit 1
fi
