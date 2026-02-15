"""Ordered context assembly for Claude based on query type."""

from __future__ import annotations

from library_expert.query.classifier import QueryType, ClassifiedQuery


class ContextBuilder:
    """Assemble retrieved content in optimal order based on query type.

    The order matters for LLM accuracy:
    - API queries: signatures first, then guides, then examples
    - How-to queries: guides first, then examples, then API ref
    - Example queries: examples first, then guides
    - Migration: changelog first, then migration guide, then deprecations
    """

    # Priority orderings for each query type
    _ORDERINGS: dict[QueryType, list[str]] = {
        QueryType.HOWTO: ["guide", "example", "api_ref", "migration", "changelog"],
        QueryType.API_REF: ["api_ref", "example", "guide", "migration", "changelog"],
        QueryType.EXAMPLE: ["example", "guide", "api_ref", "migration", "changelog"],
        QueryType.MIGRATION: ["changelog", "migration", "api_ref", "guide", "example"],
        QueryType.CONCEPT: ["guide", "api_ref", "example", "migration", "changelog"],
        QueryType.TROUBLESHOOT: ["guide", "example", "api_ref", "migration", "changelog"],
        QueryType.GENERAL: ["guide", "api_ref", "example", "migration", "changelog"],
    }

    def build_context(
        self,
        classified_query: ClassifiedQuery,
        results: list[dict],
        deprecation_warnings: list[str] | None = None,
        version_warnings: list[str] | None = None,
        max_tokens: int = 500_000,
    ) -> str:
        """Build ordered context string from retrieval results.

        Args:
            classified_query: The classified query.
            results: List of result dicts with 'content', 'metadata'.
            deprecation_warnings: Deprecation warnings to include.
            version_warnings: Version mismatch warnings.
            max_tokens: Maximum token estimate for output.
        """
        ordering = self._ORDERINGS.get(
            classified_query.query_type, self._ORDERINGS[QueryType.GENERAL]
        )

        # Group results by chunk_type
        grouped: dict[str, list[dict]] = {}
        for r in results:
            chunk_type = r.get("metadata", {}).get("chunk_type", "guide")
            grouped.setdefault(chunk_type, []).append(r)

        # Assemble in order
        sections: list[str] = []
        token_count = 0

        # Add warnings at the top
        if version_warnings:
            warning_block = "## Version Warnings\n\n" + "\n".join(
                f"- {w}" for w in version_warnings
            )
            sections.append(warning_block)
            token_count += len(warning_block) // 4

        if deprecation_warnings:
            dep_block = "## Deprecation Warnings\n\n" + "\n".join(
                f"- {w}" for w in deprecation_warnings
            )
            sections.append(dep_block)
            token_count += len(dep_block) // 4

        # Add results by priority order
        for chunk_type in ordering:
            items = grouped.get(chunk_type, [])
            if not items:
                continue

            type_label = self._type_label(chunk_type)
            section_lines = [f"## {type_label}\n"]

            for item in items:
                content = item.get("content", "")
                title = item.get("metadata", {}).get("title", "")
                source = item.get("metadata", {}).get("source_file", "")

                est_tokens = len(content) // 4
                if token_count + est_tokens > max_tokens:
                    section_lines.append(
                        f"\n> (Truncated: {max_tokens} token limit reached)\n"
                    )
                    break

                if title:
                    section_lines.append(f"### {title}\n")
                if source:
                    section_lines.append(f"*Source: {source}*\n")
                section_lines.append(content)
                section_lines.append("")
                token_count += est_tokens

            sections.append("\n".join(section_lines))

            if token_count >= max_tokens:
                break

        return "\n\n".join(sections)

    def _type_label(self, chunk_type: str) -> str:
        """Human-readable label for chunk types."""
        labels = {
            "guide": "Documentation Guides",
            "api_ref": "API Reference",
            "example": "Code Examples",
            "migration": "Migration Guides",
            "changelog": "Changelog",
        }
        return labels.get(chunk_type, chunk_type.title())
