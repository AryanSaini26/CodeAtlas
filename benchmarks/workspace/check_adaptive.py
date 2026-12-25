"""Exercise incremental FTS, transitive name changes and context boundaries."""

import sqlite3
from contextlib import closing

from context_pack import encode, retrieve
from issue_search import locate
from syntax_windows import adaptive
from workspace_search import build

with closing(sqlite3.connect(":memory:")) as db:
    main = ("0:app/x.py", b"from pkg.y import load_data\ndef run(): return load_data()")
    dep = ("1:pkg/y.py", b"def load_data(): return 1")
    build(db, "a", [main, dep])
    assert db.execute("select * from edges").fetchall() == [(main[0], dep[0])]
    db.execute(
        "create trigger keep_main before delete on fingerprints when old.path='0:app/x.py' begin select raise(abort,'rewrote main');end"
    )
    build(db, "b", [main, (dep[0], b"def load_data(): return 2"), ("2:pkg/y.py", dep[1])])
    assert not db.execute("select * from edges").fetchall()
    build(db, "c", [main, dep])
    assert db.execute("select count(*) from docs").fetchone() == (2,)
    for signal in ["auto", "imports", "symbols", "both", "bm25"]:
        hits = locate(db, "c", "pkg/y.py load_data()", signal=signal)
        assert hits and retrieve(db, "c", "load_data()", hits, 512, adaptive_mode=True)
    try:
        build(db, "broken", [main, dep, dep])
    except sqlite3.IntegrityError:
        assert db.execute("select id from revision").fetchone() == ("c",)
    else:
        raise AssertionError("Duplicate rows accepted")

body = 'def locate_one():\n    """' + ("a" * 5000) + '"""\n    return 1\n' + "# Ω\n" * 300
for budget in [256, 512, 2048, 4096, 8192]:
    for text in [body, body + "\n#\x00", body + "\ndef syntax(:", body + "\n" * 400]:
        rows = adaptive("Fail locate_one()", [("pkg/test.py", text)], budget)
        assert rows and len(encode(rows)) <= budget
        for row in rows:
            start = row["start"] - 1
            assert text.split("\n")[start : start + len(row["lines"])] == row["lines"]
print("Adaptive budgets, stable FTS rows, rollback and cross-root imports passed")
