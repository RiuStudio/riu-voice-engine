#!/usr/bin/env bash
# Bấm đúp (macOS/Linux) hoặc chạy: mo trang cai dat, khoi dong engine neu chua chay.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 1

PORT="$(cat data/engine.port 2>/dev/null | tr -d '[:space:]' || true)"
[ -n "$PORT" ] || PORT=8001

alive=0
if curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then alive=1; fi

if [ "$alive" -eq 0 ]; then
  echo "Engine chua chay. Dang khoi dong..."
  PY="$ROOT/runtime/bin/python3"
  [ -x "$PY" ] || PY="$(command -v python3 || true)"
  if [ -n "${PY:-}" ]; then
    PYTHONPATH="$ROOT" nohup "$PY" -m scripts.supervise >>"$ROOT/data/logs/supervisor.log" 2>&1 &
    for _ in $(seq 1 30); do
      curl -fsS --max-time 2 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1 && break
      sleep 1
    done
  fi
fi

if command -v open >/dev/null 2>&1; then
  open "http://127.0.0.1:$PORT/settings"
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "http://127.0.0.1:$PORT/settings" >/dev/null 2>&1 &
fi

echo "Mo http://127.0.0.1:$PORT/settings"
