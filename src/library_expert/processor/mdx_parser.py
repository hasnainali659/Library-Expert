"""MDX/Markdown parser: strips JSX, extracts clean markdown content."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Patterns to strip JSX constructs while preserving text content
_JSX_IMPORT_RE = re.compile(r"^import\s+.*$", re.MULTILINE)
_JSX_EXPORT_RE = re.compile(r"^export\s+.*$", re.MULTILINE)
_JSX_SELF_CLOSING_RE = re.compile(r"<\w+[^>]*/\s*>")
_JSX_OPEN_CLOSE_RE = re.compile(r"</?(\w+)(?:\s[^>]*)?>")
_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", re.DOTALL)
_CODE_BLOCK_RE = re.compile(r"```[\w\s]*(?:\s+[^\n]*)?\n(.*?)```", re.DOTALL)
_CALLOUT_RE = re.compile(r"<Callout[^>]*>(.*?)</Callout>", re.DOTALL)
_TIP_RE = re.compile(r"<Tip[^>]*>(.*?)</Tip>", re.DOTALL)
_CARD_RE = re.compile(
    r'<Card\s+title="([^"]*)"[^>]*>(.*?)</Card>', re.DOTALL
)
_ICON_RE = re.compile(r"<Icon\s[^>]*/?\s*>")
_CODEGROUP_RE = re.compile(r"</?CodeGroup>")
_COLUMNS_RE = re.compile(r"</?Columns[^>]*>")
_CARDGROUP_RE = re.compile(r"</?CardGroup[^>]*>")
# Theme annotation in code blocks
_CODE_THEME_RE = re.compile(r"```(\w+)\s+theme=\{null\}")


@dataclass
class ParsedDoc:
    """Result of parsing an MDX file."""

    title: str = ""
    description: str = ""
    content: str = ""
    source_file: str = ""
    metadata: dict[str, str] = field(default_factory=dict)


class MDXParser:
    """Parse MDX files into clean markdown."""

    def parse(self, content: str, source_file: str = "") -> ParsedDoc:
        """Parse MDX content into clean markdown.

        Strips JSX components while preserving their text content,
        removes frontmatter, cleans up code block annotations.
        """
        result = content

        # Remove frontmatter
        result = _FRONTMATTER_RE.sub("", result)

        # Remove import/export statements
        result = _JSX_IMPORT_RE.sub("", result)
        result = _JSX_EXPORT_RE.sub("", result)

        # Preserve code blocks by temporarily replacing them
        code_blocks: list[str] = []

        def _save_code(m: re.Match) -> str:
            code_blocks.append(m.group(0))
            return f"__CODE_BLOCK_{len(code_blocks) - 1}__"

        result = _CODE_BLOCK_RE.sub(_save_code, result)

        # Convert Cards to markdown headers
        result = _CARD_RE.sub(r"**\1**: \2", result)

        # Convert Callouts/Tips to blockquotes
        result = _CALLOUT_RE.sub(r"> \1", result)
        result = _TIP_RE.sub(r"> **Tip**: \1", result)

        # Remove layout components
        result = _CODEGROUP_RE.sub("", result)
        result = _COLUMNS_RE.sub("", result)
        result = _CARDGROUP_RE.sub("", result)

        # Remove Icons
        result = _ICON_RE.sub("", result)

        # Remove remaining JSX self-closing tags
        result = _JSX_SELF_CLOSING_RE.sub("", result)

        # Remove remaining JSX open/close tags but keep inner text
        # Be careful: only strip known non-content tags
        for tag in [
            "Callout", "Tip", "Card", "CardGroup", "CodeGroup",
            "Columns", "Icon", "Tabs", "Tab",
        ]:
            result = re.sub(rf"</?{tag}[^>]*>", "", result)

        # Restore code blocks
        for i, block in enumerate(code_blocks):
            result = result.replace(f"__CODE_BLOCK_{i}__", block)

        # Clean up code block theme annotations
        result = _CODE_THEME_RE.sub(r"```\1", result)

        # Clean up excessive blank lines
        result = re.sub(r"\n{3,}", "\n\n", result)
        result = result.strip()

        # Extract title from first H1
        title = ""
        title_match = re.search(r"^#\s+(.+)$", result, re.MULTILINE)
        if title_match:
            title = title_match.group(1).strip()

        # Extract description from blockquote right after title
        description = ""
        desc_match = re.search(r"^#\s+.+\n+>\s*(.+)$", result, re.MULTILINE)
        if desc_match:
            description = desc_match.group(1).strip()

        return ParsedDoc(
            title=title,
            description=description,
            content=result,
            source_file=source_file,
        )

    def parse_file(self, file_path: Path) -> ParsedDoc:
        """Parse an MDX file from disk."""
        content = Path(file_path).read_text(encoding="utf-8", errors="replace")
        return self.parse(content, source_file=str(file_path))
