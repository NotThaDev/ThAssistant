"""Run with: python3 firmware/tests/test_builder.py"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import builder

with tempfile.TemporaryDirectory() as name:
    root = Path(name)
    builder.SOURCE, builder.LATEST, builder.LAST = root / "firmware", root / "latest", root / "last.json"
    (root / "firmware/.build").mkdir(parents=True)
    (root / "firmware/code.cc").write_text("a")
    first = builder.source_hash()
    (root / "firmware/.build/output").write_text("ignored")
    assert builder.source_hash() == first
    assert not builder.is_fresh(first)  # nothing built yet
    builder.LATEST.write_text("1.0.0-local.1\n")
    builder.LAST.write_text(json.dumps({"source": first, "version": "1.0.0-local.1"}))
    assert builder.is_fresh(first)
    builder.LATEST.write_text("1.0.0-local.2\n")  # built by hand with install.sh meanwhile
    assert not builder.is_fresh(first)
    (root / "firmware/code.cc").write_text("b")
    assert builder.source_hash() != first

assert builder.first_errors(["ok", "x.cc:1: error: bad", "end"]) == "x.cc:1: error: bad"
assert builder.first_errors(list("abcdefg")) == "c\nd\ne\nf\ng"
print("ok")
