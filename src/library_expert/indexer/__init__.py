"""Indexing: vector store, keyword index, cross-references."""

__all__ = ["VectorStore", "KeywordIndex", "CrossReferenceGraph"]


def __getattr__(name: str):
    if name == "VectorStore":
        from library_expert.indexer.vector_store import VectorStore
        return VectorStore
    if name == "KeywordIndex":
        from library_expert.indexer.keyword_index import KeywordIndex
        return KeywordIndex
    if name == "CrossReferenceGraph":
        from library_expert.indexer.cross_reference import CrossReferenceGraph
        return CrossReferenceGraph
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
