"""Smoke test traceback evidence, multi-repository identity, and stale reads."""
import sqlite3

from issue_search import locate
from workspace_search import build

db = sqlite3.connect(":memory:")
build(db, "base", [("0:src/orders/api.py",b"def place_order(): pass"),
                   ("1:src/profiles/api.py",b"def update_profile(): pass")])
assert not locate(db,"base","")
hit = locate(db, "base", 'Bad request\nFile "/tmp/x/orders/api.py" in place_order()')[0]
assert hit["path"] == "0:src/orders/api.py" and hit["evidence"]["path"]
build(db, "after", [("1:src/profiles/api.py",b"def update_profile(): pass")])
try:
    locate(db,"base","place_order")
except RuntimeError:
    pass
else:
    raise AssertionError("stale revision accepted")
assert not locate(db, "after", "place_order")
db.close()

from issue_search import traceback_matches

db = sqlite3.connect(":memory:")
files = [(p, b"") for p in ("0:src/orders/a.py", "1:orders/a.py", "2:src/a.py", "3:odd/a.py")]
build(db, "one", files)
paths = ["prefix/orders/a.py", "orders/a.py", "orders/a.py"]
expected = sorted(p for p, _ in files[:3])
assert sorted(traceback_matches(db, paths)) == expected
assert sorted(traceback_matches(db, ["x/" * 70 + paths[0]])) == expected
db.execute("DROP TABLE aliases")
assert sorted(traceback_matches(db, paths)) == expected
assert build(db, "one", files)
assert not build(db, "one", [])
try:
    build(db, "broken", files + files)
except sqlite3.IntegrityError:
    pass
else:
    raise AssertionError("accepted duplicate path")
assert sorted(traceback_matches(db, paths)) == expected
build(db, "two", files[3:])
assert not list(traceback_matches(db, paths))
db.close()

# A misleading traceback can displace a relevant file. The opt-in expansion
# keeps the primary five byte-for-byte and reuses the same FTS statements.
with sqlite3.connect(":memory:") as db:
    sources = [(f"src/pkg/f{i}.py", b"def unique_target(): pass") for i in range(5)]
    sources += [(f"src/pkg/g{i}.py", b"unrelated") for i in range(5)]
    build(db, "rev", sources)
    report = "unique_target()\n" + "\n".join(f"pkg/g{i}.py" for i in range(5))
    statements = []
    db.set_trace_callback(statements.append)
    original = locate(db, "rev", report)
    reference = list(statements)
    statements.clear()
    expanded = locate(db, "rev", report, second_look=True)
    assert sum("docs MATCH" in sql for sql in statements) == sum(
        "docs MATCH" in sql for sql in reference
    )
    assert expanded[:5] == original and 5 < len(expanded) <= 10
    from workspace_search import search
    full_text = search(db, "rev", report)["source"]
    assert [r["path"] for r in expanded[5:]] == [p for p in full_text if p not in {r["path"] for r in original}]
    assert len({r["path"] for r in expanded}) == len(expanded)
    assert all(r["fallback"] and r["evidence"]["body"] <= 5 for r in expanded[5:])
    assert not locate(db, "rev", "", second_look=True)
    try:
        locate(db, "stale", report, second_look=True)
    except RuntimeError:
        pass
    else:
        raise AssertionError("stale fallback")
db.close()

from issue_search import rankings

db = sqlite3.connect(":memory:")
build(db, "signal", [
    ("a/main.py", b"from a.core import BadInput\nBadInput()\n"),
    ("a/core.py", b"class BadInput: pass"),
])
before = rankings(db, "signal", "BadInput")
for mode in ("symbols", "imports", "both"):
    hits = locate(db, "signal", "BadInput", signal=mode)
    details = {h["path"]:h["evidence"] for h in hits}
    assert ("definitions" in details["a/core.py"]) == (mode != "imports")
    assert ("import_vote" in details["a/main.py"]) == (mode != "symbols")
    assert rankings(db, "signal", "BadInput") == before
    assert not locate(db, "signal", "", signal=mode)
db.close()
