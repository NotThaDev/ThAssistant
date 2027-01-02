#!/usr/bin/env bash
# Installs Tha's computer program on this Mac: pairs it, copies it, starts it at login.
# Usage: ./install.sh [server address]     or     ./install.sh --uninstall
# For developers: everybody else uses the app, see docs/computer.md.
set -euo pipefail

LABEL=com.thassistant.computer
APP_DIR="$HOME/Library/Application Support/Tha"
PROGRAM="$APP_DIR/tha_computer.py"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/tha-computer.log"
UV_LINK="https://docs.astral.sh/uv/getting-started/installation/"

die() { echo "error: $*" >&2; exit 1; }
# XML escaping for paths in the plist
xml_escape() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' -e 's/"/\&quot;/g'; }

[[ $(uname -s) == Darwin ]] || die "this installer runs on macOS only."

MODE=install
SERVER=localhost
case "${1:-}" in
  --uninstall) MODE=uninstall ;;
  -*) die "unknown option: $1" ;;
  "") ;;
  *) SERVER=$1 ;;
esac
[[ $# -le 1 ]] || die "too many arguments"
if [[ $MODE == install ]] && ! [[ $SERVER =~ ^[A-Za-z0-9.-]+$ ]]; then
  die "the server address can contain only letters, digits, dots and dashes: $SERVER"
fi

# Two programs with the same pairing would disconnect each other, and --uninstall would delete the app's pairing.
for app in "/Applications/Tha.app" "$HOME/Applications/Tha.app"; do
  [[ ! -d $app ]] || die "Tha is installed as an app: $app. Quit it and delete it first."
done

if [[ $MODE == uninstall ]]; then
  launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
  rm -rf "$APP_DIR"
  echo "Removed Tha's computer program. Also remove this computer in the web page: Settings, Computers."
  exit 0
fi

UV=$(command -v uv || true)
[[ -n $UV ]] || die "uv is needed. Install it first: $UV_LINK"

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
mkdir -p "$APP_DIR" "$(dirname "$PLIST")" "$(dirname "$LOG")"
chmod 700 "$APP_DIR"
cp "$HERE/tha_computer.py" "$PROGRAM"

echo "Pairing: type the code shown on the board."
"$UV" run --script "$PROGRAM" pair "$SERVER"

UV_X=$(xml_escape "$UV")
PROGRAM_X=$(xml_escape "$PROGRAM")
LOG_X=$(xml_escape "$LOG")
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>$UV_X</string>
    <string>run</string>
    <string>--script</string>
    <string>$PROGRAM_X</string>
    <string>run</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>ThrottleInterval</key>
  <integer>10</integer>
  <key>StandardOutPath</key>
  <string>$LOG_X</string>
  <key>StandardErrorPath</key>
  <string>$LOG_X</string>
</dict>
</plist>
EOF
plutil -lint "$PLIST" >/dev/null || die "the LaunchAgent is not valid: $PLIST"

launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
: > "$LOG"
launchctl bootstrap "gui/$(id -u)" "$PLIST"

# Asked by the program itself: macOS gives the permission to who asks, and here that would be the Terminal.
echo "If macOS asks to control System Events, choose OK."
for _ in $(seq 90); do
  grep -q "Permission: " "$LOG" && break
  sleep 1
done
if grep -q "Permission: ok" "$LOG"; then
  echo "Done. Tha can now control this computer."
else
  echo "macOS did not give the permission. Open System Settings, Privacy & Security, Automation,"
  echo "allow the program to control System Events, then run ./install.sh again."
fi
