"""Section-based chunking with rich metadata."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Chunk:
    """A logical section of documentation."""

    chunk_id: str
    library: str
    module: str
    topic: str
    title: str
    content: str
    chunk_type: str  # guide, api_ref, example, migration, changelog
    source_file: str
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def token_estimate(self) -> int:
        """Rough token estimate (1 token ~ 4 chars)."""
        return len(self.content) // 4


_HEADER_RE = re.compile(r"^(#{1,3})\s+(.+)$", re.MULTILINE)


class Chunker:
    """Split parsed markdown into logical chunks by H2/H3 sections."""

    def __init__(self, library: str, chunk_type: str = "guide"):
        self.library = library
        self.chunk_type = chunk_type

    def chunk(
        self, content: str, source_file: str = "", module: str = ""
    ) -> list[Chunk]:
        """Split content into chunks at H2 boundaries.

        Each H2 section becomes one chunk. H3 subsections are kept
        within their parent H2 chunk to preserve context.
        """
        if not content.strip():
            return []

        sections = self._split_by_headers(content)
        chunks: list[Chunk] = []

        for title, section_content in sections:
            chunk_id = self._make_id(source_file, title)
            topic = self._extract_topic(title, source_file)

            chunks.append(
                Chunk(
                    chunk_id=chunk_id,
                    library=self.library,
                    module=module or self._guess_module(source_file),
                    topic=topic,
                    title=title,
                    content=section_content,
                    chunk_type=self.chunk_type,
                    source_file=source_file,
                )
            )

        return chunks

    def _split_by_headers(
        self, content: str
    ) -> list[tuple[str, str]]:
        """Split content at H2 (##) boundaries."""
        lines = content.split("\n")
        sections: list[tuple[str, str]] = []
        current_title = "Introduction"
        current_lines: list[str] = []

        for line in lines:
            h2_match = re.match(r"^##\s+(.+)$", line)
            if h2_match:
                # Save previous section
                if current_lines:
                    text = "\n".join(current_lines).strip()
                    if text:
                        sections.append((current_title, text))
                current_title = h2_match.group(1).strip()
                current_lines = [line]
            else:
                current_lines.append(line)

        # Save last section
        if current_lines:
            text = "\n".join(current_lines).strip()
            if text:
                sections.append((current_title, text))

        return sections

    _counter: int = 0

    def _make_id(self, source_file: str, title: str, content: str = "") -> str:
        """Create a deterministic unique chunk ID."""
        Chunker._counter += 1
        raw = f"{self.library}:{source_file}:{title}:{Chunker._counter}:{content[:50]}"
        return hashlib.sha256(raw.encode()).hexdigest()[:16]

    def _extract_topic(self, title: str, source_file: str) -> str:
        """Extract a topic name from the section title."""
        # Clean up common patterns
        topic = re.sub(r"[<>{}()\[\]]", "", title)
        topic = re.sub(r"\s+", " ", topic).strip()
        return topic.lower()

    def _guess_module(self, source_file: str) -> str:
        """Guess the module name from the source file path."""
        p = Path(source_file)
        # Use the stem (filename without extension) as module
        return p.stem.replace("-", "_").replace(" ", "_")

    def chunk_file(
        self, file_path: Path, module: str = ""
    ) -> list[Chunk]:
        """Read and chunk a file."""
        content = Path(file_path).read_text(encoding="utf-8", errors="replace")
        return self.chunk(content, source_file=str(file_path), module=module)
