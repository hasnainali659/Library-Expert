"""Keyword/symbol index using SQLite for exact lookups."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

from library_expert.processor.chunker import Chunk

logger = logging.getLogger(__name__)


class KeywordIndex:
    """SQLite-backed keyword/symbol index for exact lookups.

    Maps class names, function names, parameter names, and module paths
    to the files that document them.
    """

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path) / "keywords.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._create_tables()

    def _create_tables(self) -> None:
        self._conn.executescript("""
            CREATE TABLE IF NOT EXISTS symbols (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                symbol_lower TEXT NOT NULL,
                library TEXT NOT NULL,
                module TEXT,
                source_file TEXT NOT NULL,
                chunk_id TEXT,
                symbol_type TEXT,
                UNIQUE(symbol, library, source_file)
            );
            CREATE INDEX IF NOT EXISTS idx_symbol_lower ON symbols(symbol_lower);
            CREATE INDEX IF NOT EXISTS idx_library ON symbols(library);
            CREATE INDEX IF NOT EXISTS idx_module ON symbols(module);

            CREATE TABLE IF NOT EXISTS file_content (
                source_file TEXT PRIMARY KEY,
                library TEXT NOT NULL,
                content TEXT NOT NULL
            );
        """)
        self._conn.commit()

    def index_chunk(self, chunk: Chunk) -> None:
        """Extract and index symbols from a chunk."""
        symbols = self._extract_symbols(chunk.content)
        symbols.add(chunk.topic)
        symbols.add(chunk.title)

        for sym in symbols:
            sym = sym.strip()
            if not sym or len(sym) < 2:
                continue
            try:
                self._conn.execute(
                    """INSERT OR REPLACE INTO symbols
                       (symbol, symbol_lower, library, module, source_file, chunk_id, symbol_type)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (sym, sym.lower(), chunk.library, chunk.module,
                     chunk.source_file, chunk.chunk_id, chunk.chunk_type),
                )
            except sqlite3.Error:
                pass

        self._conn.commit()

    def store_file_content(self, source_file: str, library: str, content: str) -> None:
        """Store full file content for keyword-based retrieval."""
        try:
            self._conn.execute(
                """INSERT OR REPLACE INTO file_content (source_file, library, content)
                   VALUES (?, ?, ?)""",
                (source_file, library, content),
            )
            self._conn.commit()
        except sqlite3.Error as e:
            logger.warning("Failed to store file content: %s", e)

    def search(
        self, query: str, library: str | None = None, limit: int = 20
    ) -> list[dict[str, Any]]:
        """Search for symbols matching the query.

        Returns list of dicts with: symbol, library, module, source_file, chunk_id.
        """
        terms = self._tokenize_query(query)
        results: list[dict[str, Any]] = []
        seen_files: set[str] = set()

        for term in terms:
            sql = "SELECT symbol, library, module, source_file, chunk_id, symbol_type FROM symbols WHERE symbol_lower LIKE ?"
            params: list[Any] = [f"%{term.lower()}%"]

            if library:
                sql += " AND library = ?"
                params.append(library)

            sql += " LIMIT ?"
            params.append(limit)

            cursor = self._conn.execute(sql, params)
            for row in cursor:
                source_file = row[3]
                if source_file not in seen_files:
                    seen_files.add(source_file)
                    results.append({
                        "symbol": row[0],
                        "library": row[1],
                        "module": row[2],
                        "source_file": row[3],
                        "chunk_id": row[4],
                        "symbol_type": row[5],
                    })

        return results[:limit]

    def get_file_content(self, source_file: str) -> str | None:
        """Retrieve full file content by source file path."""
        cursor = self._conn.execute(
            "SELECT content FROM file_content WHERE source_file = ?",
            (source_file,),
        )
        row = cursor.fetchone()
        return row[0] if row else None

    def get_files_for_symbol(self, symbol: str) -> list[str]:
        """Get all source files documenting a symbol."""
        cursor = self._conn.execute(
            "SELECT DISTINCT source_file FROM symbols WHERE symbol_lower = ?",
            (symbol.lower(),),
        )
        return [row[0] for row in cursor]

    def delete_by_source(self, source_file: str) -> None:
        """Remove all entries for a source file."""
        self._conn.execute("DELETE FROM symbols WHERE source_file = ?", (source_file,))
        self._conn.execute("DELETE FROM file_content WHERE source_file = ?", (source_file,))
        self._conn.commit()

    def delete_by_library(self, library: str) -> None:
        """Remove all entries for a library."""
        self._conn.execute("DELETE FROM symbols WHERE library = ?", (library,))
        self._conn.execute("DELETE FROM file_content WHERE library = ?", (library,))
        self._conn.commit()

    def _extract_symbols(self, content: str) -> set[str]:
        """Extract symbol-like tokens from content."""
        symbols: set[str] = set()

        # Python identifiers in code blocks
        code_blocks = re.findall(r"```\w*\n(.*?)```", content, re.DOTALL)
        for block in code_blocks:
            # Class/function names
            symbols.update(re.findall(r"class\s+(\w+)", block))
            symbols.update(re.findall(r"def\s+(\w+)", block))
            # Import names
            symbols.update(re.findall(r"from\s+\S+\s+import\s+(\w+)", block))
            symbols.update(re.findall(r"import\s+(\w+)", block))

        # Backtick-quoted identifiers
        symbols.update(re.findall(r"`(\w+)`", content))

        # CamelCase words (likely class names)
        symbols.update(re.findall(r"\b([A-Z][a-z]+(?:[A-Z][a-z]+)+)\b", content))

        return symbols

    def _tokenize_query(self, query: str) -> list[str]:
        """Split query into searchable terms."""
        # Split on whitespace and common delimiters
        tokens = re.findall(r"\w+", query)
        # Also keep the full query for phrase matching
        return [query] + tokens

    @property
    def count(self) -> int:
        cursor = self._conn.execute("SELECT COUNT(*) FROM symbols")
        return cursor.fetchone()[0]

    def close(self) -> None:
        self._conn.close()
