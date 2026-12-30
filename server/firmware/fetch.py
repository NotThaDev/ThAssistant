"""Runs in the Docker build: downloads the firmware named in firmware.json from its GitHub release and checks it."""
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

URL = "https://github.com/NotThaDev/ThAssistant/releases/download/firmware-v{version}/{file}"

here = Path(__file__).resolve().parent
manifest = json.loads((here / "firmware.json").read_text())
if manifest["version"] is None:
    print("no firmware published yet")
    sys.exit()
for part, entry in manifest.items():
    if part == "version":
        continue
    path = here / entry["file"]
    if not path.exists():  # already there after `install.sh --release`, to try a firmware before publishing it
        with urllib.request.urlopen(URL.format(version=manifest["version"], file=entry["file"]), timeout=60) as answer:
            path.write_bytes(answer.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        sys.exit(f"{entry['file']} is not the file named in firmware.json: SHA-256 differs")
    print(f"{entry['file']} {manifest['version']} ok")
