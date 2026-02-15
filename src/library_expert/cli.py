"""Typer CLI entry point for Library Expert."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Optional

import typer
import os

# Fix Windows console encoding for Rich
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich import print as rprint

from library_expert.config import load_config, resolve_path, AppConfig

app = typer.Typer(
    name="library-expert",
    help="Local documentation agent for the LangChain ecosystem.",
    no_args_is_help=True,
)
console = Console(force_terminal=False, highlight=False)

logger = logging.getLogger(__name__)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s: %(message)s",
)


def _get_config() -> AppConfig:
    """Load config from the current or parent directory."""
    try:
        return load_config()
    except FileNotFoundError:
        console.print(
            "[red]Config not found. Run this from the Library_Expert project root.[/red]"
        )
        raise typer.Exit(1)


# ── init ──────────────────────────────────────────────────────────────

@app.command()
def init(
    library: Optional[str] = typer.Argument(
        None, help="Library to initialize (langchain, langgraph, deepagents). Omit for all."
    ),
) -> None:
    """Clone repos, process docs, build all indexes."""
    config = _get_config()

    libraries = [library] if library else list(config.libraries.keys())

    for lib in libraries:
        if lib not in config.libraries:
            console.print(f"[red]Unknown library: {lib}[/red]")
            raise typer.Exit(1)

    console.print(Panel(f"[bold]Initializing: {', '.join(libraries)}[/bold]"))

    # Phase 1: Clone repos
    from library_expert.fetcher.git_fetcher import GitFetcher
    fetcher = GitFetcher()

    for repo_name, repo_config in config.repos.items():
        repo_path = resolve_path(config, repo_config.local_path)
        console.print(f"  Cloning {repo_name}...")
        try:
            fetcher.clone(repo_config.url, repo_path)
            console.print(f"  [OK] {repo_name}")
        except Exception as e:
            console.print(f"  [FAIL] {repo_name}: {e}")

    # Phase 2: Process each library
    for lib in libraries:
        _process_library(config, lib)

    # Phase 3: Compile output files
    _compile_outputs(config, libraries)

    # Phase 4: Detect versions
    _detect_versions(config, libraries)

    console.print("\n[bold green]Initialization complete![/bold green]")
    console.print("Run [cyan]library-expert status[/cyan] to see index details.")


def _process_library(config: AppConfig, library: str) -> None:
    """Process a single library: parse docs, extract source, build indexes."""
    lib_config = config.libraries[library]
    data_dir = resolve_path(config, config.settings.data_dir)
    lib_data = data_dir / library

    console.print(f"\n[bold]Processing {lib_config.display_name}...[/bold]")

    # --- Parse docs (format-aware) ---
    from library_expert.processor.chunker import Chunker
    from library_expert.processor.example_extractor import ExampleExtractor

    chunker = Chunker(library=library, chunk_type="guide")
    example_extractor = ExampleExtractor(library=library)

    all_chunks = []
    all_examples = []

    doc_format = getattr(lib_config, "doc_format", "mdx")

    if doc_format == "llms_txt":
        # ── llms_txt pipeline (Modal-style): fetch docs from a URL ──
        import httpx
        from library_expert.processor.mdx_parser import MDXParser

        docs_url = getattr(lib_config, "docs_url", "")
        if docs_url:
            console.print(f"  Fetching docs from {docs_url}...")
            try:
                resp = httpx.get(docs_url, timeout=60, follow_redirects=True)
                resp.raise_for_status()
                raw_content = resp.text
            except httpx.HTTPError as e:
                console.print(f"  [red]Failed to fetch docs: {e}[/red]")
                raw_content = ""

            if raw_content:
                parser = MDXParser()
                parsed = parser.parse(raw_content, source_file=docs_url)
                console.print(f"  Fetched {len(raw_content)} chars of documentation")

                # Save the full fetched doc
                guide_output = lib_data / "processed" / "guides" / "llms_full.md"
                guide_output.parent.mkdir(parents=True, exist_ok=True)
                guide_output.write_text(parsed.content, encoding="utf-8")

                # Chunk
                chunks = chunker.chunk(parsed.content, source_file=docs_url)
                all_chunks.extend(chunks)

                # Extract examples from the docs
                examples = example_extractor.extract_from_content(
                    parsed.content, source_file=docs_url
                )
                all_examples.extend(examples)

        # Also scan examples repo if available (e.g., modal-examples)
        for repo_name, repo_config in config.repos.items():
            if library in repo_name and "examples" in repo_name:
                examples_repo = resolve_path(config, repo_config.local_path)
                if examples_repo.exists():
                    console.print(f"  Scanning examples repo: {repo_name}")
                    py_files = list(examples_repo.rglob("*.py"))
                    for py_file in py_files:
                        try:
                            ex = example_extractor.extract_from_file(py_file, topic=py_file.parent.name)
                            all_examples.extend(ex)
                        except Exception:
                            pass
                    console.print(f"  Found {len(py_files)} example scripts")

    else:
        # ── Git-based docs pipeline (MDX or RST) ──
        # Find the docs path -- could be in the shared docs repo or a library-specific source repo
        docs_path = None
        if lib_config.docs_path:
            for repo_name, repo_config in config.repos.items():
                candidate = resolve_path(config, repo_config.local_path) / lib_config.docs_path
                if candidate.exists():
                    docs_path = candidate
                    break
            if docs_path is None:
                docs_path = resolve_path(config, "data/repos/docs") / lib_config.docs_path

        if docs_path and docs_path.exists():
            if doc_format == "rst":
                # RST pipeline (Django-style)
                from library_expert.processor.rst_parser import RSTParser
                parser = RSTParser()
                doc_files = list(docs_path.rglob("*.txt")) + list(docs_path.rglob("*.rst"))
                doc_files = [f for f in doc_files if "/releases/" not in str(f).replace("\\", "/")
                             or "index" in f.name]
            else:
                # MDX pipeline (LangChain-style)
                from library_expert.processor.snippet_resolver import SnippetResolver
                from library_expert.processor.mdx_parser import MDXParser
                snippets_path = resolve_path(config, "data/repos/docs") / lib_config.snippets_path if lib_config.snippets_path else None
                resolver = SnippetResolver(snippets_path) if snippets_path and snippets_path.exists() else None
                parser = MDXParser()
                doc_files = list(docs_path.rglob("*.mdx")) + list(docs_path.rglob("*.md"))

            console.print(f"  Found {len(doc_files)} doc files ({doc_format} format)")

            for doc_file in doc_files:
                try:
                    if doc_format == "mdx" and resolver:
                        content = resolver.resolve_file(doc_file)
                        parsed = parser.parse(content, source_file=str(doc_file))
                    else:
                        parsed = parser.parse_file(doc_file)

                    chunks = chunker.chunk(parsed.content, source_file=str(doc_file))
                    all_chunks.extend(chunks)
                    examples = example_extractor.extract_from_content(
                        parsed.content, source_file=str(doc_file)
                    )
                    all_examples.extend(examples)

                    guide_output = lib_data / "processed" / "guides" / f"{doc_file.stem}.md"
                    guide_output.parent.mkdir(parents=True, exist_ok=True)
                    guide_output.write_text(parsed.content, encoding="utf-8")
                except Exception as e:
                    logger.debug("Failed to parse %s: %s", doc_file, e)

    # --- Parse source code ---
    from library_expert.processor.source_parser import SourceParser
    from library_expert.processor.deprecation_scanner import DeprecationScanner

    source_parser = SourceParser()
    dep_scanner = DeprecationScanner()
    all_deprecations = []

    for source_path_rel in lib_config.source_paths:
        # Find the right source repo
        for repo_name, repo_config in config.repos.items():
            if "source" not in repo_name:
                continue
            repo_path = resolve_path(config, repo_config.local_path)
            full_path = repo_path / source_path_rel

            if full_path.exists():
                console.print(f"  Parsing source: {source_path_rel}")

                # Parse all Python files
                py_files = list(full_path.rglob("*.py"))
                symbols = []
                for py_file in py_files:
                    file_symbols = source_parser.parse_file(py_file)
                    symbols.extend(file_symbols)

                if symbols:
                    # Save API reference
                    api_md = source_parser.symbols_to_markdown(symbols)
                    module_name = source_path_rel.replace("/", "_").replace("\\", "_")
                    api_output = lib_data / "processed" / "api_reference" / f"{module_name}.md"
                    api_output.parent.mkdir(parents=True, exist_ok=True)
                    api_output.write_text(api_md, encoding="utf-8")

                    # Create chunks from API reference
                    api_chunker = Chunker(library=library, chunk_type="api_ref")
                    api_chunks = api_chunker.chunk(
                        api_md, source_file=str(full_path), module=module_name
                    )
                    all_chunks.extend(api_chunks)

                # Scan deprecations (format-aware)
                if doc_format == "rst":
                    # Django-style: warnings.warn("...", RemovedInDjangoXYWarning)
                    deps = dep_scanner.scan_directory_django(full_path, package_name=library)
                else:
                    # LangChain-style: @deprecated decorators
                    deps = dep_scanner.scan_directory(full_path, package_name=library)
                all_deprecations.extend(deps)
                break

    # Save deprecations
    dep_scanner.save_database(all_deprecations, lib_data / "deprecations.json")

    # Save examples
    example_extractor.save_examples(all_examples, lib_data / "processed" / "examples")

    # --- Build indexes ---
    from library_expert.indexer.vector_store import VectorStore
    from library_expert.indexer.keyword_index import KeywordIndex
    from library_expert.indexer.cross_reference import CrossReferenceGraph

    console.print(f"  Building indexes ({len(all_chunks)} chunks)...")

    # Vector store
    vector_store = VectorStore(
        persist_dir=resolve_path(config, config.settings.vectordb_dir),
        embedding_model=config.settings.embedding_model,
    )
    if all_chunks:
        vector_store.add_chunks(all_chunks)

    # Keyword index
    kw_index = KeywordIndex(
        db_path=resolve_path(config, config.settings.keyword_index_dir)
    )
    for chunk in all_chunks:
        kw_index.index_chunk(chunk)
        kw_index.store_file_content(chunk.source_file, chunk.library, chunk.content)

    # Cross-reference graph
    xref = CrossReferenceGraph()
    for chunk in all_chunks:
        xref.build_from_content(chunk.content, source_topic=chunk.topic)
    xref.save(lib_data / "cross_references.json")

    # Save metadata
    meta = {
        "library": library,
        "last_updated": __import__("datetime").datetime.now().isoformat(),
        "chunks_count": len(all_chunks),
        "examples_count": len(all_examples),
        "deprecations_count": len(all_deprecations),
    }
    (lib_data / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    console.print(
        f"  [green]Done:[/green] {len(all_chunks)} chunks, "
        f"{len(all_examples)} examples, {len(all_deprecations)} deprecations"
    )


def _compile_outputs(config: AppConfig, libraries: list[str]) -> None:
    """Compile output files for libraries."""
    from library_expert.compiler.doc_compiler import DocCompiler
    from library_expert.compiler.pdf_generator import PDFGenerator

    data_dir = resolve_path(config, config.settings.data_dir)
    output_dir = resolve_path(config, config.settings.output_dir)

    compiler = DocCompiler(data_dir, output_dir)

    console.print("\n[bold]Compiling output files...[/bold]")

    for lib in libraries:
        results = compiler.compile_library(lib)
        for output_type, path in results.items():
            console.print(f"  [green]{lib}/{output_type}[/green]: {path.name}")

    # Ecosystem file
    if len(libraries) > 1:
        eco = compiler.compile_ecosystem(libraries)
        console.print(f"  [green]ecosystem[/green]: {eco.name}")

    # PDF generation (optional)
    try:
        pdf_gen = PDFGenerator()
        pdfs = pdf_gen.generate_all(output_dir)
        if pdfs:
            console.print(f"  Generated {len(pdfs)} PDF files")
    except Exception as e:
        console.print(f"  [yellow]PDF generation skipped: {e}[/yellow]")


def _detect_versions(config: AppConfig, libraries: list[str]) -> None:
    """Detect installed package versions."""
    from library_expert.version.manager import VersionManager

    console.print("\n[bold]Detecting installed versions...[/bold]")

    for lib in libraries:
        lib_config = config.libraries[lib]
        data_dir = resolve_path(config, config.settings.data_dir) / lib
        vm = VersionManager(metadata_dir=data_dir)
        vm.detect_installed(lib_config.pypi_packages)
        vm.save(lib)
        console.print(f"  {lib_config.display_name}:")
        console.print(vm.format_status())


# ── update ────────────────────────────────────────────────────────────

@app.command()
def update(
    library: Optional[str] = typer.Argument(None, help="Library to update. Omit for all."),
) -> None:
    """Smart incremental update: pull repos, re-index changes."""
    config = _get_config()

    from library_expert.updater.daily_updater import DailyUpdater

    updater = DailyUpdater(config)

    if library:
        summary = updater.update_library(library)
    else:
        summary = updater.update_all()

    # Re-process changed libraries
    libraries = [library] if library else list(config.libraries.keys())
    has_changes = any(
        s.get("changed", 0) + s.get("new", 0) + s.get("deleted", 0) > 0
        for s in summary.values()
    )

    if has_changes:
        console.print("\n[bold]Re-processing changed files...[/bold]")
        for lib in libraries:
            _process_library(config, lib)
        _compile_outputs(config, libraries)
    else:
        console.print("\n[dim]No changes detected, indexes are up to date.[/dim]")


# ── query ─────────────────────────────────────────────────────────────

@app.command()
def query(
    query_text: str = typer.Argument(..., help="Your question about the library."),
    lib: Optional[str] = typer.Option(None, "--lib", "-l", help="Target library."),
    n_results: int = typer.Option(20, "--results", "-n", help="Number of results."),
) -> None:
    """Search documentation with full context assembly."""
    config = _get_config()

    from library_expert.indexer.vector_store import VectorStore
    from library_expert.indexer.keyword_index import KeywordIndex
    from library_expert.indexer.cross_reference import CrossReferenceGraph
    from library_expert.processor.deprecation_scanner import DeprecationScanner
    from library_expert.version.manager import VersionManager
    from library_expert.query.engine import QueryEngine

    vector_store = VectorStore(
        persist_dir=resolve_path(config, config.settings.vectordb_dir),
        embedding_model=config.settings.embedding_model,
    )
    kw_index = KeywordIndex(
        db_path=resolve_path(config, config.settings.keyword_index_dir)
    )

    # Load cross-references (merge all libraries)
    xref = CrossReferenceGraph()
    data_dir = resolve_path(config, config.settings.data_dir)
    for lib_name in config.libraries:
        xref_path = data_dir / lib_name / "cross_references.json"
        xref.load(xref_path)

    # Load deprecations
    dep_scanner = DeprecationScanner()
    all_deps = []
    for lib_name in config.libraries:
        dep_path = data_dir / lib_name / "deprecations.json"
        all_deps.extend(dep_scanner.load_database(dep_path))

    engine = QueryEngine(
        vector_store=vector_store,
        keyword_index=kw_index,
        cross_ref_graph=xref,
        deprecation_entries=all_deps,
        context_token_threshold=config.settings.context_token_threshold,
        cross_ref_depth=config.settings.cross_ref_depth,
    )

    result = engine.query(query_text, library=lib, n_results=n_results)

    # Display results
    classified = result["classified_query"]
    console.print(
        Panel(
            f"Query type: [cyan]{classified.query_type.value}[/cyan]\n"
            f"Target library: [cyan]{classified.target_library or 'all'}[/cyan]\n"
            f"Symbols: [cyan]{', '.join(classified.extracted_symbols) or 'none'}[/cyan]\n"
            f"Results: [cyan]{len(result['results'])}[/cyan]",
            title="Query Analysis",
        )
    )

    if result["deprecation_warnings"]:
        console.print("\n[bold red]Deprecation Warnings:[/bold red]")
        for w in result["deprecation_warnings"]:
            console.print(f"  [red]⚠ {w}[/red]")

    if result["version_warnings"]:
        console.print("\n[bold yellow]Version Warnings:[/bold yellow]")
        for w in result["version_warnings"]:
            console.print(f"  [yellow]⚠ {w}[/yellow]")

    console.print("\n[bold]Context:[/bold]")
    console.print(result["context"][:3000])
    if len(result["context"]) > 3000:
        console.print(
            f"\n[dim]... ({len(result['context'])} chars total, "
            f"~{len(result['context']) // 4} tokens)[/dim]"
        )


# ── status ────────────────────────────────────────────────────────────

@app.command()
def status() -> None:
    """Show index status, versions, and last update times."""
    config = _get_config()
    data_dir = resolve_path(config, config.settings.data_dir)

    table = Table(title="Library Expert Status")
    table.add_column("Library", style="cyan")
    table.add_column("Chunks", justify="right")
    table.add_column("Examples", justify="right")
    table.add_column("Deprecations", justify="right")
    table.add_column("Last Updated")

    for lib_name, lib_config in config.libraries.items():
        meta_path = data_dir / lib_name / "metadata.json"
        if meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            table.add_row(
                lib_config.display_name,
                str(meta.get("chunks_count", 0)),
                str(meta.get("examples_count", 0)),
                str(meta.get("deprecations_count", 0)),
                meta.get("last_updated", "never")[:19],
            )
        else:
            table.add_row(lib_config.display_name, "—", "—", "—", "[red]not initialized[/red]")

    console.print(table)

    # Vector store stats
    try:
        from library_expert.indexer.vector_store import VectorStore
        vs = VectorStore(
            persist_dir=resolve_path(config, config.settings.vectordb_dir),
            embedding_model=config.settings.embedding_model,
        )
        console.print(f"\nVector store: [cyan]{vs.count}[/cyan] total chunks")
    except Exception:
        pass

    # Keyword index stats
    try:
        from library_expert.indexer.keyword_index import KeywordIndex
        ki = KeywordIndex(
            db_path=resolve_path(config, config.settings.keyword_index_dir)
        )
        console.print(f"Keyword index: [cyan]{ki.count}[/cyan] symbols")
    except Exception:
        pass


# ── serve ─────────────────────────────────────────────────────────────

@app.command()
def serve() -> None:
    """Start the MCP server for Cursor integration."""
    console.print("[bold]Starting MCP server...[/bold]")
    from library_expert.mcp_server import run_server
    run_server()


# ── check-deprecations ───────────────────────────────────────────────

@app.command("check-deprecations")
def check_deprecations(
    symbol: Optional[str] = typer.Argument(None, help="Symbol to check."),
) -> None:
    """Check if symbols are deprecated across all libraries."""
    config = _get_config()
    data_dir = resolve_path(config, config.settings.data_dir)

    from library_expert.processor.deprecation_scanner import DeprecationScanner
    scanner = DeprecationScanner()

    all_deps = []
    for lib_name in config.libraries:
        dep_path = data_dir / lib_name / "deprecations.json"
        all_deps.extend(scanner.load_database(dep_path))

    if symbol:
        entry = scanner.check_symbol(symbol, all_deps)
        if entry:
            console.print(f"[red]DEPRECATED: {entry.symbol}[/red]")
            console.print(f"  Package: {entry.package}")
            console.print(f"  Since: {entry.since_version}")
            console.print(f"  Removal: {entry.removal_version}")
            if entry.alternative:
                console.print(f"  Use instead: [green]{entry.alternative}[/green]")
        else:
            console.print(f"[green]{symbol} is not deprecated[/green]")
    else:
        # Show all deprecations
        table = Table(title=f"All Deprecated Symbols ({len(all_deps)})")
        table.add_column("Symbol", style="red")
        table.add_column("Package")
        table.add_column("Since")
        table.add_column("Removal")
        table.add_column("Alternative", style="green")

        for d in all_deps[:50]:
            table.add_row(
                d.symbol, d.package, d.since_version,
                d.removal_version, d.alternative,
            )

        console.print(table)
        if len(all_deps) > 50:
            console.print(f"[dim]... and {len(all_deps) - 50} more[/dim]")


# ── changelog ─────────────────────────────────────────────────────────

@app.command()
def changelog(
    library: str = typer.Argument(..., help="Library name."),
    from_version: Optional[str] = typer.Argument(None, help="From version."),
    to_version: Optional[str] = typer.Argument(None, help="To version."),
) -> None:
    """Show changelog between versions."""
    config = _get_config()
    data_dir = resolve_path(config, config.settings.data_dir)

    from library_expert.fetcher.github_releases import GitHubReleasesTracker
    tracker = GitHubReleasesTracker(cache_dir=data_dir)

    entries = tracker.get_changelog(library, from_version, to_version)
    if not entries:
        console.print("[yellow]No changelog entries found.[/yellow]")
        return

    for entry in entries[:20]:
        console.print(f"\n[bold cyan]{entry['tag_name']}[/bold cyan] - {entry.get('published_at', '')[:10]}")
        body = entry.get("body", "")
        if body:
            console.print(body[:500])
            if len(body) > 500:
                console.print("[dim]...[/dim]")


# ── compile ───────────────────────────────────────────────────────────

@app.command()
def compile(
    lib: Optional[str] = typer.Option(None, "--lib", "-l", help="Library to compile."),
    format: Optional[str] = typer.Option(None, "--format", "-f", help="Output format: md, pdf."),
    type: Optional[str] = typer.Option(None, "--type", "-t", help="Output type: complete, api-ref, examples."),
    ecosystem: bool = typer.Option(False, "--ecosystem", "-e", help="Compile combined ecosystem file."),
) -> None:
    """Regenerate output files (markdown + PDF)."""
    config = _get_config()
    libraries = [lib] if lib else list(config.libraries.keys())

    _compile_outputs(config, libraries)

    if ecosystem:
        from library_expert.compiler.doc_compiler import DocCompiler
        data_dir = resolve_path(config, config.settings.data_dir)
        output_dir = resolve_path(config, config.settings.output_dir)
        compiler = DocCompiler(data_dir, output_dir)
        compiler.compile_ecosystem(list(config.libraries.keys()))

    console.print("[green]Compilation complete![/green]")


# ── schedule ──────────────────────────────────────────────────────────

@app.command()
def schedule(
    remove: bool = typer.Option(False, "--remove", help="Remove scheduled task."),
) -> None:
    """Set up Windows Task Scheduler for daily auto-updates."""
    config = _get_config()

    from library_expert.updater.scheduler import Scheduler
    scheduler = Scheduler()

    if remove:
        scheduler.remove()
    else:
        scheduler.setup(
            update_time=config.settings.daily_update_time,
            project_root=config.root_dir,
        )


if __name__ == "__main__":
    app()
