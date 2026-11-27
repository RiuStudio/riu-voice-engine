#!/usr/bin/env bash
# Build a portable Riu Voice Engine folder (macOS arm64/x64, Linux x64).
#   ./scripts/build-portable.sh                     # tu dong nhan dien may
#   PY_TARGET=macos-arm64 ./scripts/build-portable.sh
#
# Same guarantees as build-portable.ps1:
#   - stage folder is always deleted first (never copy over an old tree)
#   - only the zip is published; the unpacked stage is removed afterwards
#   - VERSION.txt is stamped with version + git commit + build time (no BOM)
#   - the finished zip is re-read and rejected if it still carries the known-bad
#     pattern in install.ps1 / is missing a dependency
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(head -n1 "$ROOT/VERSION.txt" 2>/dev/null | tr -d '[:space:]' || true)"
[ -n "$VERSION" ] || VERSION="1.0.0"
DIST="$ROOT/dist"
WORK="$DIST/.build"
STAGE="$WORK/Riu-Voice-Engine"
CACHE="$DIST/.cache"

uname_s="$(uname -s)"
uname_m="$(uname -m)"
case "$uname_s" in
  Darwin) [ "$uname_m" = "arm64" ] && TARGET="${PY_TARGET:-macos-arm64}" || TARGET="${PY_TARGET:-macos-x64}" ;;
  *) TARGET="${PY_TARGET:-linux-x64}" ;;
esac

case "$TARGET" in
  macos-arm64) TRIPLE="aarch64-apple-darwin";     PLATFORM="macos-arm64" ;;
  macos-x64)   TRIPLE="x86_64-apple-darwin";      PLATFORM="macos-x64" ;;
  linux-x64)   TRIPLE="x86_64-unknown-linux-gnu"; PLATFORM="linux-x64" ;;
  *) echo "TARGET khong hop le: $TARGET"; exit 1 ;;
esac

echo "== Riu Voice Engine $VERSION ($TARGET) =="

# Cross-platform builds are impossible: the runtime ships a native interpreter
# (Mach-O on macOS, ELF on Linux, PE on Windows) and `pip install` must execute
# it to resolve wheels. Building macOS from Linux/WSL fails with
# "cannot execute binary file: Exec format error". Fail fast with a clear message.
case "$TARGET" in
  macos-*) HOST_FAMILY="darwin" ;;
  linux-*) HOST_FAMILY="linux" ;;
esac
case "$uname_s" in
  Darwin) BUILD_FAMILY="darwin" ;;
  Linux)  BUILD_FAMILY="linux" ;;
  *)      BUILD_FAMILY="other" ;;
esac
if [ "$HOST_FAMILY" != "$BUILD_FAMILY" ]; then
  echo "Khong the build $TARGET tren $(uname -s)."
  echo "Runtime la binary native ($TARGET chi chay tren may tuong ung), nen pip khong the"
  echo "cai thu vien tu mot he dieu hanh khac. Hay chay lenh nay tren may $HOST_FAMILY that"
  echo "(hoac runner CI dung OS tuong ung)."
  exit 1
fi

# 0. Pre-flight: needed to resolve the runtime and zip the result.
command -v zip >/dev/null 2>&1 || { echo "Thieu 'zip'. Cai: apt install zip / brew install zip"; exit 1; }
command -v curl >/dev/null 2>&1 || { echo "Thieu 'curl'."; exit 1; }

# 1. Fresh stage.
rm -rf "$STAGE"
mkdir -p "$STAGE" "$CACHE"

# 2. Resolve + fetch python-build-standalone (install_only: ships pip + ssl).
#    Parse JSON with python instead of grep: the asset names contain '+' and the
#    old grep pattern silently matched nothing and aborted the whole build.
PY_BOOT="$(command -v python3 || true)"
[ -n "$PY_BOOT" ] || { echo "Thieu python3 de build."; exit 1; }

echo "Tim ban Python 3.12 moi nhat ($TRIPLE)..."
ASSET_INFO="$("$PY_BOOT" - "$TRIPLE" <<'PY'
import json, sys, urllib.request
triple = sys.argv[1]
req = urllib.request.Request(
    "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest",
    headers={"User-Agent": "riu-voice-engine-build"},
)
data = json.load(urllib.request.urlopen(req, timeout=60))
for asset in data["assets"]:
    name = asset["name"]
    if name.startswith("cpython-3.12.") and name.endswith(f"-{triple}-install_only_stripped.tar.gz"):
        print(data["tag_name"])
        print(name)
        print(asset["browser_download_url"])
        break
