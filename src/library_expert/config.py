"""Configuration loading and validation."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field


class SettingsConfig(BaseModel):
    data_dir: str = "data"
    output_dir: str = "output"
    vectordb_dir: str = "vectordb"
    keyword_index_dir: str = "keyword_index"
    embedding_model: str = "all-MiniLM-L6-v2"
    context_token_threshold: int = 500_000
    cross_ref_depth: int = 1
    daily_update_time: str = "03:00"


class LibraryConfig(BaseModel):
    display_name: str
    doc_format: str = "mdx"  # "mdx", "rst", or "llms_txt"
    docs_repo: str = ""
    docs_path: str = ""
    docs_url: str = ""  # For llms_txt format: HTTP URL to fetch docs from
    snippets_path: str = ""
    source_repo: str = ""
    source_paths: list[str] = []
    releases_api: str = ""
    pypi_packages: list[str] = []


class RepoConfig(BaseModel):
    url: str
    local_path: str


class AppConfig(BaseModel):
    settings: SettingsConfig = Field(default_factory=SettingsConfig)
    libraries: dict[str, LibraryConfig] = Field(default_factory=dict)
    repos: dict[str, RepoConfig] = Field(default_factory=dict)

    @property
    def root_dir(self) -> Path:
        """Return the project root directory."""
        return self._root_dir

    @root_dir.setter
    def root_dir(self, value: Path) -> None:
        self._root_dir = value

    model_config = {"arbitrary_types_allowed": True}


def find_project_root() -> Path:
    """Find the project root by looking for config/config.yaml.

    Priority:
    1. LIBRARY_EXPERT_ROOT environment variable (set in global MCP config)
    2. Walk up from current directory looking for config/config.yaml
    """
    # Check environment variable first (critical for MCP server running from other repos)
    env_root = os.environ.get("LIBRARY_EXPERT_ROOT")
    if env_root:
        root = Path(env_root)
        if (root / "config" / "config.yaml").exists():
            return root

    # Fallback: walk up from cwd
    current = Path.cwd()
    for parent in [current, *current.parents]:
        if (parent / "config" / "config.yaml").exists():
            return parent
    return current


def load_config(config_path: Path | None = None) -> AppConfig:
    """Load and validate configuration from YAML file."""
    if config_path is None:
        root = find_project_root()
        config_path = root / "config" / "config.yaml"
    else:
        root = config_path.parent.parent

    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        raw: dict[str, Any] = yaml.safe_load(f)

    config = AppConfig(**raw)
    config.root_dir = root
    return config


def resolve_path(config: AppConfig, relative: str) -> Path:
    """Resolve a relative path against the project root."""
    return config.root_dir / relative
