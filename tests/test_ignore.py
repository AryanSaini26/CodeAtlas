"""Tests for .codeatlas-ignore pattern matching."""

import os
from pathlib import Path
from unittest.mock import patch

from codeatlas.ignore import IgnoreMatcher, load_ignore_file


def test_empty_patterns() -> None:
    m = IgnoreMatcher([])
    assert not m.is_ignored("src/main.py")


def test_simple_filename_pattern() -> None:
    m = IgnoreMatcher(["secrets.env"])
    assert m.is_ignored("secrets.env")
    assert m.is_ignored("config/secrets.env")
    assert not m.is_ignored("secrets.env.example")


def test_wildcard_pattern() -> None:
    m = IgnoreMatcher(["*.log"])
    assert m.is_ignored("app.log")
    assert m.is_ignored("logs/build.log")
    assert not m.is_ignored("app.txt")


def test_directory_pattern() -> None:
    m = IgnoreMatcher(["build/"])
    assert m.is_ignored("build", is_dir=True)
    assert not m.is_ignored("build", is_dir=False)
    assert m.is_ignored("build/output.py")
    assert m.is_ignored("src/build/nested/output.py")
    assert not m.is_ignored("src/build")
    assert not m.is_ignored("src/rebuild/output.py")


def test_nested_path_pattern() -> None:
    m = IgnoreMatcher(["src/generated/*"])
    assert m.is_ignored("src/generated/api.py")
    assert not m.is_ignored("src/main.py")


def test_comment_and_blank_lines() -> None:
    m = IgnoreMatcher(["# this is a comment", "", "*.tmp", "   "])
    assert m.is_ignored("build.tmp")
    # Comments don't match
    assert not m.is_ignored("# this is a comment")


def test_negation_pattern() -> None:
    m = IgnoreMatcher(["*.log", "!important.log"])
    assert m.is_ignored("debug.log")
    assert not m.is_ignored("important.log")


def test_double_star_pattern() -> None:
    m = IgnoreMatcher(["**/node_modules/*"])
    assert m.is_ignored("app/node_modules/react")
    assert m.is_ignored("deep/path/node_modules/lib")


def test_load_nonexistent_file(tmp_path: Path) -> None:
    matcher = load_ignore_file(tmp_path)
    assert not matcher.is_ignored("anything.py")


def test_load_existing_file(tmp_path: Path) -> None:
    (tmp_path / ".codeatlas-ignore").write_text("*.bak\nbuild/\n# comment\n")
    matcher = load_ignore_file(tmp_path)
    assert matcher.is_ignored("config.bak")
    assert matcher.is_ignored("src/old.bak")
    assert matcher.is_ignored("build", is_dir=True)
    assert not matcher.is_ignored("src/main.py")


def test_load_file_with_encoding_error(tmp_path: Path) -> None:
    # Write invalid UTF-8 bytes
    (tmp_path / ".codeatlas-ignore").write_bytes(b"\xff\xfe\x00invalid")
    matcher = load_ignore_file(tmp_path)
    # Should still work, returning an empty matcher or one with the attempted patterns
    # The important thing is it doesn't crash
    assert isinstance(matcher, IgnoreMatcher)


def test_backslash_paths_normalized() -> None:
    m = IgnoreMatcher(["src/main.py"])
    # Windows-style path separator
    assert m.is_ignored("src\\main.py")


def test_no_match_returns_false() -> None:
    m = IgnoreMatcher(["*.log", "build/"])
    assert not m.is_ignored("src/main.py")


def test_negation_without_positive_match() -> None:
    """A negation pattern alone has no effect."""
    m = IgnoreMatcher(["!keepme.py"])
    assert not m.is_ignored("keepme.py")
    assert not m.is_ignored("anything.py")


def test_internal_slash_anchors_at_root_unless_globstar() -> None:
    m = IgnoreMatcher(["dist/bundle.js"])
    assert m.is_ignored("dist/bundle.js")
    assert not m.is_ignored("app/dist/bundle.js")
    assert IgnoreMatcher(["**/dist/bundle.js"]).is_ignored("app/dist/bundle.js")


def test_leading_slash_anchors_directory_at_root() -> None:
    m = IgnoreMatcher(["/build/"])
    assert m.is_ignored("build", is_dir=True)
    assert m.is_ignored("build/output.py")
    assert not m.is_ignored("src/build", is_dir=True)
    assert not m.is_ignored("src/build/output.py")


def test_last_matching_pattern_wins() -> None:
    m = IgnoreMatcher(["*.py", "!src/*.py", "src/private.py"])
    assert not m.is_ignored("src/main.py")
    assert m.is_ignored("src/private.py")
    assert m.is_ignored("src/nested/main.py")


def test_invalid_patterns_do_not_cancel_valid_exclusions() -> None:
    m = IgnoreMatcher(["*.log", "!", "[z-a]", "hidden/"])
    assert m.is_ignored("debug.log")
    assert m.is_ignored("hidden/test.py")


