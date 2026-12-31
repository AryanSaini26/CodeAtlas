"""Shared console entry for the minimal distribution and full CLI."""

import argparse
import sqlite3
import sys
import tarfile
from pathlib import Path

from .report import MAX_REPORT, investigate, readable


def main(
    argv: list[str] | None = None, *, prog: str = "stratum investigate", portable: bool = False
) -> None:
    parser = argparse.ArgumentParser(
        prog=prog,
        epilog="Run stratum-trace --demo to try a disposable Git example." if portable else None,
        description="Find likely files, test selectors and call sites from a Python failure.",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("issue", nargs="?", help="Quoted report, or - to read stdin")
    group.add_argument("--file", type=Path, help="Local text file with the failure")
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    revision = parser.add_mutually_exclusive_group()
    revision.add_argument(
        "--fixed-by", help="Score against a single-parent fix. Output counts only."
    )
    # On Python 3.11, argparse can mistake an explicit value identical to the
    # default for an omitted option during mutual-exclusion checks.
    revision.add_argument("--ref", help="Git revision to inspect (default HEAD)")
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument(
        "--bytes", type=int, default=8192, help="Maximum size of --json in UTF-8 bytes"
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--definitions",
        action="store_true",
        help="Experimentally promote unique declarations for reports without paths",
    )
    strategy = parser.add_mutually_exclusive_group()
    strategy.add_argument(
        "--keep-test-lead",
        action="store_true",
        help="Reserve result two for the test name's top file when it disagrees with calls",
    )
    strategy.add_argument(
        "--no-test-calls",
        action="store_true",
        help="Rank a pytest selector without extracting calls",
    )
    args = parser.parse_args(argv)
    try:
        text = args.issue
        if args.file:
            with args.file.open(encoding="utf-8") as stream:
                text = stream.read(MAX_REPORT + 1)
        elif text == "-":
            text = sys.stdin.read(MAX_REPORT + 1)
        if len(text) > MAX_REPORT:
            raise ValueError("Trim the failure to 16384 characters.")
        render = readable
        if args.fixed_by is not None:
            from .replay import replay, summary

            result = replay(
                args.repo,
                text,
                args.fixed_by,
                limit=args.limit,
                budget=args.bytes,
                definitions=args.definitions,
                use_test_calls=not args.no_test_calls,
                keep_test_lead=args.keep_test_lead,
            )
            render = summary
        else:
            result = investigate(
                args.repo,
                text,
                ref="HEAD" if args.ref is None else args.ref,
                limit=args.limit,
                budget=args.bytes,
                definitions=args.definitions,
                use_test_calls=not args.no_test_calls,
                keep_test_lead=args.keep_test_lead,
            )
    except (OSError, ValueError, RuntimeError, tarfile.TarError, sqlite3.Error) as exc:
        parser.error(str(exc))
    if args.json:
        sys.stdout.buffer.write(result)
    else:
        print(render(result))


if __name__ == "__main__":
    main()
