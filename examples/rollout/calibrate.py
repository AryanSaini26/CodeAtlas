"""Build an offline two-ranker reference from a trusted local corpus."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import statistics
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from codeatlas.probe_plan import FORMAT, top, verify

FULL = [1096, 15, 509, 422]
GUARD = [1141, 0, 739, 203]


def terms(text):
    return re.findall("[a-z0-9]+", text.lower())


def read(source, name):
    if source.is_dir():
        return (source / name).read_bytes()
    with ZipFile(source) as archive:
        return archive.read("scifact/" + name)


def order(corpus, words, placement):
    weights = {
        w: math.log((len(corpus) + 1) / (0.5 + sum(w in freq for _, freq, _ in corpus)))
        for w in words
    }
    scores = []
    for j, (title, freq, prior) in enumerate(corpus):
        plain = sum(idf * freq[w] * 2.2 / (freq[w] + prior) for w, idf in weights.items())
        boost = sum(idf for w, idf in weights.items() if w in title)
        scores.append((j, plain, plain + boost))
    floor = sorted(plain for _, plain, _ in scores)[-5]
    if floor <= 0:
        raise ValueError("Each query needs at least five matches")
    # With nonnegative boosts the fifth plain score lower-bounds any mixed top five.
    # A document outside both local top fives also cannot win the global merge.
    short = [s for s in scores if s[2] >= floor]
    candidates = set()
    for shard in set(placement):
        group = [s for s in short if placement[s[0]] == shard]
        for version in (1, 2):
            candidates.update(sorted(group, key=lambda s: (-s[version], s[0]))[:5])
    ranked = sorted(
        (-value, doc, placement[doc], version)
        for doc, plain, boosted in candidates
        for version, value in enumerate((plain, boosted))
    )
    return [[doc, shard, version] for _, doc, shard, version in ranked]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def calibrate(source, queries, shards=16, placement=None, route="reference", cache="bypass"):
    if not 1 <= shards <= 16 or not 1 <= len(queries) <= 32 or len(set(queries)) != len(queries):
        raise ValueError("Expected 1–16 shards and 1–32 different query IDs")
    rows = read(source, "corpus.jsonl")
    words = {}
    query_rows = read(source, "queries.jsonl")
    for line in query_rows.splitlines():
        q = json.loads(line)
        key = int(q["_id"])
        if key in queries:
            if key in words:
                raise ValueError("Repeated query ID")
            words[key] = sorted(set(terms(q["text"])))
    if len(words) != len(queries):
        raise ValueError("Unknown query ID")
    entries = []
    for line in rows.splitlines():
        item = json.loads(line)
        title = terms(item["title"])
        entries.append((set(title), Counter(title + terms(item["text"]))))
    if len(entries) < 5:
        raise ValueError("Expected at least five documents")
    if placement is None:
        placement = [j % shards for j in range(len(entries))]
    if (
        not isinstance(placement, list)
        or len(placement) != len(entries)
        or any(type(v) is not int or not 0 <= v < shards for v in placement)
    ):
        raise ValueError("Supply one shard number per corpus row")
    mean = statistics.mean(sum(freq.values()) for _, freq in entries)
    if mean == 0:
        raise ValueError("Expected a nonempty index")
    corpus = [
        (title, freq, 1.2 * (0.25 + 0.75 * sum(freq.values()) / mean)) for title, freq in entries
    ]
    layout = dict(
        snapshot=digest((digest(rows) + digest(query_rows)).encode("ascii")),
        placement=digest(bytes([shards, *placement])),
        route=route,
        cache=cache,
        current="bm25-1.2-0.75",
        old="bm25-title-idf",
        tie_break="row-ascending",
    )
    ranks = [order(corpus, words[q], placement) for q in queries]
    return dict(layout=layout, shards=shards, queries=queries, ranks=ranks)


def compile_rank(rows):
    return [(doc, 1 << shard, version << shard) for doc, shard, version in rows]


def capture(plan, mask=None):
    layout = plan["layout"]
    if mask is not None and not 0 <= mask < 1 << plan["shards"]:
        raise ValueError("Mask outside the shard set")
    results = [
        None if mask is None else list(top(compile_rank(rank), mask)) for rank in plan["ranks"]
    ]
    observed = dict(
        layout=layout.copy(), rankers=[layout["old"], layout["current"]], results=results
    )
    return dict(format=FORMAT, plan=plan, observed=observed)


def columns(plan):
    # Intern each query's memberships independently so calibration costs scale with
    # the number of configurations, rather than the size of the original corpus.
    columns = []
    for rows in plan["ranks"]:
        rank = compile_rank(rows)
        codes = {}
        columns.append(
            [codes.setdefault(top(rank, mask), len(codes)) for mask in range(1 << plan["shards"])]
        )
    return columns


def select(plan, cols):
    remaining = list(range(len(cols)))
    chosen = []
    size = 1 << plan["shards"]
    current = [0] * size
    unresolved = size * (size - 1) // 2
    while remaining and unresolved and len(chosen) < 8:

        def cost(i):
            groups = Counter(zip(current, cols[i]))
            return sum(n * (n - 1) // 2 for n in groups.values())

        pairs, index = min((cost(i), i) for i in remaining)
        if pairs == unresolved:
            break
        chosen.append(index)
        remaining.remove(index)
        unresolved = pairs
        keys = {}
        current = [keys.setdefault(pair, len(keys)) for pair in zip(current, cols[index])]
    if not chosen:
        raise ValueError("No supplied query distinguishes two assignments")
    reduced = {key: [plan[key][i] for i in chosen] for key in ("queries", "ranks")}
    return {**plan, **reduced}, [cols[i] for i in chosen]


def coverage(plan, cols):
    size = 1 << plan["shards"]

    def unique(chosen):
        return sum(n == 1 for n in Counter(zip(*chosen)).values()) if chosen else 0

    return dict(
        assignments=size,
        unique=unique(cols),
        without={q: unique(cols[:i] + cols[i + 1 :]) for i, q in enumerate(plan["queries"])},
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, help="BEIR SciFact zip or directory of JSONL files")
    parser.add_argument("--output", type=Path, required=True, help="New calibration file")
    parser.add_argument("--queries", nargs="+", type=int, default=FULL)
    parser.add_argument("--shards", type=int, default=16)
    parser.add_argument("--placement", type=Path, help="JSON array of shard IDs in corpus order")
    parser.add_argument("--route", default="reference")
    parser.add_argument("--cache", default="bypass")
    parser.add_argument(
        "--select", action="store_true", help="Greedy selection up to eight queries"
    )
    parser.add_argument("--simulate", type=int, help="Fill responses from a simulated stale mask")
    args = parser.parse_args()
    if len(args.queries) > 8 and not args.select:
        parser.error("Use --select with more than eight queries")
    placement = json.loads(args.placement.read_bytes()) if args.placement else None
    plan = calibrate(args.corpus, args.queries, args.shards, placement, args.route, args.cache)
    cols = columns(plan)
    if args.select:
        plan, cols = select(plan, cols)
    record = capture(plan, args.simulate)
    verify(record)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(record, stream, separators=(",", ":"))
    print(json.dumps({"queries": plan["queries"], **coverage(plan, cols)}))


if __name__ == "__main__":
    main()
