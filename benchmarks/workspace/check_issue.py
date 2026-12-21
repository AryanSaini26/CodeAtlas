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
