"""GitHub Releases API tracker for changelog and version monitoring."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class ReleaseInfo:
    """Represents a single GitHub release."""

    def __init__(
        self,
        tag_name: str,
        name: str,
        body: str,
        published_at: str,
        html_url: str,
    ):
        self.tag_name = tag_name
        self.name = name
        self.body = body
        self.published_at = published_at
        self.html_url = html_url

    def to_dict(self) -> dict[str, str]:
        return {
            "tag_name": self.tag_name,
            "name": self.name,
            "body": self.body,
            "published_at": self.published_at,
            "html_url": self.html_url,
        }


class GitHubReleasesTracker:
    """Tracks GitHub releases for changelog and version information."""

    def __init__(self, cache_dir: Path):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def fetch_releases(
        self, api_url: str, since: str | None = None, limit: int = 30
    ) -> list[ReleaseInfo]:
        """Fetch releases from GitHub API.

        Args:
            api_url: GitHub releases API endpoint.
            since: ISO date string; only return releases after this date.
            limit: Maximum number of releases to fetch.
        """
        releases: list[ReleaseInfo] = []

        try:
            with httpx.Client(timeout=30) as client:
                resp = client.get(
                    api_url,
                    params={"per_page": limit},
                    headers={"Accept": "application/vnd.github.v3+json"},
                )
                resp.raise_for_status()
                data: list[dict[str, Any]] = resp.json()
        except httpx.HTTPError as e:
            logger.warning("Failed to fetch releases from %s: %s", api_url, e)
            return []

        for item in data:
            published = item.get("published_at", "")
            if since and published and published <= since:
                continue

            releases.append(
                ReleaseInfo(
                    tag_name=item.get("tag_name", ""),
                    name=item.get("name", ""),
                    body=item.get("body", "") or "",
                    published_at=published,
                    html_url=item.get("html_url", ""),
                )
            )

        return releases

    def save_releases(self, library_name: str, releases: list[ReleaseInfo]) -> Path:
        """Save fetched releases to local cache."""
        cache_file = self.cache_dir / f"{library_name}_releases.json"

        existing: list[dict[str, str]] = []
        if cache_file.exists():
            existing = json.loads(cache_file.read_text(encoding="utf-8"))

        existing_tags = {r["tag_name"] for r in existing}
        for rel in releases:
            if rel.tag_name not in existing_tags:
                existing.append(rel.to_dict())

        # Sort by published_at descending
        existing.sort(key=lambda r: r.get("published_at", ""), reverse=True)
        cache_file.write_text(json.dumps(existing, indent=2), encoding="utf-8")

        return cache_file

    def get_changelog(
        self,
        library_name: str,
        from_version: str | None = None,
        to_version: str | None = None,
    ) -> list[dict[str, str]]:
        """Get changelog entries between two versions."""
        cache_file = self.cache_dir / f"{library_name}_releases.json"
        if not cache_file.exists():
            return []

        releases = json.loads(cache_file.read_text(encoding="utf-8"))

        if from_version or to_version:
            filtered = []
            for r in releases:
                tag = r["tag_name"]
                if from_version and from_version in tag:
                    filtered.append(r)
                elif to_version and to_version in tag:
                    filtered.append(r)
                elif from_version and to_version:
                    # Include releases between the two versions
                    filtered.append(r)
            return filtered

        return releases
