"""Query classifier: routes queries to appropriate doc types."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class QueryType(Enum):
    HOWTO = "howto"           # "How do I use streaming?"
    API_REF = "api_ref"       # "What params does ChatAnthropic accept?"
    EXAMPLE = "example"       # "Show me an example of..."
    MIGRATION = "migration"   # "How to migrate from v0.3 to v1.0?"
    CONCEPT = "concept"       # "What is a Runnable?"
    TROUBLESHOOT = "troubleshoot"  # "Why does X fail?"
    GENERAL = "general"       # Catch-all


@dataclass
class ClassifiedQuery:
    """Result of query classification."""

    original_query: str
    query_type: QueryType
    extracted_symbols: list[str] = field(default_factory=list)
    target_library: str | None = None
    confidence: float = 0.5


# Patterns for classification
_HOWTO_PATTERNS = [
    r"how\s+(do|to|can)\s+",
    r"how\s+should",
    r"what.s\s+the\s+best\s+way",
    r"implement",
    r"create\s+a",
    r"build\s+a",
    r"set\s*up",
    r"configure",
    r"use\s+\w+\s+with",
]

_API_PATTERNS = [
    r"what\s+(params|parameters|arguments|args)",
    r"signature\s+of",
    r"type\s+hints?\s+for",
    r"accept[s]?\s+what",
    r"return\s+type",
    r"constructor",
    r"class\s+\w+",
    r"method[s]?\s+of",
    r"api\s+ref",
]

_EXAMPLE_PATTERNS = [
    r"show\s+(me\s+)?an?\s+example",
    r"example\s+of",
    r"sample\s+code",
    r"code\s+for",
    r"demo",
    r"snippet",
]

_MIGRATION_PATTERNS = [
    r"migrat",
    r"upgrad",
    r"from\s+v?\d+.*to\s+v?\d+",
    r"breaking\s+change",
    r"deprecat",
    r"changelog",
    r"what.s\s+new",
]

_CONCEPT_PATTERNS = [
    r"what\s+is\s+a?\s*",
    r"explain\s+",
    r"difference\s+between",
    r"concept\s+of",
    r"overview\s+of",
]

_TROUBLESHOOT_PATTERNS = [
    r"error",
    r"fail",
    r"doesn.t\s+work",
    r"not\s+working",
    r"issue\s+with",
    r"bug",
    r"fix",
    r"debug",
]

# Known symbol patterns (CamelCase, module paths)
_SYMBOL_RE = re.compile(
    r"\b(?:Chat\w+|Langchain\w*|StateGraph|MessageState|"
    r"Runnable\w*|BaseChatModel|create_\w+|invoke|ainvoke|"
    r"astream|stream|bind_tools|with_structured_output|"
    r"langchain_\w+|langgraph\.\w+|deepagents?\.\w+)\b",
    re.IGNORECASE,
)

# Library indicators
_LIBRARY_INDICATORS = {
    "langchain": ["langchain", "chatmodel", "runnable", "chain", "lcel", "prompt"],
    "langgraph": ["langgraph", "stategraph", "messagestate", "pregel", "graph", "node", "edge", "checkpoint"],
    "deepagents": ["deepagent", "deep_agent", "create_deep_agent", "subagent", "write_todos"],
}


class QueryClassifier:
    """Classify queries to route to appropriate retrieval strategy."""

    def classify(self, query: str, target_library: str | None = None) -> ClassifiedQuery:
        """Classify a query into a type and extract relevant symbols."""
        q_lower = query.lower()

        # Detect query type
        query_type = self._detect_type(q_lower)

        # Extract symbols
        symbols = self._extract_symbols(query)

        # Detect target library
        library = target_library or self._detect_library(q_lower, symbols)

        # Confidence based on pattern match strength
        confidence = 0.8 if query_type != QueryType.GENERAL else 0.4

        return ClassifiedQuery(
            original_query=query,
            query_type=query_type,
            extracted_symbols=symbols,
            target_library=library,
            confidence=confidence,
        )

    def _detect_type(self, query: str) -> QueryType:
        """Detect query type from patterns."""
        scores: dict[QueryType, int] = {t: 0 for t in QueryType}

        for pattern in _HOWTO_PATTERNS:
            if re.search(pattern, query, re.IGNORECASE):
                scores[QueryType.HOWTO] += 1

        for pattern in _API_PATTERNS:
            if re.search(pattern, query, re.IGNORECASE):
                scores[QueryType.API_REF] += 1

        for pattern in _EXAMPLE_PATTERNS:
            if re.search(pattern, query, re.IGNORECASE):
                scores[QueryType.EXAMPLE] += 1

        for pattern in _MIGRATION_PATTERNS:
            if re.search(pattern, query, re.IGNORECASE):
                scores[QueryType.MIGRATION] += 1

        for pattern in _CONCEPT_PATTERNS:
            if re.search(pattern, query, re.IGNORECASE):
                scores[QueryType.CONCEPT] += 1

        for pattern in _TROUBLESHOOT_PATTERNS:
            if re.search(pattern, query, re.IGNORECASE):
                scores[QueryType.TROUBLESHOOT] += 1

        best = max(scores, key=lambda t: scores[t])
        return best if scores[best] > 0 else QueryType.GENERAL

    def _extract_symbols(self, query: str) -> list[str]:
        """Extract symbol names from the query."""
        matches = _SYMBOL_RE.findall(query)
        # Also extract backtick-quoted terms
        backtick = re.findall(r"`(\w+)`", query)
        # And CamelCase words
        camel = re.findall(r"\b([A-Z][a-z]+(?:[A-Z][a-z]+)+)\b", query)

        all_symbols = list(dict.fromkeys(matches + backtick + camel))
        return all_symbols

    def _detect_library(self, query: str, symbols: list[str]) -> str | None:
        """Detect which library the query is about."""
        scores: dict[str, int] = {"langchain": 0, "langgraph": 0, "deepagents": 0}

        combined = query + " " + " ".join(s.lower() for s in symbols)

        for lib, indicators in _LIBRARY_INDICATORS.items():
            for indicator in indicators:
                if indicator in combined:
                    scores[lib] += 1

        best = max(scores, key=lambda k: scores[k])
        return best if scores[best] > 0 else None
