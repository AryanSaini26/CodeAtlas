import sqlite3
from contextlib import closing
from pathlib import Path

import pytest


def test_rank_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "tools"))
    from issue_search import locate, rankings
    from workspace_search import build

    with closing(sqlite3.connect(":memory:")) as db:
        build(db, "a", [(f"src/f{i}.py", b"def read_data(): pass") for i in range(15)])
        query = "read_data()\nsrc/f9.py"
        ranks = rankings(db, "a", query)
        assert all(len(set(paths)) == len(paths) == 10 for paths in ranks.values())
        assert ranks["fused"][0] == "src/f9.py"
        assert ranks["mixed"][:5] == ranks["fused"][:5]
        for n in (1, 5, 10):
            assert [r["path"] for r in locate(db, "a", query, limit=n)] == ranks["fused"][:n]
        assert locate(db, "a", query) == locate(db, "a", query, second_look=True)[:5]
        assert not any(rankings(db, "a", "").values())
        with pytest.raises(RuntimeError):
            rankings(db, "stale", query)
        for wrong in (0, 11, True):
            with pytest.raises(ValueError):
                locate(db, "a", query, limit=wrong)
        with pytest.raises(ValueError):
            locate(db, "a", query, limit=10, second_look=True)
