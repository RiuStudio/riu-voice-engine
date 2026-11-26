#!/usr/bin/env bash
# Bấm đúp (macOS/Linux) hoặc chạy: go autostart + tat engine, giu data/ (tu dien, cai dat).
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bash "$ROOT/scripts/uninstall.sh"
echo ""
read -r -p "Xoa luon du lieu va tu dien? (y/N) " answer
case "$answer" in
  y|Y) rm -rf "$ROOT/data" && echo "Da xoa data/." ;;
  *) echo "Giu nguyen data/." ;;
esac
echo ""
read -r -p "Nhan Enter de dong." _
