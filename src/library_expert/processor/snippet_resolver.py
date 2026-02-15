"""Resolve MDX snippet imports by inlining referenced content."""

from __future__ import annotations

import logging
import re
from pathlib import Path

logger = logging.getLogger(__name__)

# Patterns for MDX imports:
#   import Foo from "@snippets/bar.mdx"
#   import Foo from "../snippets/bar.mdx"
_IMPORT_RE = re.compile(
    r'^import\s+(\w+)\s+from\s+["\'](@snippets/|[./]*snippets/)([^"\']+)["\']',
    re.MULTILINE,
)
# Usage: <Foo /> or <Foo> ... </Foo>
_COMPONENT_SELF_CLOSING_RE = re.compile(r"<(\w+)\s*/\s*>")
_COMPONENT_BLOCK_RE = re.compile(r"<(\w+)(?:\s[^>]*)?>.*?</\1>", re.DOTALL)


class SnippetResolver:
    """Resolves MDX snippet imports by inlining file content."""

    def __init__(self, snippets_dir: Path):
        self.snippets_dir = Path(snippets_dir)
        self._cache: dict[str, str] = {}

    def _load_snippet(self, filename: str) -> str:
        """Load a snippet file content, with caching."""
        if filename in self._cache:
            return self._cache[filename]

        snippet_path = self.snippets_dir / filename
        if not snippet_path.exists():
            # Try without leading path components
            for candidate in self.snippets_dir.rglob(Path(filename).name):
                snippet_path = candidate
                break

        if snippet_path.exists():
            content = snippet_path.read_text(encoding="utf-8", errors="replace")
            self._cache[filename] = content
            return content

        logger.warning("Snippet not found: %s", filename)
        self._cache[filename] = ""
        return ""

    def resolve(self, mdx_content: str) -> str:
        """Resolve all snippet imports in MDX content.

        1. Find all import statements for snippets.
        2. Load the snippet content.
        3. Replace component usage with inlined content.
        4. Remove the import statements.
        """
        imports: dict[str, str] = {}  # component_name -> snippet_content

        for match in _IMPORT_RE.finditer(mdx_content):
            component_name = match.group(1)
            snippet_file = match.group(3)
            imports[component_name] = self._load_snippet(snippet_file)

        if not imports:
            return mdx_content

        result = mdx_content

        # Remove import lines
        result = _IMPORT_RE.sub("", result)

        # Replace component usages with inlined content
        for name, content in imports.items():
            # Self-closing: <ComponentName />
            result = re.sub(
                rf"<{re.escape(name)}\s*/\s*>",
                content,
                result,
            )
            # Block: <ComponentName>...</ComponentName>
            result = re.sub(
                rf"<{re.escape(name)}(?:\s[^>]*)?>.*?</{re.escape(name)}>",
                content,
                result,
                flags=re.DOTALL,
            )

        return result

    def resolve_file(self, file_path: Path) -> str:
        """Read and resolve a single MDX file."""
        content = Path(file_path).read_text(encoding="utf-8", errors="replace")
        return self.resolve(content)
