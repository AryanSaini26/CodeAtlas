"""Optional evidence from the workspace snapshot. No repository imports."""

import sqlite3
from collections import defaultdict
from math import sqrt
from typing import Any


def boost(
    db: sqlite3.Connection,
    ranking: dict[str, float],
    reasons: dict[str, dict[str, Any]],
    names: list[str],
    mode: str,
) -> None:
    """Rerank fixed candidates so a high-degree utility can't flood the shortlist."""
    if mode not in {"symbols", "imports", "both"}:
        raise ValueError("unknown ranking signal")
    seeds = sorted(ranking, key=lambda p: (-ranking[p], p))[:5]
    if mode in {"symbols", "both"}:
        # Identifier strings retain case and underscores, unlike FTS tokens.
        words = set(names)
        # FTS5 has no ordinary index on path. Read candidate definitions in one pass.
        marks = ",".join("?" for _ in ranking)
        for path, definitions in db.execute(
            f"SELECT path, identifiers FROM docs WHERE path IN ({marks})", tuple(ranking)
        ):
            matches = sorted(words.intersection(definitions.split()))
            if matches:
                ranking[path] += 0.075 * min(2, len(matches))
                reasons[path]["definitions"] = matches[:2]
    if mode in {"imports", "both"}:
        votes: dict[str, float] = defaultdict(float)
        for i, seed in enumerate(seeds, 1):
            neighbors = db.execute(
                """SELECT dst FROM edges WHERE src=?
                   UNION SELECT src FROM edges WHERE dst=?""",
                (seed, seed),
            )
            for (path,) in neighbors:
                if path in ranking:
                    votes[path] += 1 / i
        for path, weight in votes.items():
            degree = db.execute("SELECT count(*) FROM edges WHERE dst=?", (path,)).fetchone()[0]
            ranking[path] += 0.055 * weight / sqrt(1 + degree)
            reasons[path]["import_vote"] = round(weight, 4)
