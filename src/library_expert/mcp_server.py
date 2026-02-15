"""Cursor MCP server exposing documentation tools via stdio (FastMCP)."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from mcp.server.fastmcp import FastMCP

logger = logging.getLogger(__name__)

mcp = FastMCP(
    name="library-expert",
    instructions=(
        "Library Expert: local documentation agent with indexed docs for "
        "LangChain, LangGraph, Deep Agents, Django, React, Modal, and Unsloth. "
        "Use these tools to search docs, look up API references, get code examples, "
        "check deprecations, and more. All docs are indexed locally for fast retrieval."
    ),
)

# ── Engine loading (fast keyword-only + background vector upgrade) ─────

_engine = None
_config = None
_vector_ready = False


def _get_config():
    global _config
    if _config is None:
        from library_expert.config import load_config
        _config = load_config()
    return _config


def _get_engine():
    """Get the query engine. Loads keyword-only first (instant), vector upgrades in background."""
    global _engine, _vector_ready
    if _engine is not None:
        return _engine

    from library_expert.config import resolve_path
    from library_expert.indexer.keyword_index import KeywordIndex
    from library_expert.indexer.cross_reference import CrossReferenceGraph
    from library_expert.processor.deprecation_scanner import DeprecationScanner
    from library_expert.query.engine import QueryEngine

    config = _get_config()
    data_dir = resolve_path(config, config.settings.data_dir)

    # Keyword index loads instantly (SQLite)
    kw_index = KeywordIndex(
        db_path=resolve_path(config, config.settings.keyword_index_dir),
    )

    xref = CrossReferenceGraph()
    for lib_name in config.libraries:
        xref_path = data_dir / lib_name / "cross_references.json"
        xref.load(xref_path)

    dep_scanner = DeprecationScanner()
    all_deps = []
    for lib_name in config.libraries:
        dep_path = data_dir / lib_name / "deprecations.json"
        all_deps.extend(dep_scanner.load_database(dep_path))

    # Create engine with NO vector store initially (fast startup)
    # Use a lower token threshold for MCP (responses must be fast)
    _engine = QueryEngine(
        vector_store=None,
        keyword_index=kw_index,
        cross_ref_graph=xref,
        deprecation_entries=all_deps,
        context_token_threshold=8000,  # ~32K chars -- keeps MCP responses snappy
        cross_ref_depth=1,
    )

    # Load vector store in background thread (slow, but doesn't block queries)
    if not _vector_ready:
        import threading

        def _load_vector():
            global _vector_ready
            try:
                from library_expert.indexer.vector_store import VectorStore
                vs = VectorStore(
                    persist_dir=resolve_path(config, config.settings.vectordb_dir),
                    embedding_model=config.settings.embedding_model,
                )
                _engine.vector_store = vs
                _vector_ready = True
                logger.info("Vector search ready (%d chunks)", vs.count)
            except Exception as e:
                logger.debug("Vector store failed to load: %s", e)

        threading.Thread(target=_load_vector, daemon=True).start()

    return _engine


# ── Tools ──────────────────────────────────────────────────────────────


_MAX_RESPONSE = 30000  # ~7500 tokens -- keeps MCP responses fast


@mcp.tool()
def search_docs(query: str, library: str = "", module: str = "") -> str:
    """Search documentation for LangChain, LangGraph, Deep Agents, Django, React, Modal, Unsloth.

    Returns relevant docs context with guides, API references, code examples,
    deprecation warnings, and version notes.

    Args:
        query: Your search query (e.g., "How to use streaming with ChatAnthropic")
        library: Optional target library: langchain, langgraph, deepagents, django, react, modal, unsloth
        module: Optional target module name
    """
    engine = _get_engine()
    result = engine.query(query, library=library or None, n_results=10)
    ctx = result["context"]
    if len(ctx) > _MAX_RESPONSE:
        ctx = ctx[:_MAX_RESPONSE] + "\n\n... (truncated for speed, use get_full_docs for complete content)"
    return ctx


@mcp.tool()
def get_api_reference(symbol_name: str) -> str:
    """Get exact API reference for a symbol: full signature, type hints, docstring, deprecation status.

    Args:
        symbol_name: Class or function name (e.g., ChatAnthropic, StateGraph, create_deep_agent)
    """
    engine = _get_engine()
    result = engine.query(f"API reference for {symbol_name}", n_results=10)
    ctx = result["context"]
    return ctx[:_MAX_RESPONSE] if len(ctx) > _MAX_RESPONSE else ctx


@mcp.tool()
def get_module_docs(module_name: str) -> str:
    """Load complete documentation for a module (all classes, functions, examples).

    Args:
        module_name: Module name (e.g., langchain_anthropic, langgraph.graph, deepagents)
    """
    engine = _get_engine()
    result = engine.query(f"complete documentation for module {module_name}", n_results=10)
    ctx = result["context"]
    return ctx[:_MAX_RESPONSE] if len(ctx) > _MAX_RESPONSE else ctx


@mcp.tool()
def get_examples(topic: str) -> str:
    """Retrieve all official code examples for a topic.

    Args:
        topic: Topic to get examples for (e.g., streaming, tool_calling, agents)
    """
    engine = _get_engine()
    result = engine.query(f"code examples for {topic}", n_results=10)
    ctx = result["context"]
    return ctx[:_MAX_RESPONSE] if len(ctx) > _MAX_RESPONSE else ctx


@mcp.tool()
def check_deprecations(symbol: str) -> str:
    """Check if a symbol is deprecated and get replacement information.

    Args:
        symbol: Symbol name to check (e.g., ConversationChain, LLMChain)
    """
    from library_expert.config import resolve_path
    from library_expert.processor.deprecation_scanner import DeprecationScanner

    config = _get_config()
    data_dir = resolve_path(config, config.settings.data_dir)

    scanner = DeprecationScanner()
    all_deps = []
    for lib_name in config.libraries:
        dep_path = data_dir / lib_name / "deprecations.json"
        all_deps.extend(scanner.load_database(dep_path))

    entry = scanner.check_symbol(symbol, all_deps)
    if entry:
        return (
            f"DEPRECATED: {entry.symbol}\n"
            f"Package: {entry.package}\n"
            f"Since: {entry.since_version}\n"
            f"Removal: {entry.removal_version}\n"
            f"Alternative: {entry.alternative}\n"
            f"Import: {entry.alternative_import}"
        )
    return f"{symbol} is NOT deprecated."


@mcp.tool()
def get_changelog(library: str, from_version: str = "", to_version: str = "") -> str:
    """Get changelog/release notes between versions.

    Args:
        library: Library name (langchain, langgraph, or deepagents)
        from_version: Start version (optional)
        to_version: End version (optional)
    """
    from library_expert.config import resolve_path
    from library_expert.fetcher.github_releases import GitHubReleasesTracker

    config = _get_config()
    data_dir = resolve_path(config, config.settings.data_dir)
    tracker = GitHubReleasesTracker(cache_dir=data_dir)

    entries = tracker.get_changelog(
        library, from_version or None, to_version or None
    )
    if entries:
        lines = []
        for e in entries[:20]:
            lines.append(f"## {e['tag_name']} ({e.get('published_at', '')[:10]})")
            lines.append(e.get("body", "")[:500])
        return "\n\n".join(lines)
    return "No changelog entries found."


@mcp.tool()
def get_status() -> str:
    """Show indexed libraries, installed versions, last update time, and index stats."""
    from library_expert.config import resolve_path

    config = _get_config()
    data_dir = resolve_path(config, config.settings.data_dir)

    lines = []
    for lib_name, lib_config in config.libraries.items():
        meta_path = data_dir / lib_name / "metadata.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            lines.append(
                f"{lib_config.display_name}: "
                f"{meta.get('chunks_count', 0)} chunks, "
                f"{meta.get('examples_count', 0)} examples, "
                f"{meta.get('deprecations_count', 0)} deprecations, "
                f"last updated {meta.get('last_updated', 'never')[:19]}"
            )
        else:
            lines.append(f"{lib_config.display_name}: not initialized")
    return "\n".join(lines)


@mcp.tool()
def trigger_update() -> str:
    """Trigger an incremental update of all library documentation (git pull + re-index)."""
    from library_expert.updater.daily_updater import DailyUpdater

    config = _get_config()
    updater = DailyUpdater(config)
    summary = updater.update_all()
    return json.dumps(summary, indent=2)


@mcp.tool()
def get_full_docs(library: str = "ecosystem", format: str = "md") -> str:
    """Get the complete compiled documentation for a library.

    For markdown format, returns the full content. For PDF, returns the file path.

    Args:
        library: Library name (langchain, langgraph, deepagents) or 'ecosystem' for all combined
        format: File format - 'md' for markdown content, 'pdf' for file path
    """
    from library_expert.config import resolve_path

    config = _get_config()
    output_dir = resolve_path(config, config.settings.output_dir)

    if library == "ecosystem":
        path = output_dir / f"ecosystem_complete.{format}"
    else:
        path = output_dir / library / f"{library}_complete.{format}"

    if path.exists():
        if format == "md":
            return path.read_text(encoding="utf-8", errors="replace")
        return f"PDF available at: {path}"
    return f"File not found: {path}. Run 'library-expert compile' first."


# ── Entry point ────────────────────────────────────────────────────────


def run_server() -> None:
    """Run the MCP server on stdio."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    run_server()
