#!/usr/bin/env bash
# Builds the ThAssistant firmware (xiaozhi-esp32 + our patch and board) and flashes it over USB.
# Usage: ./install.sh [--build-only] [http://<computer-address>:8001/xiaozhi/ota/]
#        ./install.sh --local     builds this folder for the "Update" button of the web page, flashes nothing
#        ./install.sh --release   the same, for the published firmware: CI runs it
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
OUT=""  # with a value: put the files for the server there instead of flashing
URL=""
for arg in "$@"; do
  case "$arg" in
    --build-only) BUILD_ONLY=1 ;;
    --local) OUT="$HERE/../server/firmware/local" ;;
    --release) OUT="$HERE/../server/firmware" ;;
    --*) die "unknown option: $arg" ;;
    *) URL="$arg" ;;
  esac
done

# The URL goes into sdkconfig as CONFIG_OTA_URL="...", so quotes and spaces would break it.
if [[ -n $URL ]] && [[ $URL != http://* || $URL == *[[:space:]\"\']* ]]; then
  die "the server address must start with http:// and contain no quotes or spaces: $URL"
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

VERSION="$(cat "$HERE/VERSION")"
[[ $VERSION =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "firmware/VERSION must be like 1.2.3: $VERSION"

if [[ -n $OUT ]]; then
  [[ -z $URL ]] || die "this option takes no address: the board keeps the one it uses"
  # Another name at every build, so the web page sees that it is new.
  [[ $OUT != */local ]] || VERSION="$VERSION-local.$(date +%m%d%H%M%S)"
  echo "Version $VERSION, with no server address"
else
  if [[ -z $URL ]]; then
    URL="http://$(default_ip):8001/xiaozhi/ota/"
  fi
  echo "Server address: $URL (pass another one as argument if this is wrong)"
fi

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

# The board reports our version, not the one of xiaozhi.
grep -q '^set(PROJECT_VER "' CMakeLists.txt || die "PROJECT_VER not found in xiaozhi-esp32 $XIAOZHI_VERSION"
sed "s/^set(PROJECT_VER .*/set(PROJECT_VER \"$VERSION\")/" CMakeLists.txt > CMakeLists.tmp && mv CMakeLists.tmp CMakeLists.txt

# Only the copy gets the address: tracked files never contain it.
python3 - "main/boards/$BOARD/config.json" "$URL" <<'PY'
import json, sys
path, url = sys.argv[1], sys.argv[2]
with open(path) as f:
    cfg = json.load(f)
for build in cfg["builds"]:
    build.setdefault("sdkconfig_append", []).append(f'CONFIG_OTA_URL="{url}"')
with open(path, "w") as f:
    json.dump(cfg, f, indent=4)
    f.write("\n")
PY

echo "Building (the first build can take 30 minutes)..."
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$SRC:/project" -w /project \
  "$IDF_IMAGE" python scripts/build.py "$BOARD" --wake-word "$WAKE_WORD"

if [[ -n $OUT ]]; then
  rm -f "$OUT/firmware.json"  # written last: a running server never sees half of the files
  # The licenses of everything that ends in the firmware, to publish with it.
  {
    printf '== ThAssistant ==\n\n'
    cat "$HERE/../LICENSE"
    printf '\n== ESP-IDF ==\n\n'
    docker run --rm --entrypoint cat "$IDF_IMAGE" /opt/esp/idf/LICENSE
    for file in LICENSE managed_components/*/LICENSE*; do
      printf '\n== %s ==\n\n' "$file"
      cat "$file"
    done
  } > "$OUT/licenses.txt"
  python3 - "$OUT" "$VERSION" <<'PY'
import hashlib, json, pathlib, sys
out, version = pathlib.Path(sys.argv[1]), sys.argv[2]
names = {"bootloader.bin": "bootloader", "partition-table.bin": "partitions", "ota_data_initial.bin": "otadata",
         "xiaozhi.bin": "app", "generated_assets.bin": "assets"}
manifest = {"version": version}
# Each line after the first is "<address> <file>", as esptool wants them.
for line in pathlib.Path("build/flash_args").read_text().splitlines()[1:]:
    address, file = line.split()
    name, data = names.pop(pathlib.Path(file).name), (pathlib.Path("build") / file).read_bytes()
    (out / f"{name}.bin").write_bytes(data)
    manifest[name] = {"file": f"{name}.bin", "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                      "address": int(address, 16)}
if names:
    sys.exit(f"error: missing in build/flash_args: {', '.join(names)}")
(out / "firmware.tmp").write_text(json.dumps(manifest, indent=2) + "\n")
(out / "firmware.tmp").rename(out / "firmware.json")
PY
  echo "Firmware $VERSION is ready, nothing flashed. Install it from the Board page of the web page."
  exit 0
fi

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
