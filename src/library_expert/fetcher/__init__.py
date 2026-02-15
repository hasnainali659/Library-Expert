"""Git-based documentation and source code fetchers."""

__all__ = ["GitFetcher", "GitHubReleasesTracker"]


def __getattr__(name: str):
    if name == "GitFetcher":
        from library_expert.fetcher.git_fetcher import GitFetcher
        return GitFetcher
    if name == "GitHubReleasesTracker":
        from library_expert.fetcher.github_releases import GitHubReleasesTracker
        return GitHubReleasesTracker
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
