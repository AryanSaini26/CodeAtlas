"""Fail if shipped packets drift from the frozen case set, budget or labels."""

from check_paths import load


def compare(packets, paths, excerpts):
    assert packets.keys() == paths.keys() == excerpts.keys()
    stats = dict.fromkeys(
        (
            "top1",
            "top5",
            "eligible",
            "visible",
            "test_hint",
            "caller_hint",
            "local",
            "last_hit",
            "differs",
        ),
        0,
    )
    for key, row in packets.items():
        assert row["revision"] == paths[key]["revision"]
        assert row["eligible"] == excerpts[key]["eligible"]
        assert 0 < int(row["bytes"]) <= 8192
        assert int(row["visible"]) <= int(row["eligible"])
        assert int(row["top1"]) <= int(row["top5"])
        assert int(row["differs"]) <= int(row["local"])
        assert int(row["last_hit"]) <= int(row["local"])
        if row["local"] == "1" and row["differs"] == "0":
            assert row["top1"] == row["last_hit"]
        for field in stats:
            assert row[field] in ("0", "1")
            stats[field] += int(row[field])
    return stats


if __name__ == "__main__":
    print(compare(load("packets.csv"), load("paths.csv"), load("adaptive.csv")))
