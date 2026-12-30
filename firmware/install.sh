#!/usr/bin/env bash
# Builds the ThAssistant firmware (xiaozhi-esp32 + our patch and board) and flashes it over USB.
# Usage: ./install.sh [--build-only] [--ca root.crt] [http(s)://<server>/xiaozhi/ota/]
# --ca adds the root certificate of a server with WEB_CERT=local (needs an https:// address).
set -euo pipefail

XIAOZHI_VERSION=v2.6.1
# Pinned by digest: the tag alone can move. Get the digest with: docker buildx imagetools inspect espressif/idf:release-v6.1
IDF_IMAGE="espressif/idf@sha256:fa1b85b314e104e8b27db06c51ba232fce83146118b7c22858fb71d668d66d39"
ESPTOOL_VERSION=5.7.0
BOARD=tha-freenove-2.8
WAKE_WORD=custom  # the word is in the board's config.json

die() { echo "error: $*" >&2; exit 1; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="$HERE/.build"
SRC="$BUILD_DIR/xiaozhi"

BUILD_ONLY=0
URL=""
CA=""
while (( $# )); do
  case "$1" in
    --build-only) BUILD_ONLY=1 ;;
    --ca)
      [[ $# -ge 2 && -n $2 ]] || die "--ca needs a file"
      CA=$2
      shift ;;
    *) URL="$1" ;;
  esac
  shift
done

# The URL goes into sdkconfig as CONFIG_OTA_URL="...", so quotes and spaces would break it.
if [[ -n $URL ]] && [[ ( $URL != http://* && $URL != https://* ) || $URL == *[[:space:]\"\']* ]]; then
  die "the server address must start with http:// or https:// and contain no quotes or spaces: $URL"
fi

if [[ -n $CA ]]; then
  [[ $URL == https://* ]] || die "--ca needs an https:// address"
  [[ -r $CA ]] || die "cannot read $CA"
  if ! grep -q "BEGIN CERTIFICATE" "$CA"; then die "$CA is not a certificate (no BEGIN CERTIFICATE)"; fi
  if grep -q "PRIVATE KEY" "$CA"; then die "$CA contains a private key: never put root.key in a firmware"; fi
  # The script changes directory later, so keep an absolute path.
  CA="$(cd "$(dirname "$CA")" && pwd)/$(basename "$CA")"
fi

default_ip() {
  local iface="" ip=""
  case "$(uname -s)" in
    Darwin)
      iface=$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')
      ip=$(ipconfig getifaddr "$iface" 2>/dev/null || true) ;;
    Linux)
      ip=$(ip route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") {print $(i + 1); exit}}') ;;
  esac
  [[ -n $ip ]] || die "cannot find this computer's address: pass it as argument"
  echo "$ip"
}

if [[ -z $URL ]]; then
  URL="http://$(default_ip):8001/xiaozhi/ota/"
fi
echo "Server address: $URL (pass another one as argument if this is wrong)"

# Clone only when missing, or replace a checkout of another version.
mkdir -p "$BUILD_DIR"
if [[ -d $SRC/.git ]] && [[ "$(git -C "$SRC" describe --tags --exact-match 2>/dev/null || true)" != "$XIAOZHI_VERSION" ]]; then
  rm -rf "$SRC"
fi
if [[ ! -d $SRC/.git ]]; then
  git clone --depth 1 -b "$XIAOZHI_VERSION" https://github.com/78/xiaozhi-esp32 "$SRC"
fi

# Start from the clean upstream files every run, so the patch and board never stack up.
cd "$SRC"
git checkout -- .
rm -rf main/boards/"$BOARD"
git apply "$HERE/xiaozhi.patch" \
  || die "xiaozhi.patch does not fit xiaozhi-esp32 $XIAOZHI_VERSION: fix the patch in firmware/ (see the file named above)"
cp -R "$HERE/boards/$BOARD" main/boards/
rm -f tha-root.pem
if [[ -n $CA ]]; then
  cp "$CA" tha-root.pem
fi

# Only the copy gets the address: tracked files never contain it.
python3 - "main/boards/$BOARD/config.json" "$URL" "$CA" <<'PY'
import json, sys
path, url, ca = sys.argv[1], sys.argv[2], sys.argv[3]
with open(path) as f:
    cfg = json.load(f)
for build in cfg["builds"]:
    append = build.setdefault("sdkconfig_append", [])
    append.append(f'CONFIG_OTA_URL="{url}"')
    if ca:
        append.append("CONFIG_MBEDTLS_CUSTOM_CERTIFICATE_BUNDLE=y")
        append.append('CONFIG_MBEDTLS_CUSTOM_CERTIFICATE_BUNDLE_PATH="tha-root.pem"')
with open(path, "w") as f:
    json.dump(cfg, f, indent=4)
    f.write("\n")
PY

echo "Building (the first build can take 30 minutes)..."
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$SRC:/project" -w /project \
  "$IDF_IMAGE" python scripts/build.py "$BOARD" --wake-word "$WAKE_WORD"

if (( BUILD_ONLY )); then
  echo "Build done (--build-only): nothing flashed."
  exit 0
fi

shopt -s nullglob
ports=(/dev/cu.usbmodem* /dev/cu.usbserial* /dev/cu.wchusbserial* /dev/ttyUSB* /dev/ttyACM*)
if (( ${#ports[@]} == 0 )); then
  echo "Firmware built, no board found: connect the board by USB and run again."
  exit 0
fi
if (( ${#ports[@]} > 1 )); then
  [[ -t 0 ]] || die "more than one serial port (${ports[*]}): run again in a terminal to choose one"
  echo "More than one serial port, which one is the board?"
  select PORT in "${ports[@]}"; do [[ -n ${PORT:-} ]] && break; done
else
  PORT=${ports[0]}
fi

command -v uvx >/dev/null || die "uvx not found: install uv (brew install uv) and run again"

# Each part at its own address: the merged file would erase Wi-Fi and pairing.
cd "$SRC/build"
[[ -f flash_args ]] || die "flash_args not found in $SRC/build"
echo "Flashing $PORT..."
uvx --from "esptool==$ESPTOOL_VERSION" esptool --chip esp32s3 -p "$PORT" -b 460800 write-flash @flash_args
echo "Firmware installed on $PORT."
