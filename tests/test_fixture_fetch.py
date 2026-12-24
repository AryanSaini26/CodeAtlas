import subprocess
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

import pytest

fetch = run_path(str(Path(__file__).parents[1] / "benchmarks/workspace/fetch_fixture.py"))[
    "fetch_fixture"
]


def test_rate_limited_fixture_fetch() -> None:
    limited = subprocess.CompletedProcess(["git"], 128, stderr="returned error: 429")
    ok = subprocess.CompletedProcess(["git"], 0, stderr="")
    bad = subprocess.CompletedProcess(["git"], 128, stderr="not a valid object")
    with patch("subprocess.run", side_effect=[limited, ok]) as run, patch("time.sleep") as pause:
        fetch("tmp", "org/repo", "pinned")
        assert run.call_count == 2 and run.call_args_list[0] == run.call_args_list[1]
        pause.assert_called_once_with(30)
    for result, attempts in [(bad, 1), (limited, 3)]:
        with (
            patch("subprocess.run", return_value=result) as run,
            patch("time.sleep"),
            pytest.raises(subprocess.CalledProcessError),
        ):
            fetch("tmp", "org/repo", "pinned")
        assert run.call_count == attempts
