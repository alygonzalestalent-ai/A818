#!/bin/bash
# One-time Mac setup for Daily Drop. After this it is always running:
# click the "Daily Drop" icon on your Desktop (or bookmark http://127.0.0.1:8766/).
set -e
BRANCH="claude/modest-davinci-wnn1yw"
DEST="$HOME/DailyDrop"
LABEL="com.dailydrop.engine"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
URL="http://127.0.0.1:8766/"
say() { printf "\n\033[1m%s\033[0m\n" "$1"; }

[ "$(uname)" = "Darwin" ] || { echo "This installer is for Mac."; exit 1; }

say "1/4  Downloading Daily Drop"
TMP="$(mktemp -d)"
curl -fsSL -o "$TMP/dd.zip" "https://github.com/alygonzalestalent-ai/A818/archive/refs/heads/$BRANCH.zip"
unzip -q "$TMP/dd.zip" -d "$TMP"
mkdir -p "$DEST"
rsync -a "$TMP"/*/daily-drop/ "$DEST/"          # keeps your library and settings on re-install
rm -rf "$TMP"

say "2/4  Getting the tools it needs (no password required)"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
uv venv --quiet --allow-existing --python 3.12 "$DEST/.venv"
uv pip install --quiet --python "$DEST/.venv/bin/python" imageio-ffmpeg
PY="$DEST/.venv/bin/python"

say "3/4  Setting it to run in the background"
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>$DEST/server.py</string></array>
  <key>WorkingDirectory</key><string>$DEST</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$DEST/daily-drop.log</string>
  <key>StandardErrorPath</key><string>$DEST/daily-drop.log</string>
</dict></plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

say "4/4  Putting the icon on your Desktop"
APP="$HOME/Desktop/Daily Drop.app"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS"
cat > "$APP/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>Daily Drop</string>
  <key>CFBundleIdentifier</key><string>com.dailydrop.app</string>
  <key>CFBundleExecutable</key><string>DailyDrop</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>LSUIElement</key><true/>
</dict></plist>
EOF
cat > "$APP/Contents/MacOS/DailyDrop" <<EOF
#!/bin/bash
curl -s -o /dev/null "$URL" || launchctl kickstart "gui/\$(id -u)/$LABEL"
for i in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null "$URL" && break; sleep 1; done
open "$URL"
EOF
chmod +x "$APP/Contents/MacOS/DailyDrop"

for i in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null "$URL" && break; sleep 1; done
if curl -s -o /dev/null "$URL"; then
  open "$URL"
  say "Done. Daily Drop is open in your browser. From now on: click Daily Drop on your Desktop."
else
  say "Installed, but the engine didn't answer. Send this to Claude:"
  tail -20 "$DEST/daily-drop.log" 2>/dev/null
  exit 1
fi
