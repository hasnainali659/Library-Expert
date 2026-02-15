"""Document and source code processing pipeline."""

__all__ = [
    "SnippetResolver",
    "MDXParser",
    "Chunker",
    "SourceParser",
    "DeprecationScanner",
    "ExampleExtractor",
]


def __getattr__(name: str):
    _map = {
        "SnippetResolver": "library_expert.processor.snippet_resolver",
        "MDXParser": "library_expert.processor.mdx_parser",
        "Chunker": "library_expert.processor.chunker",
        "SourceParser": "library_expert.processor.source_parser",
        "DeprecationScanner": "library_expert.processor.deprecation_scanner",
        "ExampleExtractor": "library_expert.processor.example_extractor",
    }
    if name in _map:
        import importlib
        mod = importlib.import_module(_map[name])
        return getattr(mod, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
