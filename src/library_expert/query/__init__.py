"""Query pipeline: classification, retrieval, context assembly."""

__all__ = ["QueryClassifier", "QueryEngine", "ContextBuilder"]


def __getattr__(name: str):
    if name == "QueryClassifier":
        from library_expert.query.classifier import QueryClassifier
        return QueryClassifier
    if name == "QueryEngine":
        from library_expert.query.engine import QueryEngine
        return QueryEngine
    if name == "ContextBuilder":
        from library_expert.query.context_builder import ContextBuilder
        return ContextBuilder
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
