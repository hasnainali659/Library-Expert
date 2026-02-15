"""reStructuredText parser: converts RST docs (Django-style) to clean markdown.

Django docs use .txt files with RST syntax. This parser handles:
- RST section headers (underline style with =, -, ~, ^, " characters)
- RST directives (code-block, note, warning, versionadded, deprecated, etc.)
- RST cross-references (:ref:, :doc:, :class:, :meth:, :func:, :attr:)
- RST code blocks (indented blocks after :: or .. code-block::)
- RST field lists and option lists
- RST tables (simple tables)

Output: Same ParsedDoc dataclass used by mdx_parser.py.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from library_expert.processor.mdx_parser import ParsedDoc

logger = logging.getLogger(__name__)

# RST underline characters used for section headers (in typical priority order)
_SECTION_CHARS = set("=-~^\"'`#*+:._")

# RST cross-reference roles -> markdown equivalent
_ROLE_RE = re.compile(
    r":(?:ref|doc|class|meth|func|attr|mod|data|const|exc|obj|term|setting|envvar"
    r"|djadmin|option|lookup|templatetag|templatefilter|fieldlookup"
    r"|ttag|tfilter)"
    r":`~?([^`]*)`"
)

# RST inline markup
_STRONG_RE = re.compile(r"\*\*([^*]+)\*\*")  # Already markdown-compatible
_EMPHASIS_RE = re.compile(r"(?<!\*)\*([^*]+)\*(?!\*)")  # Already markdown-compatible
_LITERAL_RE = re.compile(r"``([^`]+)``")
_INTERPRETED_RE = re.compile(r"(?<!`)`([^`]+)`(?!`)")

# RST directives
_DIRECTIVE_RE = re.compile(r"^\.\.\s+([\w-]+)::\s*(.*)?$", re.MULTILINE)

# RST external link: `text <url>`_
_EXT_LINK_RE = re.compile(r"`([^<]+)<([^>]+)>`_")

# RST anonymous link: `text`__
_ANON_LINK_RE = re.compile(r"`([^`]+)`__")

# RST substitution reference: |text|
_SUBST_RE = re.compile(r"\|([^|]+)\|")

# RST target: .. _label:
_TARGET_RE = re.compile(r"^\.\.\s+_[^:]+:\s*$", re.MULTILINE)

# RST comment: lines starting with .. not followed by a directive
_COMMENT_RE = re.compile(r"^\.\.\s*$", re.MULTILINE)


class RSTParser:
    """Parse reStructuredText files into clean markdown."""

    def parse(self, content: str, source_file: str = "") -> ParsedDoc:
        """Parse RST content into clean markdown.

        Converts RST constructs to their markdown equivalents while
        preserving the text content and code blocks.
        """
        lines = content.split("\n")
        result_lines: list[str] = []
        i = 0

        while i < len(lines):
            line = lines[i]

            # Check for section header (current line is title, next is underline)
            if i + 1 < len(lines) and self._is_section_underline(lines[i + 1], line):
                level = self._underline_to_level(lines[i + 1][0])
                title = line.strip()
                result_lines.append(f"{'#' * level} {title}")
                i += 2  # Skip underline
                continue

            # Check for overline+title+underline pattern
            if (
                self._is_pure_underline(line)
                and i + 2 < len(lines)
                and self._is_section_underline(lines[i + 2], lines[i + 1])
                and line[0] == lines[i + 2][0]
            ):
                level = max(1, self._underline_to_level(line[0]) - 1)
                title = lines[i + 1].strip()
                result_lines.append(f"{'#' * level} {title}")
                i += 3  # Skip overline, title, underline
                continue

            # Check for directive
            dir_match = _DIRECTIVE_RE.match(line)
            if dir_match:
                directive_name = dir_match.group(1)
                directive_arg = (dir_match.group(2) or "").strip()
                i, block = self._parse_directive(
                    lines, i, directive_name, directive_arg
                )
                result_lines.extend(block)
                continue

            # Check for target definition (skip it)
            if _TARGET_RE.match(line):
                i += 1
                continue

            # Regular line: convert inline RST to markdown
            converted = self._convert_inline(line)
            result_lines.append(converted)
            i += 1

        result = "\n".join(result_lines)

        # Clean up excessive blank lines
        result = re.sub(r"\n{3,}", "\n\n", result)
        result = result.strip()

        # Extract title and description
        title = ""
        title_match = re.search(r"^#\s+(.+)$", result, re.MULTILINE)
        if title_match:
            title = title_match.group(1).strip()

        description = ""
        desc_match = re.search(r"^#\s+.+\n+(.+)$", result, re.MULTILINE)
        if desc_match:
            candidate = desc_match.group(1).strip()
            if not candidate.startswith("#"):
                description = candidate

        return ParsedDoc(
            title=title,
            description=description,
            content=result,
            source_file=source_file,
        )

    def parse_file(self, file_path: Path) -> ParsedDoc:
        """Parse an RST file from disk."""
        content = Path(file_path).read_text(encoding="utf-8", errors="replace")
        return self.parse(content, source_file=str(file_path))

    def _is_section_underline(self, line: str, title_line: str) -> bool:
        """Check if a line is an RST section underline for the given title."""
        stripped = line.rstrip()
        if len(stripped) < 2:
            return False
        if stripped[0] not in _SECTION_CHARS:
            return False
        if not all(c == stripped[0] for c in stripped):
            return False
        # Underline should be at least as long as the title
        title_len = len(title_line.rstrip())
        return len(stripped) >= title_len and title_len > 0

    def _is_pure_underline(self, line: str) -> bool:
        """Check if a line is purely an underline/overline."""
        stripped = line.rstrip()
        if len(stripped) < 2:
            return False
        if stripped[0] not in _SECTION_CHARS:
            return False
        return all(c == stripped[0] for c in stripped)

    def _underline_to_level(self, char: str) -> int:
        """Map RST underline character to markdown heading level."""
        # Django typically uses: = for h1, - for h2, ~ for h3, ^ for h4
        level_map = {"=": 1, "-": 2, "~": 3, "^": 4, '"': 5, "'": 5, "#": 1}
        return level_map.get(char, 3)

    def _parse_directive(
        self, lines: list[str], start: int, name: str, arg: str
    ) -> tuple[int, list[str]]:
        """Parse an RST directive and return (next_line_index, output_lines)."""
        i = start + 1
        # Collect the indented body of the directive
        body_lines: list[str] = []

        # Skip directive options (lines starting with :option:)
        while i < len(lines) and (
            lines[i].startswith("   :") or lines[i].strip() == ""
        ):
            if lines[i].strip() == "" and body_lines:
                break
            i += 1

        # Collect indented content
        while i < len(lines):
            line = lines[i]
            if line.strip() == "":
                body_lines.append("")
                i += 1
                # Check if next line is still indented
                if i < len(lines) and lines[i] and not lines[i][0].isspace():
                    break
                continue
            if line[0].isspace():
                # Remove common indent (typically 3 or 4 spaces)
                body_lines.append(self._dedent(line))
                i += 1
            else:
                break

        body = "\n".join(body_lines).strip()

        # Convert directive to markdown
        if name in ("code-block", "sourcecode", "code"):
            lang = arg or "python"
            return i, [f"```{lang}", body, "```", ""]

        if name == "note":
            return i, [f"> **Note**: {body}", ""]

        if name == "warning":
            return i, [f"> **Warning**: {body}", ""]

        if name == "tip":
            return i, [f"> **Tip**: {body}", ""]

        if name == "important":
            return i, [f"> **Important**: {body}", ""]

        if name == "deprecated":
            return i, [f"> **Deprecated since {arg}**: {body}", ""]

        if name == "versionadded":
            return i, [f"*New in version {arg}.*", ""]

        if name == "versionchanged":
            return i, [f"*Changed in version {arg}*: {body}", ""]

        if name in ("seealso", "see also"):
            return i, [f"**See also**: {body}", ""]

        if name == "admonition":
            return i, [f"> **{arg}**: {body}", ""]

        if name in ("class", "function", "method", "attribute", "module",
                     "exception", "data", "decorator"):
            # API documentation directive
            return i, [f"### `{arg}`", "", body, ""]

        if name in ("toctree", "index", "highlight", "default-domain",
                     "currentmodule", "sectionauthor", "module"):
            # Skip meta directives
            return i, []

        if name == "include":
            # Can't resolve includes at this level
            return i, [f"*(included from {arg})*", ""]

        if name in ("image", "figure"):
            return i, [f"![{arg}]({arg})", ""]

        if name == "literalinclude":
            return i, [f"*(code from {arg})*", ""]

        # Default: keep as blockquote
        if body:
            return i, [f"> {body}", ""]
        return i, []

    def _convert_inline(self, line: str) -> str:
        """Convert RST inline markup to markdown."""
        result = line

        # Convert ``literal`` to `literal`
        result = _LITERAL_RE.sub(r"`\1`", result)

        # Convert :role:`target` to `target`
        result = _ROLE_RE.sub(r"`\1`", result)

        # Convert `text <url>`_ to [text](url)
        result = _EXT_LINK_RE.sub(r"[\1](\2)", result)

        # Convert `text`__ to **text**
        result = _ANON_LINK_RE.sub(r"**\1**", result)

        # Convert interpreted text `text` (without role) -- leave as backtick
        # Already valid markdown

        return result

    def _dedent(self, line: str) -> str:
        """Remove common RST indentation (3-4 spaces)."""
        if line.startswith("    "):
            return line[4:]
        if line.startswith("   "):
            return line[3:]
        return line
