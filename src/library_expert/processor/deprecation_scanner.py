"""Scan Python source code for deprecations and build a deprecation database.

Supports two deprecation patterns:
1. LangChain-style: @deprecated(since=, removal=, alternative=) decorators
2. Django-style: warnings.warn("...", RemovedInDjangoXYWarning) calls
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, asdict
from pathlib import Path

from library_expert.processor.source_parser import SourceParser, ExtractedSymbol

logger = logging.getLogger(__name__)


@dataclass
class DeprecationEntry:
    """A single deprecation record."""

    symbol: str
    qualified_name: str
    package: str
    since_version: str
    removal_version: str
    alternative: str
    alternative_import: str
    source_file: str
    line_number: int


class DeprecationScanner:
    """Scan source code for deprecated symbols and build a lookup database."""

    def __init__(self):
        self._parser = SourceParser()

    def scan_directory(self, source_dir: Path, package_name: str = "") -> list[DeprecationEntry]:
        """Recursively scan a directory for deprecated symbols."""
        source_dir = Path(source_dir)
        entries: list[DeprecationEntry] = []

        if not source_dir.exists():
            logger.warning("Source directory not found: %s", source_dir)
            return entries

        for py_file in source_dir.rglob("*.py"):
            symbols = self._parser.parse_file(py_file)
            for sym in symbols:
                self._collect_deprecated(sym, package_name, entries)

        logger.info("Found %d deprecated symbols in %s", len(entries), source_dir)
        return entries

    # Django-style: warnings.warn("msg", RemovedInDjangoXYWarning)
    _DJANGO_WARN_RE = re.compile(
        r"""warnings\.warn\(\s*(?:["'](.+?)["']|[^,]+),\s*(RemovedInDjango(\d+)Warning)""",
        re.DOTALL,
    )

    def scan_directory_django(
        self, source_dir: Path, package_name: str = "django"
    ) -> list[DeprecationEntry]:
        """Scan a directory for Django-style deprecation warnings.

        Django uses: warnings.warn("message", RemovedInDjango70Warning)
        The version number in the class name indicates when it will be removed
        (e.g., 70 = Django 7.0, 60 = Django 6.0).
        """
        source_dir = Path(source_dir)
        entries: list[DeprecationEntry] = []
        seen: set[str] = set()

        if not source_dir.exists():
            logger.warning("Source directory not found: %s", source_dir)
            return entries

        for py_file in source_dir.rglob("*.py"):
            try:
                content = py_file.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            for line_num, line in enumerate(content.split("\n"), 1):
                for match in self._DJANGO_WARN_RE.finditer(line):
                    message = match.group(1) or ""
                    warning_class = match.group(2)
                    version_num = match.group(3)

                    # Convert "70" -> "7.0", "60" -> "6.0"
                    removal = f"{version_num[0]}.{version_num[1:]}" if len(version_num) >= 2 else version_num

                    # Extract a symbol name from the message
                    symbol = self._extract_symbol_from_message(message)

                    # Deduplicate by symbol + removal version
                    dedup_key = f"{symbol}:{removal}"
                    if dedup_key in seen:
                        continue
                    seen.add(dedup_key)

                    entries.append(
                        DeprecationEntry(
                            symbol=symbol,
                            qualified_name=f"{package_name}.{symbol}" if symbol else "",
                            package=package_name,
                            since_version="",
                            removal_version=removal,
                            alternative=self._extract_alternative(message),
                            alternative_import="",
                            source_file=str(py_file),
                            line_number=line_num,
                        )
                    )

        logger.info("Found %d Django deprecation warnings in %s", len(entries), source_dir)
        return entries

    @staticmethod
    def _extract_symbol_from_message(message: str) -> str:
        """Try to extract a symbol name from a deprecation warning message."""
        if not message:
            return "unknown"
        # Common patterns: "X is deprecated", "X has been deprecated",
        # "The X argument", "Support for X"
        patterns = [
            r"^`?(\w[\w.]+)`?\s+(?:is|has been|was)\s+deprecated",
            r"^(?:The\s+)?`?(\w[\w.]+)`?\s+(?:argument|attribute|method|function|class|setting|option)",
            r"^(?:Support for\s+)?`?(\w[\w.]+)`?",
        ]
        for pat in patterns:
            m = re.search(pat, message, re.IGNORECASE)
            if m:
                return m.group(1).strip("`")
        # Fallback: first word-like token
        words = re.findall(r"\b\w+\b", message)
        return words[0] if words else "unknown"

    @staticmethod
    def _extract_alternative(message: str) -> str:
        """Try to extract an alternative from a deprecation message."""
        # Patterns: "use X instead", "replaced by X", "Use X"
        patterns = [
            r"[Uu]se\s+`?(\w[\w.()]+)`?\s+instead",
            r"[Rr]eplaced?\s+(?:by|with)\s+`?(\w[\w.()]+)`?",
        ]
        for pat in patterns:
            m = re.search(pat, message)
            if m:
                return m.group(1).strip("`")
        return ""

    def _collect_deprecated(
        self,
        sym: ExtractedSymbol,
        package_name: str,
        entries: list[DeprecationEntry],
    ) -> None:
        """Recursively collect deprecated symbols (including class methods)."""
        if sym.is_deprecated:
            info = sym.deprecated_info
            entries.append(
                DeprecationEntry(
                    symbol=sym.name,
                    qualified_name=sym.qualified_name,
                    package=package_name or sym.qualified_name.split(".")[0],
                    since_version=info.get("since", ""),
                    removal_version=info.get("removal", ""),
                    alternative=info.get("alternative", ""),
                    alternative_import=info.get("alternative_import", ""),
                    source_file=sym.source_file,
                    line_number=sym.line_number,
                )
            )

        # Check methods
        for method in sym.methods:
            self._collect_deprecated(method, package_name, entries)

    def save_database(self, entries: list[DeprecationEntry], output_path: Path) -> None:
        """Save deprecation entries to JSON file."""
        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        data = [asdict(e) for e in entries]
        output_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        logger.info("Saved %d deprecation entries to %s", len(data), output_path)

    def load_database(self, path: Path) -> list[DeprecationEntry]:
        """Load deprecation entries from JSON file."""
        path = Path(path)
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return [DeprecationEntry(**e) for e in data]

    def check_symbol(
        self, symbol_name: str, database: list[DeprecationEntry]
    ) -> DeprecationEntry | None:
        """Check if a symbol is deprecated."""
        for entry in database:
            if entry.symbol == symbol_name or entry.qualified_name.endswith(
                f".{symbol_name}"
            ):
                return entry
        return None
