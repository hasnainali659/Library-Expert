"""Extract code examples from processed documentation."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import dataclass, field, asdict
from pathlib import Path

logger = logging.getLogger(__name__)

_CODE_BLOCK_RE = re.compile(
    r"```(\w+)?(?:\s+[^\n]*)?\n(.*?)```", re.DOTALL
)
_IMPORT_RE = re.compile(r"^(?:from|import)\s+\S+", re.MULTILINE)


@dataclass
class CodeExample:
    """An extracted code example with metadata."""

    example_id: str
    library: str
    topic: str
    language: str
    code: str
    imports: list[str] = field(default_factory=list)
    source_file: str = ""
    is_complete: bool = False  # Has imports + runnable code
    section_title: str = ""


class ExampleExtractor:
    """Extract and index code examples from documentation."""

    def __init__(self, library: str):
        self.library = library

    def extract_from_content(
        self,
        content: str,
        source_file: str = "",
        topic: str = "",
    ) -> list[CodeExample]:
        """Extract all code blocks from markdown content."""
        examples: list[CodeExample] = []

        # Find the current section title for context
        current_section = topic or "general"
        section_re = re.compile(r"^##\s+(.+)$", re.MULTILINE)

        for match in _CODE_BLOCK_RE.finditer(content):
            lang = match.group(1) or "text"
            code = match.group(2).strip()

            if not code or lang in ("bash", "shell", "sh", "text", "json", "yaml"):
                continue

            # Find nearest section header before this code block
            for sec_match in section_re.finditer(content[: match.start()]):
                current_section = sec_match.group(1).strip().lower()

            # Extract imports from the code
            imports = _IMPORT_RE.findall(code)
            is_complete = bool(imports) and len(code.split("\n")) > 2

            example_id = hashlib.sha256(
                f"{self.library}:{source_file}:{code[:100]}".encode()
            ).hexdigest()[:16]

            examples.append(
                CodeExample(
                    example_id=example_id,
                    library=self.library,
                    topic=current_section,
                    language=lang,
                    code=code,
                    imports=imports,
                    source_file=source_file,
                    is_complete=is_complete,
                    section_title=current_section,
                )
            )

        return examples

    def extract_from_file(self, file_path: Path, topic: str = "") -> list[CodeExample]:
        """Extract examples from a file."""
        content = Path(file_path).read_text(encoding="utf-8", errors="replace")
        return self.extract_from_content(
            content, source_file=str(file_path), topic=topic
        )

    def save_examples(self, examples: list[CodeExample], output_dir: Path) -> None:
        """Save examples to individual files and an index."""
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)

        index: list[dict] = []

        for ex in examples:
            # Save individual example
            filename = f"{ex.example_id}.py"
            (output_dir / filename).write_text(ex.code, encoding="utf-8")

            index.append({
                "example_id": ex.example_id,
                "library": ex.library,
                "topic": ex.topic,
                "language": ex.language,
                "is_complete": ex.is_complete,
                "source_file": ex.source_file,
                "section_title": ex.section_title,
                "filename": filename,
            })

        # Save index
        (output_dir / "index.json").write_text(
            json.dumps(index, indent=2), encoding="utf-8"
        )
        logger.info("Saved %d examples to %s", len(examples), output_dir)

    def load_index(self, output_dir: Path) -> list[dict]:
        """Load the examples index."""
        index_file = Path(output_dir) / "index.json"
        if not index_file.exists():
            return []
        return json.loads(index_file.read_text(encoding="utf-8"))
