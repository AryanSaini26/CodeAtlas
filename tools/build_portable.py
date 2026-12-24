"""Package the same minimal investigator as a zipapp and optional Python wheel."""

import argparse
import hashlib
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PORTABLE = ROOT / "tools" / "portable"
MODULES = (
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


def sources() -> dict[str, bytes]:
    version = tomllib.loads((PORTABLE / "pyproject.toml").read_text())["project"]["version"]
    result = {
        "stratum_trace/__init__.py": f'__version__ = "{version}"\n'.encode(),
        "stratum_trace/search/__init__.py": b"",
        "stratum_trace/runner.py": (PORTABLE / "runner.py").read_bytes(),
    }
    for module in MODULES:
        result[f"stratum_trace/{module}.py"] = (
            ROOT / "src/codeatlas" / f"{module}.py"
        ).read_bytes()
    return result


def checksum(path: Path) -> Path:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_suffix(path.suffix + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii", newline="\n"
    )
    return path


def build(destination: Path) -> Path:
    """Use fixed archive metadata. Identical checkouts produce identical bytes."""
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / "stratum.pyz"
    with ZipFile(path, "w") as archive:
        archive.writestr(ZipInfo("__main__.py"), b"from stratum_trace.runner import main\nmain()\n")
        archive.writestr(ZipInfo("LICENSE"), (ROOT / "LICENSE").read_bytes())
        for name, content in sources().items():
            archive.writestr(ZipInfo(name), content)
    return checksum(path)


def wheel(destination: Path) -> Path:
    with tempfile.TemporaryDirectory() as tmp:
        project = Path(tmp)
        shutil.copyfile(PORTABLE / "pyproject.toml", project / "pyproject.toml")
        shutil.copyfile(ROOT / "LICENSE", project / "LICENSE")
        for name, content in sources().items():
            file = project / "src" / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
        subprocess.run(["uv", "build", "--offline", "--wheel"], cwd=project, check=True)
        (file,) = (project / "dist").glob("*.whl")
        destination.mkdir(parents=True, exist_ok=True)
        return checksum(Path(shutil.copy(file, destination)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--wheel", action="store_true", help="Also build the uv-installable wheel")
    args = parser.parse_args()
    print(build(args.destination))
    if args.wheel:
        print(wheel(args.destination))
