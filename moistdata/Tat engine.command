#!/usr/bin/env bash
# Bấm đúp (macOS/Linux) hoặc chạy: tat engine dang chay.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bash "$ROOT/scripts/stop.sh"
echo ""
read -r -p "Nhan Enter de dong." _
