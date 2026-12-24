"""Build the portable failure investigator from a small, explicit file list."""

import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "__init__",
    "search/__init__",
    "search/prose",
    "search/source",
    "investigation/__init__",
    "investigation/command",
    "investigation/report",
    "investigation/context_pack",
    "investigation/issue_search",
    "investigation/rank_signals",
    "investigation/replay",
    "investigation/syntax_windows",
    "investigation/workspace_search",
)


def build(destination: Path) -> Path:
    """Use fixed archive metadata. Identical checkouts produce identical bytes."""
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / "stratum.pyz"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            ZipInfo("__main__.py"),
            b"from codeatlas.investigation.command import main\nmain()\n",
        )
        archive.writestr(ZipInfo("LICENSE"), (ROOT / "LICENSE").read_bytes())
        for module in FILES:
            name = f"codeatlas/{module}.py"
            archive.writestr(ZipInfo(name), (ROOT / "src" / name).read_bytes())
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix(".pyz.sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    print(build(parser.parse_args().destination))
