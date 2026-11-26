#!/usr/bin/env bash
# Bấm đúp (macOS/Linux) hoặc chạy: mo tu dien phat am.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="$(cat "$ROOT/data/engine.port" 2>/dev/null | tr -d '[:space:]' || true)"
[ -n "$PORT" ] || PORT=8001

URL="http://127.0.0.1:$PORT/settings#dictionary"
if command -v open >/dev/null 2>&1; then
  open "$URL"
elif command -v xdg-open >/dev/null 2>&1; then
  xdg-open "$URL" >/dev/null 2>&1 &
fi
echo "Mo $URL"
