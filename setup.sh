#!/usr/bin/env bash
# Riu Voice Engine - cai / chay tren macOS/Linux: autostart + mo trang cai dat + menu.
#   ./setup.sh              cai (idempotent)
#   ./setup.sh --stop       tat engine
#   ./setup.sh --uninstall  go autostart (giu data/)
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT" || exit 1

chmod +x "scripts/install.sh" "scripts/uninstall.sh" "scripts/stop.sh" 2>/dev/null || true
chmod +x "Riu Voice Engine.command" 2>/dev/null || true

open_host() {
  local port="$1"
  if command -v open >/dev/null 2>&1; then
    open "http://127.0.0.1:$port/settings"
  elif command -v xdg-open >/dev/null 2>&1; then
    xdg-open "http://127.0.0.1:$port/settings" >/dev/null 2>&1 &
  fi
}

case "${1:-}" in
  --stop)
    bash "scripts/stop.sh"
    exit $?
    ;;
  --uninstall)
    bash "scripts/uninstall.sh"
    exit $?
    ;;
  "" )
    ;;
  *)
    echo "Dung: $0 [--stop|--uninstall]"
    exit 2
    ;;
esac

echo "Riu Voice Engine dang cai dat..."
bash "scripts/install.sh" || exit 1

PORT="$(cat data/engine.port 2>/dev/null || echo 8001)"
if [ "$(uname -s)" = "Darwin" ]; then
  launchctl kickstart -k "gui/$(id -u)/com.riu.voiceengine" 2>/dev/null || true
fi

echo "Cho engine san sang (lan dau co the tai model)..."
ready=0
for _ in $(seq 1 180); do
  if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then
    ready=1
    break
  fi
  sleep 1
done

if [ "$ready" -eq 1 ]; then
  open_host "$PORT"
  echo "Engine chay tai http://127.0.0.1:$PORT"
  echo "Tu lan sau, engine tu chay moi khi dang nhap."
else
  echo "[!] Engine chua phan hoi - xem data/logs/engine.log"
  exit 1
fi
