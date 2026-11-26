#!/usr/bin/env bash
# Riu Voice Engine - tat engine dang chay (giu nguyen cai dat va tu dien).
# Cong lay tu data/engine.port (install.sh ghi, engine cap nhat khi khoi dong),
# mac dinh 8001; dat RIU_PORT de ep cong khac (dung cho test).
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${RIU_PORT:-}"
if [ -z "$PORT" ] && [ -f "$ROOT/data/engine.port" ]; then
  PORT="$(tr -d '[:space:]' <"$ROOT/data/engine.port" 2>/dev/null || true)"
fi
[ -n "$PORT" ] || PORT=8001

stopped=0

# 1. Supervisor (scripts.supervise) keeps restarting the engine, so stop it first;
#    otherwise killing app.main just makes the supervisor relaunch it.
for pid in $(pgrep -f "$ROOT.*scripts\.supervise" 2>/dev/null || true); do
  kill "$pid" 2>/dev/null && stopped=1
done

# 2. The engine process itself (matched by this install folder, not just the port,
#    so a different copy on the same machine is left alone).
for pid in $(pgrep -f "$ROOT.*app\.main" 2>/dev/null || true); do
  kill "$pid" 2>/dev/null && stopped=1
done

# 3. Anything still listening on the port (lsof, else ss/netstat).
if command -v lsof >/dev/null 2>&1; then
  for pid in $(lsof -ti "tcp:$PORT" 2>/dev/null || true); do
    kill "$pid" 2>/dev/null && stopped=1
  done
elif command -v ss >/dev/null 2>&1; then
  for pid in $(ss -lptnH "sport = :$PORT" 2>/dev/null | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u); do
    kill "$pid" 2>/dev/null && stopped=1
  done
fi

if [ "$stopped" -eq 1 ]; then
  echo "Da tat Riu Voice Engine (cong $PORT)."
else
  echo "Engine khong chay."
fi

rm -f "$ROOT/data/engine.pid"
