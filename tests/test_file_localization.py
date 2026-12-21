from codeatlas.graph.store import GraphStore
from codeatlas.models import FileInfo, ParseResult, Symbol, SymbolKind
from codeatlas.search.localize import locate_files, rank_files


def symbol(file: str, name: str) -> Symbol:
    return Symbol.model_validate(
        dict(
            id=file + "::" + name,
            kind=SymbolKind.FUNCTION,
            file_path=file,
            qualified_name=name,
            name=name,
            docstring="refund amount",
            span={"start": {"line": 3, "column": 0}, "end": {"line": 8, "column": 1}},
        )
    )


def test_order_and_evidence() -> None:
    a = symbol("app/other.py", "estimate")
    b = symbol("app/refund.py", "refundAmount")
    rows = rank_files("Fix refund amount", [a, b, a, b], 10)
    assert len(rows) == 2
    assert rows[0].file == b.file_path
    assert rows[0].line == 4
    assert rows[0].evidence == ("refund",)
    assert rows == rank_files("Fix refund amount", [a, b], 10)
    assert rank_files("fix", [a], 2) == []
    assert rank_files("refund", [b], 0) == []


def test_database_lookup_and_removal() -> None:
    store = GraphStore()
    try:
        for path in ("app/other.py", "app/refund.py"):
            info = FileInfo(path=path, language="python", content_hash="abc")
            store.upsert_parse_result(ParseResult(file_info=info, symbols=[symbol(path, "amount")]))
        rows = locate_files(store, 'refund " (*', limit=1, prefer_identifiers=True)
        assert len(rows) == 1 and rows[0].file == "app/refund.py"
        store.delete_file("app/refund.py")
        assert [r.file for r in locate_files(store, "refund")] == ["app/other.py"]
        assert not locate_files(store, "")
    finally:
        store.close()


def test_reranking_preserves_the_first_five_distinct_files() -> None:
    hits = [symbol(f"lib/module_{i}.py", "total") for i in range(6)]
    hits[-1] = symbol("refund.py", "refund")
    result = rank_files("refund", hits, 6)
    assert {r.file for r in result[:5]} == {s.file_path for s in hits[:5]}
    assert result[5].file == "refund.py"
    assert rank_files("refund", hits, 1) == result[:1]


def test_compound_word_is_not_an_exact_identifier() -> None:
    hits = [symbol("root.py", "parse"), symbol("other.py", "raise_redirect_error")]
    assert rank_files("redirect", hits, 1)[0].file == "root.py"
    assert rank_files("raise_redirect_error", hits, 1)[0].file == "other.py"
