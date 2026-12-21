"""Compare the shipped command to the frozen source-only rankings on real issue titles."""

import io
import json
import re
import subprocess
import tarfile
import tempfile
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import pyarrow.parquet as pq
from issues import HOLDOUT, download

BASE = "https://huggingface.co/datasets/princeton-nlp/SWE-bench_Verified/"


def replay(row, original):
    repo, rev = row["repo"], row["base_commit"]
    assert repo in HOLDOUT and re.fullmatch("[a-f0-9]{40}", rev)
    assert rev == original["revision"]
    issue = row["problem_statement"].strip().splitlines()[0].strip()[:4096]
    assert sha256(issue.encode()).hexdigest() == original["issue_sha256"]
    data = download(f"https://codeload.github.com/{repo}/tar.gz/{rev}")
    # Materialize only regular Python files in a new temporary repo. Do not import
    # the resulting checkout, run its tests or honor repository-local hooks.
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            for member in tar:
                name = member.name.partition("/")[2]
                if not member.isfile() or not name.endswith(".py") or member.size > 2_000_000:
                    continue
                assert not Path(name).is_absolute() and not {".git", ".."} & set(Path(name).parts)
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(tar.extractfile(member).read())
        for cmd in (
            ["init", "-q"],
            ["add", "-f", "."],
            [
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.invalid",
                "commit",
                "-qm",
                "snapshot",
            ],
        ):
            subprocess.run(["git", *cmd], cwd=root, check=True)
        record = dict(instance=original["instance"])
        for mode, opt in [("default", []), ("filtered", ["--source-only"])]:
            start = perf_counter()
            output = subprocess.check_output(
                ["codeatlas", "locate-source", "--root", folder, "--json", *opt, "--", issue],
                timeout=90,
            )
            record[mode + "_ms"] = round(1000 * (perf_counter() - start))
            record[mode] = json.loads(output)
        record["identical"] = record["filtered"] == original["enhanced"]
        return record


def main():
    old = json.loads(Path(__file__).with_name("verified-run.json").read_text())
    rev = old["dataset"]
    meta = json.loads(download(BASE.replace("/datasets/", "/api/datasets/") + "revision/" + rev))
    assert meta["sha"] == rev
    rows = {}
    for f in sorted(x["rfilename"] for x in meta["siblings"]):
        if "test" in f and f.endswith(".parquet"):
            for r in pq.read_table(
                io.BytesIO(download(BASE + "resolve/" + rev + "/" + f))
            ).to_pylist():
                rows[r["instance_id"]] = r
    assert len(rows) == 500 and len(old["rows"]) == 51
    for frozen in old["rows"]:
        print("CLI", json.dumps(replay(rows[frozen["instance"]], frozen)), flush=True)


if __name__ == "__main__":
    main()
