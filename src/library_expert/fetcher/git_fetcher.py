"""Git-based repository fetcher with smart diff detection."""

from __future__ import annotations

import logging
from pathlib import Path

from git import Repo, GitCommandError, InvalidGitRepositoryError
from library_expert.fetcher.base import BaseFetcher, FetchResult

logger = logging.getLogger(__name__)


class GitFetcher(BaseFetcher):
    """Fetches repositories via git clone/pull with change tracking."""

    def clone(self, url: str, dest: Path) -> FetchResult:
        """Clone a repository. If it already exists, pull instead."""
        dest = Path(dest)

        if dest.exists() and (dest / ".git").exists():
            logger.info("Repo already exists at %s, pulling instead", dest)
            return self.pull(dest)

        logger.info("Cloning %s -> %s", url, dest)
        dest.parent.mkdir(parents=True, exist_ok=True)

        repo = Repo.clone_from(url, str(dest), depth=1)

        commit = repo.head.commit.hexsha
        # On fresh clone, all tracked files are "new"
        all_files = []
        for item in repo.head.commit.tree.traverse():
            if item.type == "blob":
                all_files.append(item.path)

        return FetchResult(
            repo_name=dest.name,
            local_path=dest,
            new_files=all_files,
            is_fresh_clone=True,
            commit_after=commit,
        )

    def pull(self, repo_path: Path) -> FetchResult:
        """Pull latest changes and return diff information."""
        repo_path = Path(repo_path)

        try:
            repo = Repo(str(repo_path))
        except InvalidGitRepositoryError:
            raise ValueError(f"Not a git repository: {repo_path}")

        commit_before = repo.head.commit.hexsha

        try:
            origin = repo.remotes.origin
            origin.fetch(depth=1)
            # Get the default branch
            remote_ref = None
            for ref in origin.refs:
                if ref.remote_head in ("main", "master"):
                    remote_ref = ref
                    break
            if remote_ref is None and origin.refs:
                remote_ref = origin.refs[0]

            if remote_ref is not None:
                repo.head.reset(remote_ref.commit, index=True, working_tree=True)
        except GitCommandError as e:
            logger.warning("Git pull failed: %s", e)
            return FetchResult(
                repo_name=repo_path.name,
                local_path=repo_path,
                commit_before=commit_before,
                commit_after=commit_before,
            )

        commit_after = repo.head.commit.hexsha

        if commit_before == commit_after:
            logger.info("No changes in %s", repo_path.name)
            return FetchResult(
                repo_name=repo_path.name,
                local_path=repo_path,
                commit_before=commit_before,
                commit_after=commit_after,
            )

        return self.get_changed_files(repo_path, commit_before)

    def get_changed_files(self, repo_path: Path, since_commit: str) -> FetchResult:
        """Get changed files since a specific commit."""
        repo_path = Path(repo_path)
        repo = Repo(str(repo_path))

        commit_after = repo.head.commit.hexsha
        changed: list[str] = []
        new: list[str] = []
        deleted: list[str] = []

        try:
            diff_index = repo.commit(since_commit).diff(repo.head.commit)

            for diff in diff_index:
                if diff.new_file:
                    new.append(diff.b_path)
                elif diff.deleted_file:
                    deleted.append(diff.a_path)
                else:
                    changed.append(diff.b_path or diff.a_path)
        except Exception as e:
            logger.warning("Could not compute diff: %s. Treating as fresh.", e)
            # Fallback: treat all files as new
            for item in repo.head.commit.tree.traverse():
                if item.type == "blob":
                    new.append(item.path)

        logger.info(
            "%s: %d changed, %d new, %d deleted",
            repo_path.name,
            len(changed),
            len(new),
            len(deleted),
        )

        return FetchResult(
            repo_name=repo_path.name,
            local_path=repo_path,
            changed_files=changed,
            new_files=new,
            deleted_files=deleted,
            commit_before=since_commit,
            commit_after=commit_after,
        )
