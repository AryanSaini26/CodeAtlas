"""Exercise the browser export contract using synthetic choices and times."""

from review_sessions import PAIRS, catalog, summarize

items = list(catalog().items())


def sample(i, tool, elapsed, *, skip=False, prior=False):
    key, (_, row) = items[i]
    available = [p for p in row[tool] if p in row["gold"]]
    picks = [] if skip else available[:1]
    return {
        "commit": key,
        "tool": tool,
        "picks": picks,
        "prior": prior,
        "available": bool(available),
        "skipped": not picks,
        "first_wrong": False if picks else None,
        "elapsed_ms": elapsed,
    }


one = [sample(0, "fused", 25), sample(1, "grep", 35)]
two = [sample(2, "grep", 18), sample(3, "fused", 20)]
miss = [sample(4, "grep", 5000), sample(5, "fused", 22)]
skip = [sample(6, "fused", 40, skip=True), sample(7, "grep", 41)]
repeat = [sample(8, "grep", 4, prior=True), sample(9, "fused", 3, prior=True)]
result = summarize([one + two + miss + skip + repeat])
assert len(PAIRS) == 5 and result["completed_pairs"] == 2
assert result["median_fused_minus_grep_ms"] == -4
assert result["prior_pairs_excluded"] == 1
assert result["outcomes"]["grep"]["retrieval_miss"] == 2
assert result["outcomes"]["fused"]["skipped_available"] == 1
assert summarize([miss])["median_fused_minus_grep_ms"] is None
for invalid in [[one, one], [one + one], [one[:1]], [[one[0], two[0]]]]:
    try:
        summarize(invalid)
    except ValueError:
        continue
    raise AssertionError("invalid export accepted")
for field, value in [
    ("elapsed_ms", -1),
    ("elapsed_ms", True),
    ("prior", 0),
    ("tool", "grep"),
    ("picks", ["unknown"]),
    ("available", False),
    ("skipped", True),
    ("first_wrong", True),
    ("commit", "unknown"),
]:
    try:
        summarize([[dict(one[0], **{field: value}), one[1]]])
    except ValueError:
        continue
    raise AssertionError(field)
print("Matched pairs, skips, missing files, repeat exposure and invalid exports passed")
assert result["outcomes"]["fused"]["shown_first"] == 2
assert result["outcomes"]["fused"]["elapsed_ms_all"] == 107
assert result["outcomes"]["fused"]["wrong_picks"] == 0
assert result["outcomes"]["grep"]["skipped"] == 2