def test_load_gitignore_only(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("node_modules/\n*.pyc\n")
    matcher = load_ignore_file(tmp_path)
    assert matcher.is_ignored("node_modules", is_dir=True)
    assert matcher.is_ignored("app.pyc")
    assert not matcher.is_ignored("app.py")


def test_load_combines_gitignore_and_codeatlas_ignore(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("*.log\n")
    (tmp_path / ".codeatlas-ignore").write_text("!important.log\nsecret.env\n")
    matcher = load_ignore_file(tmp_path)
    assert matcher.is_ignored("debug.log")
    assert matcher.is_ignored("secret.env")
    # codeatlas-ignore negation overrides the gitignore match
    assert not matcher.is_ignored("important.log")


def test_indexer_respects_gitignore(tmp_path: Path) -> None:
    """Indexer honors .gitignore even when no .codeatlas-ignore exists."""
    from codeatlas.config import CodeAtlasConfig
    from codeatlas.graph.store import GraphStore
    from codeatlas.indexer import RepoIndexer

    (tmp_path / "app.py").write_text("def main(): pass\n")
    (tmp_path / "secret.py").write_text("TOKEN = '...'\n")
    (tmp_path / ".gitignore").write_text("secret.py\n")

    config = CodeAtlasConfig(repo_root=tmp_path)
    store = GraphStore(":memory:")
    indexer = RepoIndexer(config, store)
    files = indexer._discover_files()
    names = {f.name for f in files}
    assert "app.py" in names
    assert "secret.py" not in names


def test_indexer_respects_codeatlas_ignore(tmp_path: Path) -> None:
    """End-to-end: indexer's _discover_files honors the ignore file."""
    from codeatlas.config import CodeAtlasConfig
    from codeatlas.graph.store import GraphStore
    from codeatlas.indexer import RepoIndexer

    # Build a small repo with a file that should be ignored
    (tmp_path / "app.py").write_text("def main(): pass\n")
    (tmp_path / "generated.py").write_text("# autogenerated\n")
    (tmp_path / ".codeatlas-ignore").write_text("generated.py\n")

    config = CodeAtlasConfig(repo_root=tmp_path)
    store = GraphStore(":memory:")
    indexer = RepoIndexer(config, store)
    files = indexer._discover_files()
    names = {f.name for f in files}
    assert "app.py" in names
    assert "generated.py" not in names


def test_full_index_prunes_ignored_directories_and_excludes_symbols(tmp_path: Path) -> None:
    from codeatlas.config import CodeAtlasConfig
    from codeatlas.graph.store import GraphStore
    from codeatlas.indexer import RepoIndexer

    for path in ("hidden", "src/hidden", "generated", "src/generated"):
        directory = tmp_path / path
        directory.mkdir(parents=True)
        symbol = "allowed" if path == "src/generated" else "ignored"
        (directory / "module.py").write_text(f"def {symbol}(): pass\n")
    (tmp_path / ".gitignore").write_text("hidden/\n/generated/\n")
    with GraphStore(":memory:") as store:
        indexer = RepoIndexer(CodeAtlasConfig(repo_root=tmp_path), store)
        with patch("os.scandir", wraps=os.scandir) as scandir:
            assert indexer.index_full()["parsed"] == 1
        visited = {Path(call.args[0]) for call in scandir.call_args_list}
        assert visited == {tmp_path, tmp_path / "src", tmp_path / "src/generated"}
        assert [f.path for f in store.list_files()] == [str(tmp_path / "src/generated/module.py")]
        assert store.search("allowed")
        assert not store.search("ignored")


def test_incremental_index_removes_ignored_symbols_and_honors_exceptions(tmp_path: Path) -> None:
    from codeatlas.config import CodeAtlasConfig
    from codeatlas.graph.store import GraphStore
    from codeatlas.indexer import RepoIndexer

    generated = tmp_path / "src/generated"
    generated.mkdir(parents=True)
    (generated / "private.py").write_text("def internal(): pass\n")
    (generated / "manifest.py").write_text("def manifest(): pass\n")
    with GraphStore(":memory:") as store:
        indexer = RepoIndexer(CodeAtlasConfig(repo_root=tmp_path), store)
        assert indexer.index_full()["parsed"] == 2
        assert store.search("internal")
        (tmp_path / ".gitignore").write_text("src/generated/\n")
        override = tmp_path / ".codeatlas-ignore"
        override.write_text("!src/generated/manifest.py\n")
        assert indexer.index_incremental()["removed"] == 1
        assert [f.path for f in store.list_files()] == [str(generated / "manifest.py")]
        assert store.search("manifest")
        assert not store.search("internal")
        override.unlink()
        assert indexer.index_incremental()["removed"] == 1
        assert not store.list_files()
        assert not store.search("manifest")
        override.write_text("!src/generated/manifest.py\n")
        assert indexer.index_incremental()["parsed"] == 1
        assert store.search("manifest")
        assert not store.search("internal")
