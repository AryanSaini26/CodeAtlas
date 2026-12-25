"""Local budget, line alignment, revision, and CLI integration checks."""

import json
import runpy
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from adaptive import report
from context_eval import targets
from context_pack import encode, pack, retrieve
from workspace_search import build

body = "\n".join(["☃\\α\t" * 5] * 500 + ["def get_payment():"] + ["    pass"] * 500)
for cap in [256, 257, 300, 1024, 8192, 1048576]:
    samples = [(f"{i}:lib/é{i}.py", body) for i in range(5)]
    rows = pack("get_payment", samples, cap)
    assert len(encode(rows)) <= cap and rows
    for r in rows:
        first = r["start"] - 1
        assert body.split("\n")[first : first + len(r["lines"])] == r["lines"]
        assert "def get_payment():" in r["lines"]
assert pack("hi", [("big.py", "z" * 9999)], 256) == []
assert pack("", [], 256) == []
for invalid in [255, 1048577]:
    try:
        pack("", [], invalid)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid budget accepted")
with closing(sqlite3.connect(":memory:")) as db:
    build(db, "one", [("a.py", b"old")])
    build(db, "two", [("a.py", b"new")])
    try:
        retrieve(db, "one", "old", [{"path": "a.py"}], 1024)
    except RuntimeError:
        pass
    else:
        raise AssertionError("mixed revision")
patch = "--- a/f.py\n+++ b/f.py\n@@ -1 +1 @@\n-old\n+new\n"
assert targets(patch, {"f.py": "old"}) == ({("f.py", 1)}, 0, 0)
assert targets(patch, {"f.py": "x\nold"}) == ({("f.py", 2)}, 1, 0)
assert targets(patch, {"f.py": "x\nold\nold"}) == (set(), 0, 1)
assert targets(patch, {"f.py": "x"}) == (set(), 0, 1)

with TemporaryDirectory() as d:
    root = Path(d)
    subprocess.run(["git", "init", "-q", d], check=True)
    for ext in ("py", "ts", "tsx", "go", "js", "jsx", "java", "rs"):
        p = root / "src" / ("lookup." + ext)
        p.parent.mkdir(exist_ok=True)
        p.write_text("unique_lookup_" + ext)
    subprocess.run(["git", "-C", d, "add", "src"], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            d,
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=t@example.test",
            "commit",
            "-qm",
            "snapshot",
        ],
        check=True,
    )
    for ext in ("ts", "tsx", "go", "js", "jsx", "java", "rs", "py"):
        args = [
            sys.executable,
            "tools/workspace_search.py",
            "unique_lookup_" + ext,
            d,
            "--context-bytes",
            "512",
            "--db",
            str(root / "test.db"),
        ]
        raw = subprocess.check_output([*args, "--polyglot"])
        assert len(raw) <= 512 and any(r["path"].endswith("." + ext) for r in json.loads(raw))
    assert all(r["path"].endswith(".py") for r in json.loads(subprocess.check_output(args)))
print("Byte caps, exact alignment, ambiguous hunks, snapshot changes and 8 extensions passed")

# Keep the executable smoke checks and the published paired counts together.


runpy.run_path(str(Path(__file__).with_name("check_adaptive.py")))
report(Path(__file__).with_name("adaptive.csv"))
