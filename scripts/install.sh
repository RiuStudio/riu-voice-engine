#!/usr/bin/env bash
# Riu Voice Engine - cai tu khoi dong cung macOS/Linux (per-user, khong can sudo).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/runtime"
PY="$RUNTIME/bin/python3"
[ -x "$PY" ] || PY="$(command -v python3 || true)"

if [ -z "${PY:-}" ] || [ ! -x "$PY" ]; then
  echo "Chua co Python. Hay chay file 'Riu Voice Engine.command' truoc."
  exit 1
fi

mkdir -p "$ROOT/data" "$ROOT/data/logs"
chmod +x "$ROOT/scripts/"*.sh 2>/dev/null || true
chmod +x "$ROOT/Riu Voice Engine.command" 2>/dev/null || true

# Record the port now: stop.sh/uninstall.sh read data/engine.port, and the engine
# only writes it once it is already running. Without this, a fresh install that
# never came up cannot be stopped (the port would fall back to 8001).
PORT="${RIU_PORT:-8001}"
printf '%s' "$PORT" > "$ROOT/data/engine.port"

# Fail loudly here rather than leaving a silent engine that never starts.
# `set -e` would exit before we could print anything, so disable it for this one
# command and judge the exit code ourselves. stdin comes from /dev/null so the
# check can never swallow a caller's input.
set +e
"$PY" -c "import sys; sys.path.insert(0, r'$ROOT'); import app.api, scripts.supervise; print('launcher OK')" \
  </dev/null >"$ROOT/data/logs/launcher-check.log" 2>&1
SMOKE=$?
set -e
if [ "$SMOKE" -ne 0 ]; then
  echo "Khong import duoc engine (exit $SMOKE). Chi tiet:"
  tail -n 5 "$ROOT/data/logs/launcher-check.log" 2>/dev/null || true
  echo "Xem day du: $ROOT/data/logs/launcher-check.log"
  exit 1
fi

PLIST="$HOME/Library/LaunchAgents/com.riu.voiceengine.plist"
DESKTOP="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/riu-voice-engine.desktop"

if [ "$(uname -s)" = "Darwin" ]; then
  mkdir -p "$HOME/Library/LaunchAgents"
  cat > "$PLIST" <<PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.riu.voiceengine</string>
  <key>ProgramArguments</key>
  <array>
    <string>$PY</string>
    <string>-m</string>
    <string>app.main</string>
    <string>--port</string>
    <string>$PORT</string>
    <string>--data-dir</string>
    <string>$ROOT/data</string>
  </array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PYTHONPATH</key><string>$ROOT</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key>
  <dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>10</integer>
  <key>StandardOutPath</key><string>$ROOT/data/logs/engine.log</string>
  <key>StandardErrorPath</key><string>$ROOT/data/logs/engine.err.log</string>
</dict>
</plist>
PLIST_EOF

  launchctl bootout "gui/$(id -u)/com.riu.voiceengine" 2>/dev/null || true
  # skip kickstart on first bootstrap: setup.sh starts it after installing so the
  # engine has a chance to load before we report success.
  launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null || launchctl load -w "$PLIST" 2>/dev/null || true
  echo "Da cai LaunchAgent: $PLIST"
else
  mkdir -p "$(dirname "$DESKTOP")"
  cat > "$DESKTOP" <<DESKTOP_EOF
[Desktop Entry]
Type=Application
Name=Riu Voice Engine
Comment=On-device Vietnamese TTS for RiuStudio
Exec=env PYTHONPATH=$ROOT $PY -m app.main --port $PORT --data-dir $ROOT/data
Path=$ROOT
Terminal=false
X-GNOME-Autostart-enabled=true
DESKTOP_EOF
  echo "Da cai autostart: $DESKTOP"
fi