PY
)"
TAG="$(printf '%s\n' "$ASSET_INFO" | sed -n '1p')"
ASSET_NAME="$(printf '%s\n' "$ASSET_INFO" | sed -n '2p')"
ASSET_URL="$(printf '%s\n' "$ASSET_INFO" | sed -n '3p')"
[ -n "$ASSET_NAME" ] || { echo "Khong tim thay asset Python 3.12 cho $TRIPLE"; exit 1; }

ARCHIVE="$CACHE/$ASSET_NAME"
if [ ! -f "$ARCHIVE" ]; then
  echo "Tai $ASSET_NAME ..."
  curl -fL --progress-bar "$ASSET_URL" -o "$ARCHIVE"
fi

echo "Giai nen runtime..."
mkdir -p "$WORK/runtime-src"
tar -xzf "$ARCHIVE" -C "$WORK/runtime-src"
mv "$WORK/runtime-src/python" "$STAGE/runtime"

# 3. Install deps into the STAGED runtime (never the host python).
PY="$STAGE/runtime/bin/python3"
echo "Cai thu vien..."
"$PY" -m pip install --quiet --no-warn-script-location --upgrade pip || true

# vieneu declares gradio (~76 MB) + librosa (~420 MB with numba/llvmlite/
# scipy/scikit-learn/pandas). The engine is headless and never analyses audio:
# app/tests/test_no_gradio.py and test_no_librosa.py prove neither is imported.
# So install vieneu itself without its dependency tree, then the deps we do use.
SP="$("$PY" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
"$PY" -m pip install --quiet --no-warn-script-location --no-deps "vieneu>=3.8.5"
grep -v '^vieneu' "$ROOT/requirements.txt" > "$STAGE/.reqs.txt"
"$PY" -m pip install --quiet --no-warn-script-location -r "$STAGE/.reqs.txt"
rm -f "$STAGE/.reqs.txt"

echo "Kiem tra thu vien..."
"$PY" -c "import vieneu, fastapi, uvicorn, numpy, soundfile, regex; print('  deps OK')"

# Trim: drop build tooling, caches and test suites that are not runtime code.
echo "Trim runtime..."
"$PY" -m pip uninstall -y --quiet pip setuptools wheel 2>/dev/null || true
for pkg in gradio gradio_client librosa numba llvmlite scipy sklearn pandas; do
  rm -rf "$SP/$pkg" "$SP/${pkg}"-*.dist-info "$SP/${pkg}"_*.dist-info 2>/dev/null || true
done
find "$SP" -maxdepth 1 -type d -name "__pycache__" -prune -exec rm -rf {} + 2>/dev/null || true
find "$SP" -type d \( -name tests -o -name test -o -name "__pycache__" \) -prune -exec rm -rf {} + 2>/dev/null || true
find "$SP" -type f \( -name "*.pyx" -o -name "*.pxd" -o -name "*.c" -o -name "*.h" \) -delete 2>/dev/null || true

# Trim must not break the engine: prove imports again.
"$PY" -c "import vieneu, fastapi, uvicorn, numpy, soundfile, regex; print('  deps OK sau trim')"

# 4. App files.
echo "Sao chep ma nguon..."
for item in app scripts data moistdata; do
  [ -e "$ROOT/$item" ] && cp -R "$ROOT/$item" "$STAGE/"
done
for item in "Riu Voice Engine.bat" "Riu Voice Engine.command" "cleanup.bat" "setup.sh" "README.txt" "requirements.txt" "THIRD-PARTY-NOTICES.txt"; do
  [ -e "$ROOT/$item" ] || { echo "Thieu $item trong source."; exit 1; }
  cp "$ROOT/$item" "$STAGE/"
done

# Apache-2.0 (vieneu) requires shipping the license text with the distribution.
[ -f "$ROOT/LICENSES/Apache-2.0.txt" ] || { echo "Thieu LICENSES/Apache-2.0.txt (yeu cau cua Apache-2.0)."; exit 1; }
cp -R "$ROOT/LICENSES" "$STAGE/"

