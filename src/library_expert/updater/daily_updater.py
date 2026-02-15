"""Daily update pipeline: pull repos, detect changes, re-index incrementally."""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from rich.console import Console

from library_expert.config import AppConfig, resolve_path
from library_expert.fetcher.git_fetcher import GitFetcher
from library_expert.fetcher.github_releases import GitHubReleasesTracker

logger = logging.getLogger(__name__)
console = Console()


class DailyUpdater:
    """Orchestrates the daily update pipeline for all libraries."""

    def __init__(self, config: AppConfig):
        self.config = config
        self.fetcher = GitFetcher()
        self.releases_tracker = GitHubReleasesTracker(
            cache_dir=resolve_path(config, config.settings.data_dir)
        )

    def update_all(self) -> dict[str, dict]:
        """Update all configured repositories and libraries.

        Returns summary of changes per repo.
        """
        summary: dict[str, dict] = {}

        console.print("\n[bold]Updating all repositories...[/bold]\n")

        # Pull each repo
        for repo_name, repo_config in self.config.repos.items():
            repo_path = resolve_path(self.config, repo_config.local_path)

            if not repo_path.exists():
                console.print(f"  [yellow]Skipping {repo_name}: not initialized[/yellow]")
                continue

            console.print(f"  Pulling [cyan]{repo_name}[/cyan]...")
            result = self.fetcher.pull(repo_path)

            changes = {
                "changed": len(result.changed_files),
                "new": len(result.new_files),
                "deleted": len(result.deleted_files),
                "commit_before": result.commit_before,
                "commit_after": result.commit_after,
            }
            summary[repo_name] = changes

            total = changes["changed"] + changes["new"] + changes["deleted"]
            if total > 0:
                console.print(
                    f"    [green]{changes['new']} new, "
                    f"{changes['changed']} changed, "
                    f"{changes['deleted']} deleted[/green]"
                )
            else:
                console.print("    [dim]No changes[/dim]")

        # Check GitHub releases
        console.print("\n[bold]Checking GitHub releases...[/bold]\n")
        for lib_name, lib_config in self.config.libraries.items():
            self._check_releases(lib_name, lib_config.releases_api)

        # Update metadata
        self._update_metadata(summary)

        return summary

    def update_library(self, library: str) -> dict[str, dict]:
        """Update a specific library only."""
        lib_config = self.config.libraries.get(library)
        if not lib_config:
            console.print(f"[red]Unknown library: {library}[/red]")
            return {}

        summary: dict[str, dict] = {}

        # Find which repos this library uses
        for repo_name, repo_config in self.config.repos.items():
            repo_path = resolve_path(self.config, repo_config.local_path)
            if not repo_path.exists():
                continue

            # Check if this repo is relevant to the library
            if library in repo_name or repo_name == "docs":
                console.print(f"  Pulling [cyan]{repo_name}[/cyan]...")
                result = self.fetcher.pull(repo_path)
                summary[repo_name] = {
                    "changed": len(result.changed_files),
                    "new": len(result.new_files),
                    "deleted": len(result.deleted_files),
                }

        self._check_releases(library, lib_config.releases_api)
        self._update_metadata(summary)
        return summary

    def _check_releases(self, library: str, api_url: str) -> None:
        """Check for new GitHub releases."""
        releases = self.releases_tracker.fetch_releases(api_url, limit=10)
        if releases:
            self.releases_tracker.save_releases(library, releases)
            console.print(
                f"  [cyan]{library}[/cyan]: {len(releases)} recent releases tracked"
            )

    def _update_metadata(self, summary: dict[str, dict]) -> None:
        """Update the metadata file with update results."""
        for lib_name in self.config.libraries:
            meta_path = (
                resolve_path(self.config, self.config.settings.data_dir)
                / lib_name
                / "metadata.json"
            )
            meta_path.parent.mkdir(parents=True, exist_ok=True)

            meta: dict = {}
            if meta_path.exists():
                meta = json.loads(meta_path.read_text(encoding="utf-8"))

            meta["last_updated"] = datetime.now().isoformat()
            meta["last_update_summary"] = summary

            meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def get_changed_files(self, summary: dict[str, dict]) -> dict[str, list[str]]:
        """Extract lists of changed files from update summary for re-indexing."""
        changed: dict[str, list[str]] = {
            "new": [],
            "modified": [],
            "deleted": [],
        }

        for repo_name, repo_config in self.config.repos.items():
            repo_path = resolve_path(self.config, repo_config.local_path)
            repo_summary = summary.get(repo_name, {})

            before = repo_summary.get("commit_before")
            after = repo_summary.get("commit_after")

            if before and after and before != after:
                result = self.fetcher.get_changed_files(repo_path, before)
                changed["new"].extend(
                    str(repo_path / f) for f in result.new_files
                )
                changed["modified"].extend(
                    str(repo_path / f) for f in result.changed_files
                )
                changed["deleted"].extend(
                    str(repo_path / f) for f in result.deleted_files
                )

        return changed
