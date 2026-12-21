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
