"""Abstract base class for documentation fetchers."""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class FetchResult:
    """Result of a fetch/pull operation."""

    repo_name: str
    local_path: Path
    changed_files: list[str] = field(default_factory=list)
    new_files: list[str] = field(default_factory=list)
    deleted_files: list[str] = field(default_factory=list)
    is_fresh_clone: bool = False
    commit_before: str | None = None
    commit_after: str | None = None


class BaseFetcher(abc.ABC):
    """Abstract base for fetching library documentation and source code."""

    @abc.abstractmethod
    def clone(self, url: str, dest: Path) -> FetchResult:
        """Clone a repository to the destination path."""

    @abc.abstractmethod
    def pull(self, repo_path: Path) -> FetchResult:
        """Pull latest changes and return diff information."""

    @abc.abstractmethod
    def get_changed_files(self, repo_path: Path, since_commit: str) -> FetchResult:
        """Get list of changed files since a given commit."""
