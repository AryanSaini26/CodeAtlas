"""Register the installed grammars without requiring native add-ons for Python."""

import warnings
from importlib import import_module
from pathlib import Path
from typing import Any

from codeatlas.models import ParseResult
from codeatlas.parsers.base import BaseParser

_MODULES = {
    "PythonParser": "python_parser",
    "TypeScriptParser": "typescript_parser",
    "GoParser": "go_parser",
    "RustParser": "rust_parser",
    "JavaParser": "java_parser",
    "CppParser": "cpp_parser",
    "CSharpParser": "csharp_parser",
    "RubyParser": "ruby_parser",
    "JavaScriptParser": "javascript_parser",
    "KotlinParser": "kotlin_parser",
    "PhpParser": "php_parser",
    "ScalaParser": "scala_parser",
    "CParser": "c_parser",
    "ZigParser": "zig_parser",
    "OCamlParser": "ocaml_parser",
    "BashParser": "bash_parser",
    "LuaParser": "lua_parser",
    "ElixirParser": "elixir_parser",
    "SwiftParser": "swift_parser",
    "HaskellParser": "haskell_parser",
    "SqlParser": "sql_parser",
    "JuliaParser": "julia_parser",
    "PowerShellParser": "powershell_parser",
    "SvelteParser": "svelte_parser",
}


def __getattr__(name: str) -> Any:
    # Preserve the original public parser imports for users with those extras.
    if name not in _MODULES:
        raise AttributeError(name)
    module = import_module(f".{_MODULES[name]}", __name__)
    return getattr(module, name)


class ParserRegistry:
    """Route files to installed parsers by extension."""

    def __init__(self) -> None:
        self._parsers: dict[str, BaseParser] = {}
        missing = []
        for name in _MODULES:
            try:
                parser: BaseParser = __getattr__(name)()
            except ModuleNotFoundError as exc:
                if name == "PythonParser" or not (exc.name or "").startswith("tree_sitter_"):
                    raise
                missing.append(name.removesuffix("Parser"))
                continue
            for ext in parser.supported_extensions:
                self._parsers[ext] = parser
        if missing:
            warnings.warn(
                f"Disabled parsers: {', '.join(missing)}. Install the [languages] extra for full indexing.",
                RuntimeWarning,
                stacklevel=2,
            )

    def get_parser(self, path: Path) -> BaseParser | None:
        return self._parsers.get(path.suffix.lower())

    def parse_file(self, path: Path) -> ParseResult | None:
        parser = self.get_parser(path)
        if parser is None:
            return None
        return parser.parse_file(path)

    @property
    def supported_extensions(self) -> list[str]:
        return list(self._parsers.keys())
