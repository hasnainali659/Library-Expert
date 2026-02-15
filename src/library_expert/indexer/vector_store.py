"""ChromaDB vector store for semantic search across documentation."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from library_expert.processor.chunker import Chunk

logger = logging.getLogger(__name__)

# Lazy-loaded embedding function
_embedding_fn = None


def _get_embedding_fn(model_name: str = "all-MiniLM-L6-v2"):
    """Lazy-load sentence-transformers embedding function."""
    global _embedding_fn
    if _embedding_fn is None:
        from chromadb.utils.embedding_functions import SentenceTransformerEmbeddingFunction
        _embedding_fn = SentenceTransformerEmbeddingFunction(model_name=model_name)
    return _embedding_fn


class VectorStore:
    """ChromaDB-backed vector store for semantic doc search."""

    COLLECTION_NAME = "library_expert_docs"

    def __init__(self, persist_dir: Path, embedding_model: str = "all-MiniLM-L6-v2"):
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.embedding_model = embedding_model

        self._client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            embedding_function=_get_embedding_fn(embedding_model),
            metadata={"hnsw:space": "cosine"},
        )

    @property
    def count(self) -> int:
        return self._collection.count()

    def add_chunks(self, chunks: list[Chunk]) -> int:
        """Add document chunks to the vector store."""
        if not chunks:
            return 0

        # Deduplicate by chunk_id
        seen: set[str] = set()
        deduped: list[Chunk] = []
        for c in chunks:
            if c.chunk_id not in seen:
                seen.add(c.chunk_id)
                deduped.append(c)
        chunks = deduped

        ids = [c.chunk_id for c in chunks]
        documents = [c.content for c in chunks]
        metadatas = [
            {
                "library": c.library,
                "module": c.module,
                "topic": c.topic,
                "title": c.title,
                "chunk_type": c.chunk_type,
                "source_file": c.source_file,
            }
            for c in chunks
        ]

        # Upsert in batches (ChromaDB has batch limits)
        batch_size = 100
        added = 0
        for i in range(0, len(ids), batch_size):
            batch_ids = ids[i : i + batch_size]
            batch_docs = documents[i : i + batch_size]
            batch_meta = metadatas[i : i + batch_size]
            self._collection.upsert(
                ids=batch_ids,
                documents=batch_docs,
                metadatas=batch_meta,
            )
            added += len(batch_ids)

        logger.info("Added/updated %d chunks in vector store", added)
        return added

    def search(
        self,
        query: str,
        n_results: int = 20,
        library: str | None = None,
        module: str | None = None,
        chunk_type: str | None = None,
    ) -> list[dict[str, Any]]:
        """Semantic search across indexed documents.

        Returns list of dicts with keys: id, content, metadata, distance.
        """
        where_filter: dict[str, Any] | None = None
        conditions: list[dict[str, Any]] = []

        if library:
            conditions.append({"library": library})
        if module:
            conditions.append({"module": module})
        if chunk_type:
            conditions.append({"chunk_type": chunk_type})

        if len(conditions) == 1:
            where_filter = conditions[0]
        elif len(conditions) > 1:
            where_filter = {"$and": conditions}

        try:
            results = self._collection.query(
                query_texts=[query],
                n_results=min(n_results, self._collection.count() or 1),
                where=where_filter,
                include=["documents", "metadatas", "distances"],
            )
        except Exception as e:
            logger.error("Vector search failed: %s", e)
            return []

        items: list[dict[str, Any]] = []
        if results and results["ids"]:
            for i, doc_id in enumerate(results["ids"][0]):
                items.append({
                    "id": doc_id,
                    "content": results["documents"][0][i] if results["documents"] else "",
                    "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                    "distance": results["distances"][0][i] if results["distances"] else 1.0,
                })

        return items

    def delete_by_source(self, source_file: str) -> None:
        """Delete all chunks from a specific source file."""
        try:
            self._collection.delete(where={"source_file": source_file})
        except Exception as e:
            logger.warning("Could not delete by source %s: %s", source_file, e)

    def delete_by_library(self, library: str) -> None:
        """Delete all chunks for a specific library."""
        try:
            self._collection.delete(where={"library": library})
        except Exception as e:
            logger.warning("Could not delete library %s: %s", library, e)

    def clear(self) -> None:
        """Clear the entire collection."""
        self._client.delete_collection(self.COLLECTION_NAME)
        self._collection = self._client.get_or_create_collection(
            name=self.COLLECTION_NAME,
            embedding_function=_get_embedding_fn(self.embedding_model),
            metadata={"hnsw:space": "cosine"},
        )
