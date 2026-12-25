import sqlite3
from contextlib import closing

import pytest

from codeatlas.investigation.issue_search import locate
from codeatlas.investigation.workspace_search import build


def test_exact_definition_and_path_priority() -> None:
    files = [
        ("src/p/site.py", b"from p.a import refund_total\nrefund_total()"),
        ("src/p/a.py", b"def refund_total(): pass"),
        ("src/p/b.py", b"def refundTotal(): pass"),
    ]
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, "a", files)
        hits = locate(db, "a", "refund_total() is off", signal="definitions")
        assert hits[0]["path"] == files[1][0]
        assert hits[0]["evidence"]["definition"] == "refund_total"
        s = "refund_total() at p/site.py"
        assert locate(db, "a", s, signal="definitions") == locate(db, "a", s)
        build(db, "b", files + [("p/other.py", files[1][1])])
        for report in ["refund_total()", "refund_total and more", "REFUND_TOTAL", "____"]:
            assert locate(db, "b", report, signal="definitions") == locate(db, "b", report)
        with pytest.raises(RuntimeError):
            locate(db, "a", "refund_total()", signal="definitions")


def test_abstain_when_candidates_overflow() -> None:
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, "v", [(f"p/t{i}.py", b"def CommonName(): pass") for i in range(17)])
        assert locate(db, "v", "CommonName", signal="definitions") == locate(db, "v", "CommonName")
