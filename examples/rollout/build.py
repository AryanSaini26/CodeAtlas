"""Reproduce the public search simulation from a local BEIR SciFact archive."""

import json
import math
import re
import statistics
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile

queries = [1141, 0, 739]


def terms(text):
    return re.findall("[a-z0-9]+", text.lower())


def rows(archive, name):
    return map(json.loads, archive.read("scifact/" + name + ".jsonl").splitlines())


with ZipFile(sys.argv[1]) as archive:
    words = {
        int(q["_id"]): sorted(set(terms(q["text"])))
        for q in rows(archive, "queries")
        if int(q["_id"]) in queries
    }
    corpus = [
        (set(terms(d["title"])), Counter(terms(d["title"]) + terms(d["text"])))
        for d in rows(archive, "corpus")
    ]

assert len(corpus) == 5183
mean = statistics.mean(sum(freq.values()) for _, freq in corpus)


def score(q):
    weights = {
        w: math.log((len(corpus) + 1) / (0.5 + sum(w in freq for _, freq in corpus)))
        for w in words[q]
    }
    for j, (title, freq) in enumerate(corpus):
        prior = 1.2 * (0.25 + 0.75 * sum(freq.values()) / mean)
        plain = sum(weight * freq[w] * 2.2 / (freq[w] + prior) for w, weight in weights.items())
        boost = sum(weight for w, weight in weights.items() if w in title)
        yield j, plain, plain + boost


def shortlist(q):
    scores = list(score(q))
    floor = sorted(plain for _, plain, _ in scores)[-5]
    return [(j, p, t) for j, p, t in scores if t >= floor]


def top(scores, stale):
    ranked = sorted((-(t if j % 16 in stale else p), j) for j, p, t in scores)
    return sorted(j for _, j in ranked[:5])


batches = list(map(shortlist, queries))
states = [
    dict(stale=stale, results=[top(batch, stale) for batch in batches])
    for n in range(4)
    for stale in combinations(range(16), n)
]
layout = "scifact-row-mod16-v1"
capture = dict(
    format="stratum.rollout.v1",
    layout=layout,
    shards=16,
    queries=queries,
    states=states,
    observed=dict(layout=layout, results=states[137]["results"][:2] + [None]),
)
source = Path(__file__).resolve().parents[2] / "docs/rollout/sample.js"
source.write_text("const simulation = " + json.dumps(capture, separators=(",", ":")) + ";\n")
