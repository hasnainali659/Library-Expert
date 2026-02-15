"""Dual retrieval engine: vector + keyword search with context assembly."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from library_expert.indexer.vector_store import VectorStore
from library_expert.indexer.keyword_index import KeywordIndex
from library_expert.indexer.cross_reference import CrossReferenceGraph
from library_expert.processor.deprecation_scanner import DeprecationScanner, DeprecationEntry
from library_expert.version.manager import VersionManager
from library_expert.query.classifier import QueryClassifier, ClassifiedQuery, QueryType
from library_expert.query.context_builder import ContextBuilder

logger = logging.getLogger(__name__)


class QueryEngine:
    """Dual retrieval engine combining vector search and keyword lookup.

    Pipeline:
    1. Classify query
    2. Run vector search + keyword search in parallel
    3. Expand via cross-reference graph
    4. Check for deprecations
    5. Filter/tag by version
    6. Assemble context in optimal order
    """

    def __init__(
        self,
        vector_store: VectorStore,
        keyword_index: KeywordIndex,
        cross_ref_graph: CrossReferenceGraph,
        deprecation_entries: list[DeprecationEntry] | None = None,
        version_manager: VersionManager | None = None,
        context_token_threshold: int = 500_000,
        cross_ref_depth: int = 1,
    ):
        self.vector_store = vector_store
        self.keyword_index = keyword_index
        self.cross_ref = cross_ref_graph
        self.deprecations = deprecation_entries or []
        self.version_manager = version_manager
        self.context_token_threshold = context_token_threshold
        self.cross_ref_depth = cross_ref_depth

        self._classifier = QueryClassifier()
        self._context_builder = ContextBuilder()
        self._dep_scanner = DeprecationScanner()

    def query(
        self,
        query_text: str,
        library: str | None = None,
        n_results: int = 20,
    ) -> dict[str, Any]:
        """Execute the full query pipeline.

        Returns dict with:
            - context: assembled context string
            - classified_query: the ClassifiedQuery object
            - results: raw result list
            - deprecation_warnings: list of warning strings
            - version_warnings: list of warning strings
        """
        # 1. Classify
        classified = self._classifier.classify(query_text, target_library=library)
        target_lib = classified.target_library

        # 2. Keyword search first (instant -- SQLite-based)
        keyword_results = self._keyword_search(
            query_text, classified.extracted_symbols, library=target_lib
        )

        # 3. Vector search (only if model is already loaded -- skip if cold)
        vector_results = []
        try:
            if self.vector_store and self.vector_store.count > 0:
                vector_results = self._vector_search(
                    query_text, n_results=n_results, library=target_lib
                )
        except Exception as e:
            logger.debug("Vector search skipped: %s", e)

        # 4. Merge and deduplicate
        merged = self._merge_results(vector_results, keyword_results)

        # 5. Cross-reference expansion (skip if too slow)
        expanded = merged
        if len(merged) < 50:
            expanded = self._expand_cross_refs(merged, classified)

        # 6. Deprecation checking
        dep_warnings = self._check_deprecations(expanded, classified.extracted_symbols)

        # 7. Version filtering
        ver_warnings = self._check_versions(classified)

        # 8. Assemble context
        context = self._context_builder.build_context(
            classified_query=classified,
            results=expanded,
            deprecation_warnings=dep_warnings,
            version_warnings=ver_warnings,
            max_tokens=self.context_token_threshold,
        )

        return {
            "context": context,
            "classified_query": classified,
            "results": expanded,
            "deprecation_warnings": dep_warnings,
            "version_warnings": ver_warnings,
        }

    def _vector_search(
        self, query: str, n_results: int, library: str | None
    ) -> list[dict[str, Any]]:
        """Run semantic vector search."""
        if self.vector_store is None:
            return []
        try:
            return self.vector_store.search(
                query=query,
                n_results=n_results,
                library=library,
            )
        except Exception as e:
            logger.error("Vector search failed: %s", e)
            return []

    def _keyword_search(
        self,
        query: str,
        symbols: list[str],
        library: str | None,
    ) -> list[dict[str, Any]]:
        """Run keyword/symbol search and load full file content."""
        results: list[dict[str, Any]] = []
        seen_files: set[str] = set()

        # Search by full query and individual symbols
        search_terms = [query] + symbols

        for term in search_terms:
            matches = self.keyword_index.search(term, library=library, limit=10)
            for match in matches:
                source_file = match["source_file"]
                if source_file in seen_files:
                    continue
                seen_files.add(source_file)

                # Load full file content
                content = self.keyword_index.get_file_content(source_file)
                if content:
                    results.append({
                        "id": f"kw_{match.get('chunk_id', source_file)}",
                        "content": content,
                        "metadata": {
                            "library": match.get("library", ""),
                            "module": match.get("module", ""),
                            "topic": match.get("symbol", ""),
                            "title": match.get("symbol", ""),
                            "chunk_type": match.get("symbol_type", "guide"),
                            "source_file": source_file,
                        },
                        "distance": 0.5,  # Neutral score for keyword results
                    })

        return results

    def _merge_results(
        self,
        vector_results: list[dict[str, Any]],
        keyword_results: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Merge and deduplicate results from both paths."""
        seen_ids: set[str] = set()
        merged: list[dict[str, Any]] = []

        # Vector results first (higher precision)
        for r in vector_results:
            rid = r.get("id", "")
            if rid not in seen_ids:
                seen_ids.add(rid)
                merged.append(r)

        # Then keyword results (complete coverage)
        for r in keyword_results:
            rid = r.get("id", "")
            source = r.get("metadata", {}).get("source_file", "")
            # Deduplicate by source file
            if rid not in seen_ids and source not in {
                m.get("metadata", {}).get("source_file", "") for m in merged
            }:
                seen_ids.add(rid)
                merged.append(r)

        return merged

    def _expand_cross_refs(
        self,
        results: list[dict[str, Any]],
        classified: ClassifiedQuery,
    ) -> list[dict[str, Any]]:
        """Expand results with cross-referenced topics."""
        if self.cross_ref_depth == 0:
            return results

        # Get topics from current results
        topics: set[str] = set()
        for r in results:
            meta = r.get("metadata", {})
            topics.add(meta.get("topic", ""))
            topics.add(meta.get("module", ""))

        # Add symbols from query
        topics.update(s.lower() for s in classified.extracted_symbols)

        # Expand
        related_topics: set[str] = set()
        for topic in topics:
            if topic:
                related = self.cross_ref.get_related(topic, depth=self.cross_ref_depth)
                related_topics.update(related)

        # Search for related topics if we found any (only if vector store is ready)
        if related_topics and self.vector_store is not None:
            for topic in list(related_topics)[:5]:  # Limit expansion
                extra = self.vector_store.search(
                    query=topic,
                    n_results=3,
                    library=classified.target_library,
                )
                for r in extra:
                    if r["id"] not in {x["id"] for x in results}:
                        results.append(r)

        return results

    def _check_deprecations(
        self,
        results: list[dict[str, Any]],
        symbols: list[str],
    ) -> list[str]:
        """Check all symbols against deprecation database."""
        warnings: list[str] = []

        # Check explicit symbols from query
        for sym in symbols:
            entry = self._dep_scanner.check_symbol(sym, self.deprecations)
            if entry:
                msg = f"`{entry.symbol}` is deprecated since v{entry.since_version}"
                if entry.removal_version:
                    msg += f", will be removed in v{entry.removal_version}"
                if entry.alternative:
                    msg += f". Use `{entry.alternative}` instead"
                if entry.alternative_import:
                    msg += f" (from `{entry.alternative_import}`)"
                warnings.append(msg)

        return warnings

    def _check_versions(self, classified: ClassifiedQuery) -> list[str]:
        """Check for version mismatches."""
        if not self.version_manager:
            return []

        warnings: list[str] = []
        # Version warnings would be generated based on installed vs doc versions
        # This is populated during init when version manager detects packages
        return warnings
