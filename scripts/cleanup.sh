#!/usr/bin/env bash
# Riu Voice Engine — don dep autostart khi thu muc da bi xoa.
#
# Dung khi nguoi dung xoa/doi thu muc Riu Voice Engine ma khong chay
# "Go cai dat" truoc. LaunchAgent / file .desktop con lai se bao loi moi lan
# dang nhap.
#
#   curl -fsSL https://raw.githubusercontent.com/RiuStudio/riu-voice-engine/main/scripts/cleanup.sh | bash
#
# Chi dong vao entry CUA CHUNG TA: com.riu.voiceengine.plist va
# riu-voice-engine.desktop. Khong dong vao gi khac.
set -uo pipefail

say() { printf '  %s\n' "$1"; }

echo "Riu Voice Engine - don dep autostart"
echo ""

removed=0

# 1. macOS LaunchAgent
PLIST="$HOME/Library/LaunchAgents/com.riu.voiceengine.plist"
if [ "$(uname -s)" = "Darwin" ]; then
  if [ -f "$PLIST" ]; then
    launchctl bootout "gui/$(id -u)/com.riu.voiceengine" 2>/dev/null \
      || launchctl unload "$PLIST" 2>/dev/null || true
    rm -f "$PLIST"
    say "[removed] LaunchAgent: $PLIST"
    removed=1
  else
    say "[absent]  LaunchAgent"
  fi
fi

# 2. Linux autostart entry
DESKTOP="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/riu-voice-engine.desktop"
if [ "$(uname -s)" != "Darwin" ]; then
  if [ -f "$DESKTOP" ]; then
    rm -f "$DESKTOP"
    say "[removed] autostart: $DESKTOP"
    removed=1
  else
    say "[absent]  autostart entry"
  fi
fi

# 3. Process con song (thu muc mat nhung tien trinh van giu cong).
# The folder that held data/engine.port is usually gone by now, so fall back to
# the supervisor's command line: it always carries the port as an argument.
PORT="${RIU_PORT:-}"
if [ -z "$PORT" ] && command -v ps >/dev/null 2>&1; then
  PORT="$(ps ax -o command= 2>/dev/null \
    | sed -n 's/.*supervise\.py.*--port[= ]\([0-9]\{2,5\}\).*/\1/p' \
    | head -1 || true)"
fi
[ -n "${PORT:-}" ] || PORT=8001

found=0
if command -v lsof >/dev/null 2>&1; then
  for pid in $(lsof -ti "tcp:$PORT" 2>/dev/null || true); do
    cmd="$(ps -p "$pid" -o comm= 2>/dev/null || true)"
    case "$cmd" in
      *python*|*Python*)
        kill "$pid" 2>/dev/null && { say "[stopped] pid $pid ($cmd)"; found=1; }
        ;;
      "")
        ;;
      *)
        say "[skipped] pid $pid ($cmd) - khong phai cua chung ta"
        ;;
    esac
  done
fi
[ "$found" -eq 0 ] && say "[absent]  khong co tien trinh nao tren cong $PORT"

# 4. Du lieu con lai (khong tu xoa - chi bao)
echo ""
leftovers=()
for path in "$HOME/Library/Application Support/RiuVoiceEngine" \
            "${XDG_DATA_HOME:-$HOME/.local/share}/RiuVoiceEngine"; do
  [ -d "$path" ] && leftovers+=("$path")
done

if [ ${#leftovers[@]} -gt 0 ]; then
  echo "Thu muc du lieu con lai (xoa tay neu muon):"
  for path in "${leftovers[@]}"; do say "$path"; done
else
  say "Khong con thu muc nao cua Riu Voice Engine."
fi

echo ""
echo "Xong. Lan dang nhap tiep theo se khong con loi."
