import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from codeatlas.cli import cli
from codeatlas.investigation.context_pack import encode, pack, retrieve
from codeatlas.investigation.issue_search import locate, rankings, traceback_matches
from codeatlas.investigation.report import investigate, readable
from codeatlas.investigation.workspace_search import build
from codeatlas.server import investigate_failure


def git(path: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", str(path), *args], text=True).strip()


@pytest.fixture()
def sample(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q")
    for name, body in {
        "src/orders/api.py": "from orders.tax import get_tax\ndef calculate_total():\n    return get_tax() # café\n",
        "src/orders/tax.py": "def get_tax(): return 3",
        "src/orders/cart.py": "from orders.api import calculate_total\ndef cart(): return calculate_total()",
        "tests/test_api.py": "class TestCart:\n    def test_total(self):\n        assert api.calculate_total() == 2",
        "tests/test_invalid.py": "def broken(calculate_total",
        "tests/test_unused.py": "# calculate_total()",
        "tests/test_dynamic.py": "a = calculate_total()",
    }.items():
        file = tmp_path / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(body)
    git(tmp_path, "add", ".")
    git(
        tmp_path,
        "-c",
        "user.name=Unit",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qm",
        "sample",
    )
    return tmp_path


ISSUE = 'calculate_total wrong value\n  File "/runner/orders/api.py", line 3'


def test_evidence(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(sample)
    packet = investigate(sample, ISSUE)
    data = json.loads(packet)
    assert data == json.loads(investigate_failure(ISSUE))
    assert data["commit"] == git(sample, "rev-parse", "HEAD")
    lead = data["leads"][0]
    assert lead["path"] == data["last_local_path"] == "src/orders/api.py"
    assert lead["symbol"] == "calculate_total" and lead["line"] == 3
    assert lead["tests"] == ["tests/test_api.py::TestCart::test_total"]
    assert lead["possible_callers"] == ["src/orders/cart.py:2"]
    assert lead["imports"] == ["src/orders/tax.py"]
    assert lead["imported_by"] == ["src/orders/cart.py"]
    assert "café" in readable(packet)
    assert "error" in json.loads(investigate_failure(""))
    (sample / "src/orders/api.py").write_text("raise Exception('dirty')")
    assert investigate(sample, ISSUE) == packet
    git(
        sample, "-c", "user.name=Unit", "-c", "user.email=test@example.org", "commit", "-qam", "new"
    )
    assert investigate(sample, ISSUE, ref="HEAD~1") == packet
    assert investigate(sample, ISSUE) != packet


def test_cli(sample: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["investigate", "--repo", str(sample), "-", "--json"], input=ISSUE)
    assert result.exit_code == 0, result.output
    assert result.stdout_bytes == investigate(sample, ISSUE)
    path = sample / "failure.txt"
    path.write_text(ISSUE)
    result = runner.invoke(cli, ["investigate", "--repo", str(sample), "--file", str(path)])
    assert "calculate_total" in result.output
    for args in [
        ["--file", "absent"],
        ["--ref", "--bad", ISSUE],
        ["a" * 16385],
        ["--bytes", "0", ISSUE],
    ]:
        assert runner.invoke(cli, ["investigate", "--repo", str(sample), *args]).exit_code == 2
    minimal = Path(__file__).resolve().parents[1] / "stratum.py"
    if minimal.exists():
        assert subprocess.check_output(
            [sys.executable, "-IS", str(minimal), "--json", ISSUE], cwd=sample
        ) == investigate(sample, ISSUE)


def test_limits(sample: Path) -> None:
    for size in (1024, 1025, 2048, 8192):
        result = investigate(sample, ISSUE, budget=size)
        assert len(result) <= size and json.loads(result)["leads"]
    assert "No matching" in readable(investigate(sample, "++++"))
    for text in ("", "a" * 16385, "bad\x00"):
        with pytest.raises(ValueError):
            investigate(sample, text)
    with pytest.raises(ValueError):
        investigate(sample, ISSUE, ref="--unknown")
    with pytest.raises(ValueError):
        investigate(sample, ISSUE, limit=12)
    with pytest.raises(ValueError):
        investigate(sample, ISSUE, budget=900)
    data = json.loads(investigate(sample, ISSUE + "\norders/tax.py"))
    assert data["disagrees"] and "Different lead" in readable(encode(data))


def test_shared_benchmark_core() -> None:
    db = sqlite3.connect(":memory:")
    files = [
        ("orders/api.py", b"from orders.tax import get_tax\ndef calculate_total(): pass"),
        ("orders/tax.py", b"def get_tax(): pass"),
    ]
    assert build(db, "a", files) and not build(db, "a", files)
    assert rankings(db, "a", ISSUE)["fused"][0] == files[0][0]
    for signal in ("auto", "both", "symbols", "bm25", "imports"):
        hits = locate(db, "a", ISSUE, signal=signal, second_look=True)
        for mode in (True, False):
            assert retrieve(db, "a", ISSUE, hits, 1024, adaptive_mode=mode)
    assert list(traceback_matches(db, ["a/" * 80 + "orders/api.py"])) == ["orders/api.py"]
    with pytest.raises(ValueError):
        locate(db, "a", ISSUE, signal="invalid")
    assert build(db, "b", [("orders/api.py", b"def change(): pass")])
    with pytest.raises(RuntimeError):
        locate(db, "a", ISSUE)
    with pytest.raises(RuntimeError):
        retrieve(db, "a", ISSUE, hits, 1024)
    with pytest.raises(RuntimeError):
        retrieve(db, "b", ISSUE, [{"path": "bad"}], 1024)
    assert len(encode(pack("orders/api.py:30", [("orders/api.py", "abc\n" * 80)], 256))) <= 256
    db.close()


def test_node_id(sample: Path) -> None:
    node = "tests/test_api.py::TestCart::test_total"
    assert "test_calls" not in json.loads(investigate(sample, node, use_test_calls=False))
    for selector in [node, node + "[id-42]", "./" + node, node.replace("/", "\\")]:
        report = investigate(sample, selector)
        data = json.loads(report)
        assert data["test_calls"] == ["calculate_total"]
        assert data["leads"][0]["path"] == "src/orders/api.py"
        assert "Calls in test" in readable(report)
    for missing in [
        "tests/test_invalid.py::test_broken",
        "unknown.py::test",
        "tests/test_api.py::test",
    ]:
        assert "test_calls" not in json.loads(investigate(sample, missing))


def test_replay(sample: Path) -> None:
    from codeatlas.investigation.replay import replay, summary

    with pytest.raises(ValueError, match="single-parent"):
        replay(sample, ISSUE, "HEAD")
    with pytest.raises(ValueError, match="local fix"):
        replay(sample, ISSUE, "--help")
    (sample / "src/orders/api.py").write_text("def secret_new_name(): pass")
    git(
        sample,
        "-c",
        "user.name=Unit",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qam",
        "private title",
    )
    output = replay(sample, ISSUE, "HEAD", limit=1, budget=1024)
    assert json.loads(output) == dict(
        schema=1,
        eligible_files=1,
        returned=1,
        first_hit_rank=1,
        last_path_hit=True,
        disagrees=False,
        shortened=False,
    )
    assert "rank 1" in summary(output)
    miss = replay(sample, "secret_new_name", "HEAD", limit=1)
    assert json.loads(miss)["first_hit_rank"] is None and "No changed file" in summary(miss)
    runner = CliRunner()
    args = ["investigate", "--repo", str(sample), "--fixed-by", "HEAD", ISSUE]
    assert "rank 1" in runner.invoke(cli, args).output
    assert json.loads(runner.invoke(cli, [*args, "--json"]).output)["first_hit_rank"] == 1
    assert runner.invoke(cli, [*args, "--ref", "HEAD"]).exit_code == 2
    (sample / "tests/test_api.py").write_text("def test_total(): pass")
    git(
        sample,
        "-c",
        "user.name=Unit",
        "-c",
        "user.email=test@example.org",
        "commit",
        "-qam",
        "tests",
    )
    assert "Unscored" in summary(replay(sample, ISSUE, "HEAD"))


def test_lean_evidence(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from codeatlas.mcp_profiles import diagnose

    monkeypatch.chdir(sample)
    selector = "tests/test_api.py::TestCart::test_total"
    (sample / "tests/test_api.py").write_text("def uncommitted(): pass")
    packet = json.loads(diagnose(ISSUE))
    assert packet["commit"] == git(sample, "rev-parse", "HEAD")
    lead = packet["leads"][0]
    assert lead["role"] == "primary"
    assert lead["path"] == "src/orders/api.py"
    assert lead["start"] <= lead["line"] == 3 <= lead["end"]
    assert "café" in lead["lines"][lead["line"] - lead["start"]]
    assert "possible_callers" not in lead and packet["omitted"]["unverified_callers"]
    assert packet["test_hint"] == {
        "path": "tests/test_api.py",
        "selector": selector,
        "start": 2,
        "end": 3,
        "evidence": "test call spelling",
    }
    for size in (1024, 1025, 2048, 8192):
        raw = diagnose(ISSUE + "\norders/tax.py", size)
        assert len(raw.encode()) <= size
        first, other = json.loads(raw)["leads"]
        assert first["role"] == "primary" and other["role"] == "alternative"
        assert first["path"] != other["path"] and first["evidence"] and other["evidence"]
    assert json.loads(diagnose("++++"))["test_hint"] is None
    assert all("error" in json.loads(diagnose(ISSUE, size)) for size in [1023, 8193])
    assert "error" in json.loads(diagnose(""))


def test_lean_budget_includes_metadata(sample: Path) -> None:
    from codeatlas.mcp_profiles import select_leads

    packet = json.loads(investigate(sample, ISSUE + "\norders/tax.py"))
    packet["excerpts"][0]["lines"][0] = "é" * 8000
    packet["leads"][1]["symbol"] = "x" * 1500
    raw = select_leads(sample, packet, 1024)
    assert len(raw) <= 1024
    packet = json.loads(raw)
    assert len(packet["leads"]) == 1
    assert "primary_source" in packet["omitted"]["budget"]
    assert "alternative" in packet["omitted"]["budget"]


def test_mcp_profiles_and_measurement(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from codeatlas.mcp_profiles import profile
    from codeatlas.server import mcp

    monkeypatch.chdir(sample)
    lean = profile("lean")
    tools = asyncio.run(lean.list_tools())
    assert {tool.name for tool in tools} == {
        "search_code",
        "trace_symbol",
        "impact_of",
        "file_excerpt",
        "investigate_failure",
    }
    assert profile("full") is mcp
    full = asyncio.run(mcp.list_tools())
    assert "search_symbols" in {tool.name for tool in full}
    assert "search_code" not in {tool.name for tool in full}
    with pytest.raises(ValueError):
        profile("other")
    runner = CliRunner()
    measured = runner.invoke(cli, ["mcp-cost", "--issue", ISSUE])
    assert measured.exit_code == 0, measured.output
    result = json.loads(measured.output)
    assert result["lean"]["tools"] == 5 < result["full"]["tools"] == len(full)
    assert result["lean"]["list"]["bytes"] < result["full"]["list"]["bytes"]
    assert result["full"]["revision"] == result["lean"]["revision"]
    assert "tokens" not in result["lean"]["list"]
    assert result["lean"]["result"]["bytes"] <= 8192
    assert runner.invoke(cli, ["mcp-cost", "--issue", ""]).exit_code != 0


def test_split_primary_keeps_the_stated_line(sample: Path) -> None:
    from codeatlas.mcp_profiles import select_leads

    packet = json.loads(investigate(sample, ISSUE))
    packet["excerpts"].append({"path": "src/orders/api.py", "start": 1, "lines": ["unrelated"]})
    result = json.loads(select_leads(sample, packet, 8192))
    primary = result["leads"][0]
    assert "café" in primary["lines"][primary["line"] - primary["start"]]
    assert result["omitted"]["other_windows"] >= 1


def test_keep_test_lead(sample: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from codeatlas.investigation import report

    query = "tests/test_api.py::TestCart::test_total"
    paths = ["src/orders/api.py", "src/orders/cart.py", "src/orders/tax.py"]

    def fake_locate(db, rev, issue, *, limit, signal):
        order = paths if issue != query else paths[::-1]
        return [{"path": p, "evidence": {"name": i + 1}} for i, p in enumerate(order[:limit])]

    monkeypatch.setattr(report, "locate", fake_locate)
    for n in (1, 2, 3):
        raw = investigate(sample, query, keep_test_lead=True, limit=n, budget=2048)
        leads = json.loads(raw)["leads"]
        assert len(raw) <= 2048
        assert [h["path"] for h in leads] == [paths[0], paths[2], paths[1]][:n]
        if n > 1:
            assert leads[1]["evidence"]["selector"] == 1
    assert investigate(sample, ISSUE, keep_test_lead=True) == investigate(sample, ISSUE)
    with pytest.raises(ValueError):
        investigate(sample, query, keep_test_lead=True, use_test_calls=False)
    args = ["investigate", "--repo", str(sample), "--keep-test-lead", query]
    assert "selector #1" in CliRunner().invoke(cli, args).output
    assert CliRunner().invoke(cli, [*args, "--no-test-calls"]).exit_code == 2


@pytest.mark.parametrize(
    "frame",
    [
        r'File "C:\CI Jobs\checkout\src\orders\api.py", line 3, in calculate_total',
        r"D:\runner\orders\api.py:3: ValueError",
        r'File "\\build\share\orders\api.py", line 3',
        'File "/tmp/CI Jobs/src/orders/api.py", line 3',
    ],
)
def test_cross_platform_traceback(sample: Path, frame: str) -> None:
    packet = json.loads(investigate(sample, "failure\n" + frame))
    assert packet["last_local_path"] == "src/orders/api.py"
    lead = packet["leads"][0]
    assert lead["evidence"]["path"]
    assert (lead["path"], lead["line"]) == ("src/orders/api.py", 3)


@pytest.mark.parametrize("adaptive", [False, True])
def test_quoted_frame_preserves_directory_and_line(adaptive: bool) -> None:
    db = sqlite3.connect(":memory:")
    target = "src/payment service/api.py"
    body = b"pass\n" * 74 + b"raise RuntimeError()\n" + b"pass\n" * 50
    assert build(db, "a", [(target, body), ("src/service/api.py", body)])
    issue = r'File "C:\build\payment service\api.py", line 75'
    hits = locate(db, "a", issue)
    assert hits[0]["path"] == target and hits[0]["evidence"]["path"]
    assert all("path" not in hit["evidence"] for hit in hits[1:])
    windows = retrieve(db, "a", issue, hits[:1], 256, adaptive_mode=adaptive)
    assert len(encode(windows)) <= 256
    row = windows[0]
    assert row["start"] <= 75 and row["lines"][75 - row["start"]] == "raise RuntimeError()"
    db.close()


def test_lone_frame_prioritizes_source_over_runner_terms() -> None:
    db = sqlite3.connect(":memory:")
    files = [
        ("pkg/target.py", b"pass\n" * 80),
        ("pkg/other.py", b"# File checkout runner pkg target py line 75\n"),
    ]
    assert build(db, "a", files)
    frame = r'File "C:\checkout\runner\pkg\target.py", line 75'
    assert locate(db, "a", frame)[0]["path"] == "pkg/target.py"
    assert locate(db, "a", frame, signal="auto")[0]["path"] == "pkg/target.py"
    assert locate(db, "a", frame, signal="bm25")[0]["path"] == "pkg/other.py"
    db.close()
