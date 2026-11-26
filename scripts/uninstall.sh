#!/usr/bin/env bash
# Riu Voice Engine - go autostart + tat engine (giu data/).
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.riu.voiceengine.plist"
DESKTOP="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/riu-voice-engine.desktop"

if [ "$(uname -s)" = "Darwin" ]; then
  launchctl bootout "gui/$(id -u)/com.riu.voiceengine" 2>/dev/null || launchctl unload "$PLIST" 2>/dev/null || true
  rm -f "$PLIST"
else
  rm -f "$DESKTOP"
fi

# stop.sh handles supervisor + engine + port fallback; it also clears engine.pid.
bash "$ROOT/scripts/stop.sh" 2>/dev/null || true

echo "Da go autostart cua Riu Voice Engine."

