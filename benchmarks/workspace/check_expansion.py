"""Rebuild real pre-change indexes from the four Git mirrors used by heldout.py."""

import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from pathlib import Path

from issue_search import locate
from workspace_search import build, snapshot

rows = json.loads(Path(__file__).with_name("heldout.json").read_text())
counts = Counter()
for row in rows:
    mirror = Path(sys.argv[1]) / row["repo"].split("/")[-1]
    base = row["base"]
    with closing(sqlite3.connect(":memory:")) as db:
        build(db, base, snapshot(mirror, base))
        hits = locate(db, base, row["title"], second_look=True)
        paths = [h["path"] for h in hits]
        assert paths[:5] == row["fused"]
        assert paths == list(dict.fromkeys(row["fused"] + row["text"]))
        assert len(paths) == len(set(paths)) <= 10
        counts["cases"] += 1
        counts["additional_files"] += len(paths) - len(row["fused"])
        for name, group in [("primary", paths[:5]), ("expanded", paths)]:
            counts[name] += int(bool(set(row["gold"]).intersection(group)))
print(dict(counts))
