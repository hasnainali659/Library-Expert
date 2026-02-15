"""Cross-reference graph: topic dependency tracking from doc links."""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from pathlib import Path

logger = logging.getLogger(__name__)

# Match markdown links: [text](path)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")


class CrossReferenceGraph:
    """Directed graph of topic cross-references for context expansion."""

    def __init__(self):
        self._graph: dict[str, set[str]] = defaultdict(set)

    def add_edge(self, from_topic: str, to_topic: str) -> None:
        """Add a directed edge from one topic to another."""
        from_norm = self._normalize(from_topic)
        to_norm = self._normalize(to_topic)
        if from_norm != to_norm:
            self._graph[from_norm].add(to_norm)

    def build_from_content(self, content: str, source_topic: str) -> None:
        """Extract cross-references from markdown links."""
        source_norm = self._normalize(source_topic)

        for match in _MD_LINK_RE.finditer(content):
            link_text = match.group(1)
            link_path = match.group(2)

            # Skip external links and anchors
            if link_path.startswith("http") or link_path.startswith("#"):
                continue

            # Extract topic from the link path
            target = self._path_to_topic(link_path)
            if target:
                self._graph[source_norm].add(target)

    def get_related(self, topic: str, depth: int = 1) -> set[str]:
        """Get related topics up to a given depth (BFS)."""
        topic_norm = self._normalize(topic)
        visited: set[str] = set()
        current_level: set[str] = {topic_norm}

        for _ in range(depth):
            next_level: set[str] = set()
            for t in current_level:
                if t in visited:
                    continue
                visited.add(t)
                next_level.update(self._graph.get(t, set()))
            current_level = next_level - visited

        visited.discard(topic_norm)
        return visited

    def save(self, path: Path) -> None:
        """Save graph to JSON."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        serializable = {k: sorted(v) for k, v in self._graph.items()}
        path.write_text(json.dumps(serializable, indent=2), encoding="utf-8")

    def load(self, path: Path) -> None:
        """Load graph from JSON."""
        path = Path(path)
        if not path.exists():
            return
        data = json.loads(path.read_text(encoding="utf-8"))
        self._graph = defaultdict(set)
        for k, v in data.items():
            self._graph[k] = set(v)

    def _normalize(self, topic: str) -> str:
        """Normalize a topic name for consistent lookup."""
        return re.sub(r"[^a-z0-9]+", "_", topic.lower()).strip("_")

    def _path_to_topic(self, link_path: str) -> str | None:
        """Convert a doc link path to a topic name."""
        # Remove anchors and query strings
        path = link_path.split("#")[0].split("?")[0]
        # Remove file extension
        path = re.sub(r"\.\w+$", "", path)
        # Get the last path component
        parts = [p for p in path.split("/") if p and p != ".."]
        if parts:
            return self._normalize(parts[-1])
        return None

    @property
    def edge_count(self) -> int:
        return sum(len(v) for v in self._graph.values())

    @property
    def node_count(self) -> int:
        all_nodes: set[str] = set(self._graph.keys())
        for v in self._graph.values():
            all_nodes.update(v)
        return len(all_nodes)
