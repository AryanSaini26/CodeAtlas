"""Match root .gitignore rules, followed by .codeatlas-ignore overrides.

Patterns with a leading or internal slash anchor at the repository root.
Directory rules match descendants. Unlike Git's pruned walk, Stratum permits
explicitly restoring a file inside an ignored directory with a later rule.
Nested ignore files are not loaded.
"""

from __future__ import annotations

import re
from pathlib import Path

from pathspec import PathSpec
from pathspec.patterns.gitignore import GitIgnorePatternError
from pathspec.patterns.gitignore.basic import GitIgnoreBasicPattern


class IgnoreMatcher:
    """Match repository-relative paths in rule order, including exceptions."""

    def __init__(self, patterns: list[str]) -> None:
        rules = []
        for pattern in patterns:
            try:
                rules.append(GitIgnoreBasicPattern(pattern))
            except (GitIgnorePatternError, re.error):
                # A malformed rule must not discard the other exclusions.
                continue
        self._spec = PathSpec(rules)
        self._has_exceptions = any(rule.include is False for rule in rules)

    def is_ignored(self, rel_path: str, is_dir: bool = False) -> bool:
        rel = rel_path.replace("\\", "/")
        return self._spec.match_file(rel.rstrip("/") + "/" if is_dir else rel)

    def can_prune(self, rel_dir: str) -> bool:
        """Skip traversal only when a descendant cannot be re-included."""
        return not self._has_exceptions and self.is_ignored(rel_dir, is_dir=True)


def _read_pattern_file(path: Path) -> list[str]:
    if not path.exists():
        return []
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def load_ignore_file(repo_root: Path) -> IgnoreMatcher:
    """Load ignore patterns from ``.gitignore`` and ``.codeatlas-ignore``.

    Both files are optional. Patterns from ``.gitignore`` are applied first,
    then ``.codeatlas-ignore`` (so project-specific ignores can add or
    negate the gitignore defaults).
    """
    patterns = _read_pattern_file(repo_root / ".gitignore")
    patterns.extend(_read_pattern_file(repo_root / ".codeatlas-ignore"))
    return IgnoreMatcher(patterns)
