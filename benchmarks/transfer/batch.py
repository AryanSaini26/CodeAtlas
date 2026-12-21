"""Time the same source ranking API with and without snapshot reuse."""

import hashlib
import json
import platform
import sqlite3
from importlib.metadata import distribution
from pathlib import Path
from statistics import median
from time import perf_counter

from codeatlas.search.source import rank_source, rank_sources

HERE = Path(__file__).resolve().parent


def corpus():
    for spec in (HERE / "corpus.txt").read_text().splitlines():
        name, version = spec.split("==")
        dist = distribution(name)
        assert dist.version == version
        for path in sorted(dist.files or [], key=str):
            if path.suffix == ".py" and not {"..", "test", "tests"} & set(path.parts):
                raw = path.locate().read_bytes()
                if len(raw) <= 2_000_000:
                    yield str(path), raw


def main():
    files = []
    digest = hashlib.sha256()
    lines = 0
    for path, raw in corpus():
        files.append((path, raw))
        lines += len(raw.splitlines())
        digest.update(path.encode() + b"\0" + hashlib.sha256(raw).digest())
        if lines >= 100_000:
            break
    assert lines >= 100_000
    titles = [q["query"] for q in json.loads((HERE / "cookbook.json").read_text())["queries"]]
    assert len(titles) == len(set(titles)) == 22
    times = {"separate": [], "batch": []}
    gold = None
    for trial in range(4):
        for mode in (list(times) if trial % 2 == 0 else list(reversed(times))):
            start = perf_counter()
            if mode == "batch":
                hits = rank_sources(files, titles)
            else:
                hits = [rank_source(files, title) for title in titles]
            times[mode].append(round(1000 * (perf_counter() - start), 2))
            if gold is None:
                gold = hits
            assert hits == gold
    print(json.dumps({
        "python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
        "files": len(files), "lines": lines, "corpus_sha256": digest.hexdigest(),
        "queries": len(titles), "nonempty": sum(map(bool, gold)),
        "identical_rankings": len(titles) * 4, "milliseconds": times,
        "ratio_of_medians": round(median(times["separate"]) / median(times["batch"]), 2),
        "rankings": dict(zip(titles, gold, strict=True)),
    }, indent=2))


if __name__ == "__main__":
    main()