# Build-only tooling must not ship.
for name in build-portable.ps1 build-portable.sh lint-ps1.ps1 verify-portable.ps1 run-pipeline.ps1; do
  rm -f "$STAGE/scripts/$name"
done

find "$STAGE" -type d -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
# Per-machine state never ships.
rm -rf "$STAGE/data/logs" "$STAGE/data"/*.pid "$STAGE/data/engine.port" \
       "$STAGE/data/settings.json" "$STAGE/data/dictionary.json" 2>/dev/null || true
[ -f "$STAGE/data/start-engine.vbs" ] || { echo "Thieu data/start-engine.vbs trong stage."; exit 1; }

# Engine code must import with the staged runtime and nothing else.
echo "Kiem tra engine import..."
"$PY" -c "import sys; sys.path.insert(0, '$STAGE'); import app.api, scripts.supervise; print('  engine imports OK')"

# 5. Version stamp (no BOM).
COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo '(unknown)')"
BUILT="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
printf '%s\ncommit: %s\nbuilt:  %s\n' "$VERSION" "$COMMIT" "$BUILT" > "$STAGE/VERSION.txt"
echo "Stamp: $VERSION / $COMMIT / $BUILT"

chmod +x "$STAGE/Riu Voice Engine.command" "$STAGE/setup.sh" "$STAGE/scripts/"*.sh

# 6. Zip, then delete the stage so only the zip remains.
mkdir -p "$DIST"
OUT="$DIST/Riu-Voice-Engine-v$VERSION-$PLATFORM.zip"
rm -f "$OUT"
echo "Dong goi $(basename "$OUT") ..."
(cd "$STAGE" && zip -qr "$OUT" .)
rm -rf "$WORK"

# 7. Self-check: read the shipped files back OUT of the zip.
echo "Kiem tra zip..."
listing="$(unzip -Z1 "$OUT" 2>/dev/null || true)"
missing=""
for required in app/api.py scripts/install.ps1 scripts/install.sh scripts/stop.sh scripts/stop.ps1 \
                scripts/cleanup.ps1 scripts/cleanup.sh scripts/uninstall.ps1 \
                cleanup.bat "moistdata/Don autostart.bat" "moistdata/Don autostart.command" \
                scripts/supervise.py requirements.txt VERSION.txt data/start-engine.vbs setup.sh \
                THIRD-PARTY-NOTICES.txt LICENSES/Apache-2.0.txt; do
  # grep -Fx: exact whole-line match. -qx would also match on a trailing-whitespace
  # variant, and `printf "$listing"` adds a blank line that breaks naive checks.
  grep -Fxq "$required" <<<"$listing" || missing="$missing $required"
done
[ -z "$missing" ] || { echo "Zip thieu:$missing"; exit 1; }
if grep -Fxq "runtime/bin/python3" <<<"$listing"; then
  echo "  runtime/bin/python3 co trong zip"
else
  echo "Zip thieu runtime/bin/python3"; exit 1
fi
unzip -p "$OUT" requirements.txt | grep -q '^regex' || { echo "requirements.txt trong zip thieu regex"; exit 1; }
unzip -p "$OUT" scripts/install.ps1 | grep -q 'VbsArgument' || { echo "install.ps1 trong zip khong phai ban da sua"; exit 1; }
if unzip -p "$OUT" scripts/install.ps1 | grep -qE -- '-[A-Za-z]+[[:space:]]+""""[[:space:]]*\+'; then
  echo "install.ps1 trong zip con mau loi -ArgumentList ... +"; exit 1
fi
unzip -p "$OUT" VERSION.txt | head -n1 | grep -qx "$VERSION" || { echo "VERSION.txt trong zip sai version"; exit 1; }
if [ "$COMMIT" != "(unknown)" ]; then
  unzip -p "$OUT" VERSION.txt | grep -q "$COMMIT" || { echo "VERSION.txt trong zip sai commit"; exit 1; }
fi

SIZE_MB="$(du -m "$OUT" | cut -f1)"
echo ""
echo "Xong: $OUT (${SIZE_MB} MB)"
echo "Ban nay: $VERSION / $COMMIT / $BUILT"
