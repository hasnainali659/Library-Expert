"""AST-based Python source code parser for extracting API information."""

from __future__ import annotations

import ast
import logging
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class ExtractedSymbol:
    """A parsed Python symbol (class, function, method)."""

    name: str
    qualified_name: str
    symbol_type: str  # class, function, method
    signature: str
    docstring: str
    base_classes: list[str] = field(default_factory=list)
    decorators: list[str] = field(default_factory=list)
    is_deprecated: bool = False
    deprecated_info: dict[str, str] = field(default_factory=dict)
    is_beta: bool = False
    methods: list[ExtractedSymbol] = field(default_factory=list)
    source_file: str = ""
    line_number: int = 0


class SourceParser:
    """Parse Python source files using AST to extract API information."""

    def parse_file(self, file_path: Path) -> list[ExtractedSymbol]:
        """Parse a Python file and extract all public symbols."""
        file_path = Path(file_path)
        if not file_path.exists() or not file_path.suffix == ".py":
            return []

        try:
            source = file_path.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(source, filename=str(file_path))
        except SyntaxError as e:
            logger.debug("Syntax error in %s: %s", file_path, e)
            return []

        symbols: list[ExtractedSymbol] = []
        module_name = self._file_to_module(file_path)

        for node in ast.iter_child_nodes(tree):
            if isinstance(node, ast.ClassDef):
                sym = self._parse_class(node, module_name, str(file_path))
                if sym and not sym.name.startswith("_"):
                    symbols.append(sym)
            elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                sym = self._parse_function(node, module_name, str(file_path))
                if sym and not sym.name.startswith("_"):
                    symbols.append(sym)

        return symbols

    def _parse_class(
        self, node: ast.ClassDef, module: str, source_file: str
    ) -> ExtractedSymbol | None:
        """Extract class information."""
        bases = []
        for base in node.bases:
            bases.append(ast.unparse(base))

        decorators = self._get_decorators(node)
        deprecated_info = self._get_deprecated_info(node)
        is_beta = any("beta" in d.lower() for d in decorators)

        # Get methods
        methods: list[ExtractedSymbol] = []
        for item in node.body:
            if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef):
                if not item.name.startswith("_") or item.name in (
                    "__init__", "__call__"
                ):
                    m = self._parse_function(
                        item, f"{module}.{node.name}", source_file
                    )
                    if m:
                        m.symbol_type = "method"
                        methods.append(m)

        return ExtractedSymbol(
            name=node.name,
            qualified_name=f"{module}.{node.name}",
            symbol_type="class",
            signature=self._class_signature(node),
            docstring=ast.get_docstring(node) or "",
            base_classes=bases,
            decorators=decorators,
            is_deprecated=bool(deprecated_info),
            deprecated_info=deprecated_info,
            is_beta=is_beta,
            methods=methods,
            source_file=source_file,
            line_number=node.lineno,
        )

    def _parse_function(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef,
        module: str,
        source_file: str,
    ) -> ExtractedSymbol | None:
        """Extract function/method information."""
        decorators = self._get_decorators(node)
        deprecated_info = self._get_deprecated_info(node)
        is_beta = any("beta" in d.lower() for d in decorators)
        is_async = isinstance(node, ast.AsyncFunctionDef)

        sig = self._function_signature(node, is_async)

        return ExtractedSymbol(
            name=node.name,
            qualified_name=f"{module}.{node.name}",
            symbol_type="function",
            signature=sig,
            docstring=ast.get_docstring(node) or "",
            decorators=decorators,
            is_deprecated=bool(deprecated_info),
            deprecated_info=deprecated_info,
            is_beta=is_beta,
            source_file=source_file,
            line_number=node.lineno,
        )

    def _get_decorators(self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
        """Extract decorator names."""
        decorators = []
        for dec in node.decorator_list:
            try:
                decorators.append(ast.unparse(dec))
            except Exception:
                decorators.append("<unknown>")
        return decorators

    def _get_deprecated_info(
        self, node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef
    ) -> dict[str, str]:
        """Extract @deprecated decorator information."""
        for dec in node.decorator_list:
            dec_str = ""
            try:
                dec_str = ast.unparse(dec)
            except Exception:
                continue

            if "deprecated" not in dec_str.lower():
                continue

            info: dict[str, str] = {}
            call_node = dec if isinstance(dec, ast.Call) else None
            if call_node is None:
                continue

            for kw in call_node.keywords:
                if kw.arg and isinstance(kw.value, ast.Constant):
                    info[kw.arg] = str(kw.value.value)

            # Also check positional args
            arg_names = ["since", "removal", "alternative"]
            for i, arg in enumerate(call_node.args):
                if i < len(arg_names) and isinstance(arg, ast.Constant):
                    info[arg_names[i]] = str(arg.value)

            if info:
                return info

        return {}

    def _function_signature(
        self, node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool
    ) -> str:
        """Build a function signature string."""
        prefix = "async def" if is_async else "def"
        args = ast.unparse(node.args) if node.args else ""
        ret = ""
        if node.returns:
            ret = f" -> {ast.unparse(node.returns)}"
        return f"{prefix} {node.name}({args}){ret}"

    def _class_signature(self, node: ast.ClassDef) -> str:
        """Build a class signature string."""
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        if bases:
            return f"class {node.name}({bases})"
        return f"class {node.name}"

    def _file_to_module(self, file_path: Path) -> str:
        """Convert a file path to a Python module name."""
        parts = file_path.parts
        # Find the package root (look for common patterns)
        module_parts: list[str] = []
        recording = False
        for part in parts:
            if part in ("langchain_core", "langchain_classic", "langchain",
                        "langgraph", "deepagents") or recording:
                recording = True
                if part.endswith(".py"):
                    if part != "__init__.py":
                        module_parts.append(part[:-3])
                else:
                    module_parts.append(part)
        return ".".join(module_parts) if module_parts else file_path.stem

    def symbols_to_markdown(self, symbols: list[ExtractedSymbol]) -> str:
        """Convert extracted symbols to a markdown API reference document."""
        lines: list[str] = []

        for sym in symbols:
            # Header
            if sym.symbol_type == "class":
                lines.append(f"## `{sym.name}`\n")
                lines.append(f"```python\n{sym.signature}\n```\n")
                if sym.base_classes:
                    lines.append(f"**Bases**: {', '.join(sym.base_classes)}\n")
            else:
                lines.append(f"## `{sym.name}`\n")
                lines.append(f"```python\n{sym.signature}\n```\n")

            # Deprecation warning
            if sym.is_deprecated:
                info = sym.deprecated_info
                since = info.get("since", "?")
                removal = info.get("removal", "?")
                alt = info.get("alternative", "")
                alt_import = info.get("alternative_import", "")
                lines.append(
                    f"> **DEPRECATED** since {since}, removal in {removal}."
                )
                if alt:
                    lines.append(f"> Use `{alt}` instead.")
                if alt_import:
                    lines.append(f"> Import from: `{alt_import}`")
                lines.append("")

            # Beta warning
            if sym.is_beta:
                lines.append("> **BETA**: This API is not yet stable.\n")

            # Docstring
            if sym.docstring:
                lines.append(sym.docstring)
                lines.append("")

            # Methods (for classes)
            if sym.methods:
                lines.append("### Methods\n")
                for method in sym.methods:
                    lines.append(f"#### `{method.name}`\n")
                    lines.append(f"```python\n{method.signature}\n```\n")
                    if method.is_deprecated:
                        d = method.deprecated_info
                        lines.append(
                            f"> **DEPRECATED** since {d.get('since', '?')}. "
                            f"Use `{d.get('alternative', '?')}` instead.\n"
                        )
                    if method.docstring:
                        lines.append(method.docstring)
                        lines.append("")

            lines.append("---\n")

        return "\n".join(lines)
