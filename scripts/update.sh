#!/usr/bin/env bash
# Riu Voice Engine - cai ban moi ghi de len ban dang chay (macOS/Linux).
#
# Do app/updater.py goi sau khi da tai + giai nen + kiem tra checksum. Engine
# dang chay giu file nen khong the tu ghi de: script nay doi engine thoat, chep
# cay moi (app/, scripts/, runtime/, file goc) len thu muc cai, GIU NGUYEN data/
# roi chay lai install.sh de khoi dong engine.
#
#   update.sh <root> <staging> <version>
set -uo pipefail

ROOT="${1:?thieu root}"
STAGING="${2:?thieu staging}"
VERSION="${3:?thieu version}"

DATA="$ROOT/data"
UPDATES="$DATA/updates"
STATUS="$UPDATES/status.json"
PORT="8001"

status() {
  local state="$1" message="$2"
  mkdir -p "$UPDATES" 2>/dev/null || true
  printf '{"state":"%s","message":"%s","version":"%s","at":%s}' \
    "$state" "$message" "$VERSION" "$(date +%s)" >"$STATUS" 2>/dev/null || true
}

if [ -f "$DATA/engine.port" ]; then
  raw="$(tr -d '[:space:]' <"$DATA/engine.port" 2>/dev/null || true)"
  case "$raw" in ''|*[!0-9]*) ;; *) PORT="$raw" ;; esac
fi

status stopping "Dang dung engine..."

# macOS: KeepAlive would restart the engine while we replace its files.
if [ "$(uname -s)" = "Darwin" ] && command -v launchctl >/dev/null 2>&1; then
  launchctl bootout "gui/$(id -u)/com.riu.voiceengine" >/dev/null 2>&1 || true
fi

# Only processes running from THIS folder - another copy of the engine must
# keep running.
if command -v pgrep >/dev/null 2>&1; then
  pkill -f "$ROOT/runtime" >/dev/null 2>&1 || true
  pkill -f "app.main --port $PORT --data-dir $ROOT/data" >/dev/null 2>&1 || true
  pkill -f "PYTHONPATH=$ROOT" >/dev/null 2>&1 || true
fi
for _ in $(seq 1 40); do
  if ! curl -fsS --max-time 1 "http://127.0.0.1:$PORT/health" >/dev/null 2>&1; then break; fi
  sleep 0.25
done
sleep 0.4

if [ ! -d "$STAGING/app" ]; then
  status error "Goi cap nhat khong hop le (thieu app/): $STAGING"
  exit 1
fi

status copying "Dang cai ban $VERSION..."

copy_tree() {
  local from="$1" to="$2" mirror="$3"
  if [ ! -d "$from" ]; then return 0; fi
  mkdir -p "$to"
  if command -v rsync >/dev/null 2>&1; then
    if [ "$mirror" = "mirror" ]; then
      rsync -a --delete "$from/" "$to/"
    else
      rsync -a "$from/" "$to/"
    fi
  else
    cp -R "$from/." "$to/"
  fi
}

# app/ and scripts/ mirror so modules removed upstream disappear too; runtime/
# is additive so nothing a running build needs is deleted.
copy_tree "$STAGING/app" "$ROOT/app" mirror || { status error "chep app/ that bai"; exit 1; }
copy_tree "$STAGING/scripts" "$ROOT/scripts" mirror || { status error "chep scripts/ that bai"; exit 1; }
copy_tree "$STAGING/runtime" "$ROOT/runtime" add || { status error "chep runtime/ that bai"; exit 1; }

# Top-level files. data/ is a folder and is skipped on purpose.
for file in "$STAGING"/*; do
  [ -f "$file" ] || continue
  cp -f "$file" "$ROOT/" 2>/dev/null || true
done

status starting "Dang khoi dong lai engine..."
if [ -f "$ROOT/scripts/install.sh" ]; then
  bash "$ROOT/scripts/install.sh" >/dev/null 2>&1 || { status error "install.sh that bai"; exit 1; }
fi

if [ "$(uname -s)" = "Darwin" ] && command -v launchctl >/dev/null 2>&1; then
  launchctl kickstart -k "gui/$(id -u)/com.riu.voiceengine" >/dev/null 2>&1 || true
else
  PY="$ROOT/runtime/bin/python3"
  [ -x "$PY" ] || PY="$(command -v python3 || true)"
  if [ -n "${PY:-}" ]; then
    ( cd "$ROOT" && PYTHONPATH="$ROOT" PYTHONUNBUFFERED=1 nohup "$PY" -m scripts.supervise >/dev/null 2>&1 & ) || true
  fi
fi

rm -rf "$STAGING" 2>/dev/null || true
rm -f "$UPDATES"/*.zip 2>/dev/null || true

status done "Da cap nhat len $VERSION"
