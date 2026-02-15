"""Assemble processed docs into single master files (markdown)."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


class DocCompiler:
    """Compile processed documentation into complete output files."""

    def __init__(self, data_dir: Path, output_dir: Path):
        self.data_dir = Path(data_dir)
        self.output_dir = Path(output_dir)

    def compile_library(self, library: str) -> dict[str, Path]:
        """Compile all output files for a single library.

        Returns dict of output_type -> file_path.
        """
        lib_data = self.data_dir / library
        lib_output = self.output_dir / library
        lib_output.mkdir(parents=True, exist_ok=True)

        results: dict[str, Path] = {}

        # 1. Complete documentation
        complete = self._compile_complete(library, lib_data, lib_output)
        if complete:
            results["complete"] = complete

        # 2. API reference only
        api_ref = self._compile_api_reference(library, lib_data, lib_output)
        if api_ref:
            results["api_reference"] = api_ref

        # 3. Examples only
        examples = self._compile_examples(library, lib_data, lib_output)
        if examples:
            results["examples"] = examples

        return results

    def compile_ecosystem(self, libraries: list[str]) -> Path:
        """Compile all libraries into a single ecosystem file."""
        self.output_dir.mkdir(parents=True, exist_ok=True)
        output_path = self.output_dir / "ecosystem_complete.md"

        sections: list[str] = []
        sections.append("# LangChain Ecosystem - Complete Documentation\n")
        sections.append(
            f"*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n"
        )
        sections.append("---\n")

        # Order by dependency: langchain -> langgraph -> deepagents
        ordered = sorted(
            libraries,
            key=lambda l: {"langchain": 0, "langgraph": 1, "deepagents": 2}.get(l, 99),
        )

        for lib in ordered:
            lib_complete = self.output_dir / lib / f"{lib}_complete.md"
            if lib_complete.exists():
                content = lib_complete.read_text(encoding="utf-8", errors="replace")
                # Increase header level by 1
                content = content.replace("\n# ", "\n## ").replace("\n## ", "\n### ")
                sections.append(f"\n# {lib.title()}\n")
                sections.append(content)
                sections.append("\n---\n")

        output_path.write_text("\n".join(sections), encoding="utf-8")
        logger.info("Compiled ecosystem docs to %s", output_path)
        return output_path

    def _compile_complete(
        self, library: str, lib_data: Path, lib_output: Path
    ) -> Path | None:
        """Compile complete documentation: guides + API ref + examples + deprecations."""
        output_path = lib_output / f"{library}_complete.md"
        sections: list[str] = []

        # Header
        sections.append(f"# {library.title()} - Complete Documentation\n")
        sections.append(
            f"*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n"
        )

        # Load metadata
        meta_file = lib_data / "metadata.json"
        if meta_file.exists():
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
            if "last_updated" in meta:
                sections.append(f"*Last synced: {meta['last_updated']}*\n")

        sections.append("\n---\n")

        # Part 1: Guides
        guides_dir = lib_data / "processed" / "guides"
        if guides_dir.exists():
            sections.append("\n# Part 1: Conceptual Guides\n")
            for md_file in sorted(guides_dir.glob("*.md")):
                content = md_file.read_text(encoding="utf-8", errors="replace")
                sections.append(content)
                sections.append("\n---\n")

        # Part 2: API Reference
        api_dir = lib_data / "processed" / "api_reference"
        if api_dir.exists():
            sections.append("\n# Part 2: API Reference\n")
            for md_file in sorted(api_dir.glob("*.md")):
                content = md_file.read_text(encoding="utf-8", errors="replace")
                sections.append(content)
                sections.append("\n---\n")

        # Part 3: Code Examples
        examples_dir = lib_data / "processed" / "examples"
        if examples_dir.exists():
            sections.append("\n# Part 3: Code Examples\n")
            for py_file in sorted(examples_dir.glob("*.py")):
                code = py_file.read_text(encoding="utf-8", errors="replace")
                sections.append(f"```python\n{code}\n```\n")

        # Part 4: Deprecation Reference
        dep_file = lib_data / "deprecations.json"
        if dep_file.exists():
            deps = json.loads(dep_file.read_text(encoding="utf-8"))
            if deps:
                sections.append("\n# Part 4: Deprecated APIs\n")
                sections.append("| Symbol | Since | Removal | Alternative |")
                sections.append("|--------|-------|---------|-------------|")
                for d in deps:
                    sections.append(
                        f"| `{d['symbol']}` | {d.get('since_version', '?')} "
                        f"| {d.get('removal_version', '?')} "
                        f"| `{d.get('alternative', '')}` |"
                    )
                sections.append("")

        if len(sections) <= 4:  # Only headers, no content
            return None

        output_path.write_text("\n".join(sections), encoding="utf-8")
        logger.info("Compiled %s complete docs to %s", library, output_path)
        return output_path

    def _compile_api_reference(
        self, library: str, lib_data: Path, lib_output: Path
    ) -> Path | None:
        """Compile API reference only."""
        api_dir = lib_data / "processed" / "api_reference"
        if not api_dir.exists():
            return None

        output_path = lib_output / f"{library}_api_reference.md"
        sections: list[str] = [
            f"# {library.title()} - API Reference\n",
            f"*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n",
            "---\n",
        ]

        for md_file in sorted(api_dir.glob("*.md")):
            content = md_file.read_text(encoding="utf-8", errors="replace")
            sections.append(content)
            sections.append("\n---\n")

        if len(sections) <= 3:
            return None

        output_path.write_text("\n".join(sections), encoding="utf-8")
        return output_path

    def _compile_examples(
        self, library: str, lib_data: Path, lib_output: Path
    ) -> Path | None:
        """Compile examples only."""
        examples_dir = lib_data / "processed" / "examples"
        if not examples_dir.exists():
            return None

        index_file = examples_dir / "index.json"
        if not index_file.exists():
            return None

        index = json.loads(index_file.read_text(encoding="utf-8"))
        if not index:
            return None

        output_path = lib_output / f"{library}_examples.md"
        sections: list[str] = [
            f"# {library.title()} - Code Examples\n",
            f"*Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}*\n",
            f"*{len(index)} examples*\n",
            "---\n",
        ]

        # Group by topic
        by_topic: dict[str, list[dict]] = {}
        for ex in index:
            topic = ex.get("topic", "general")
            by_topic.setdefault(topic, []).append(ex)

        for topic, examples in sorted(by_topic.items()):
            sections.append(f"\n## {topic.title()}\n")
            for ex in examples:
                filename = ex.get("filename", "")
                py_path = examples_dir / filename
                if py_path.exists():
                    code = py_path.read_text(encoding="utf-8", errors="replace")
                    sections.append(f"```python\n{code}\n```\n")

        output_path.write_text("\n".join(sections), encoding="utf-8")
        return output_path
