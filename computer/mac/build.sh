#!/usr/bin/env bash
# Builds Tha for Mac and checks it: computer/mac/.build/Tha-<version>.dmg. Installs nothing.
# Needs an Apple Silicon Mac with Xcode (or its command line tools) and uv.
set -euo pipefail

PYTHON_VERSION=3.13.18

die() { echo "error: $*" >&2; exit 1; }
[[ $(uname -sm) == "Darwin arm64" ]] || die "this builds on a Mac with Apple Silicon only."
command -v uv >/dev/null || die "uv is needed: https://docs.astral.sh/uv/getting-started/installation/"

cd "$(dirname "${BASH_SOURCE[0]}")"
VERSION=$(cat ../VERSION)
OUT=.build
APP="$OUT/dmg/Tha.app"
DMG="$OUT/Tha-$VERSION.dmg"
MOUNT=""
trap '[[ -z $MOUNT ]] || hdiutil detach -quiet "$MOUNT"' EXIT

rm -rf "$OUT/dmg" "$OUT/check" "$OUT/Tha.iconset" "$DMG"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources" "$OUT/Tha.iconset"

echo "Python $PYTHON_VERSION"
uv python install --quiet --no-bin --install-dir "$OUT/python" "$PYTHON_VERSION"
PY="$APP/Contents/Resources/python"
cp -R "$OUT/python/cpython-$PYTHON_VERSION-macos-aarch64-none" "$PY"
WEBSOCKETS=$(grep -o 'websockets==[0-9.]*' ../tha_computer.py)
# --break-system-packages: this Python is the app's own, not the system's.
uv pip install --quiet --break-system-packages --no-deps --python "$PY/bin/python3.13" "$WEBSOCKETS"
find "$PY/bin" ! -name python3.13 ! -type d -delete
rm -rf "$PY"/{include,share} "$PY"/lib/{pkgconfig,tcl*,tk*,itcl*,thread*,libtcl*,libtk*} \
  "$PY"/lib/python3.13/{test,idlelib,tkinter,turtledemo,ensurepip,config-*,site-packages/pip*} \
  "$PY"/lib/python3.13/lib-dynload/_tkinter*
find "$PY" -name __pycache__ -prune -exec rm -rf {} +

echo "App"
cp ../tha_computer.py "$APP/Contents/Resources/"
cp Info.plist "$APP/Contents/"
for key in CFBundleShortVersionString CFBundleVersion; do
  plutil -replace "$key" -string "$VERSION" "$APP/Contents/Info.plist"
done
for size in 16 32 128 256 512; do
  for scale in 1 2; do
    name="icon_${size}x${size}$([[ $scale == 1 ]] || echo @2x).png"
    sips -s format png -z $((size * scale)) $((size * scale)) ../../docs/assets/logo.svg --out "$OUT/Tha.iconset/$name" >/dev/null
  done
done
iconutil -c icns "$OUT/Tha.iconset" -o "$APP/Contents/Resources/Tha.icns"
swiftc -O -target arm64-apple-macos14 Status.swift Tha.swift -o "$APP/Contents/MacOS/Tha"

echo "Signature (ad hoc)"
find "$PY" -type f \( -name '*.so' -o -name '*.dylib' -o -path '*/bin/*' \) -exec codesign --force --sign - {} + 2>/dev/null
codesign --force --sign - "$APP"

ln -s /Applications "$OUT/dmg/Applications"
hdiutil create -quiet -volname Tha -srcfolder "$OUT/dmg" -format UDZO "$DMG"

echo "Checks on the .dmg"
MOUNT=$(mktemp -d)
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$MOUNT" "$DMG"
mkdir "$OUT/check"
cp -R "$MOUNT/Tha.app" "$OUT/check/"
codesign --verify --deep --strict "$OUT/check/Tha.app"
RES="$PWD/$OUT/check/Tha.app/Contents/Resources"
# An empty environment and home: nothing from this computer can help.
HOME_DIR=$(mktemp -d)
run() { (cd / && env -i HOME="$HOME_DIR" PATH=/usr/bin:/bin "$RES/python/bin/python3.13" -I -B -u "$@"); }
run -c 'import asyncio, ctypes, hashlib, ssl, websockets; hashlib.scrypt(b"", salt=b"", n=2, r=1, p=1)'
if answer=$(run "$RES/tha_computer.py" run --with-parent 2>&1 </dev/null); then die "the program ran without a pairing"; fi
[[ $answer == "Pair the computer first." ]] || die "unexpected answer: $answer"
codesign --verify --deep --strict "$OUT/check/Tha.app" || die "the program changed the app"
rm -rf "$OUT/check" "$HOME_DIR"

echo "$PWD/$DMG  $(du -h "$DMG" | cut -f1)"
