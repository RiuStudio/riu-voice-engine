#!/bin/bash
# clickable launcher cho macOS/Linux - goi setup.sh cung thu muc
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT" || exit 1
bash "setup.sh" "$@"
status=$?
if [ "$status" -ne 0 ]; then
  echo ""
  echo "Loi. Nhan Enter de dong."
  read -r _
fi
exit "$status"
