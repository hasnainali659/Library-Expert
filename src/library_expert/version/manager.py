"""Version detection and management for installed packages."""

from __future__ import annotations

import json
import logging
import subprocess
from dataclasses import dataclass, asdict
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class PackageVersion:
    """Installed package version information."""

    package: str
    installed_version: str | None
    latest_version: str | None = None
    is_outdated: bool = False


class VersionManager:
    """Detect installed package versions and manage version tagging."""

    def __init__(self, metadata_dir: Path):
        self.metadata_dir = Path(metadata_dir)
        self._versions: dict[str, PackageVersion] = {}

    def detect_installed(self, packages: list[str]) -> dict[str, PackageVersion]:
        """Detect installed versions of given packages via pip."""
        for pkg in packages:
            version = self._pip_show(pkg)
            self._versions[pkg] = PackageVersion(
                package=pkg,
                installed_version=version,
            )

        return self._versions

    def _pip_show(self, package: str) -> str | None:
        """Get installed version of a package."""
        try:
            result = subprocess.run(
                ["pip", "show", package],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if result.returncode == 0:
                for line in result.stdout.split("\n"):
                    if line.startswith("Version:"):
                        return line.split(":", 1)[1].strip()
        except (subprocess.TimeoutExpired, FileNotFoundError) as e:
            logger.debug("pip show failed for %s: %s", package, e)
        return None

    def check_pypi_latest(self, package: str) -> str | None:
        """Check the latest version on PyPI."""
        try:
            import httpx
            resp = httpx.get(
                f"https://pypi.org/pypi/{package}/json",
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json()
                return data.get("info", {}).get("version")
        except Exception as e:
            logger.debug("PyPI check failed for %s: %s", package, e)
        return None

    def get_version(self, package: str) -> str | None:
        """Get the installed version of a package."""
        pv = self._versions.get(package)
        return pv.installed_version if pv else None

    def check_mismatch(self, package: str, doc_version: str) -> str | None:
        """Check if installed version mismatches doc version.

        Returns a warning message if there's a mismatch, None otherwise.
        """
        installed = self.get_version(package)
        if not installed:
            return f"Package '{package}' is not installed. Docs are for version {doc_version}."

        # Simple major.minor comparison
        inst_parts = installed.split(".")[:2]
        doc_parts = doc_version.split(".")[:2]

        if inst_parts != doc_parts:
            return (
                f"Version mismatch: you have {package}=={installed} "
                f"but docs are for version {doc_version}."
            )
        return None

    def save(self, library_name: str) -> None:
        """Save version information to metadata."""
        meta_file = self.metadata_dir / "versions.json"
        meta_file.parent.mkdir(parents=True, exist_ok=True)

        existing: dict = {}
        if meta_file.exists():
            existing = json.loads(meta_file.read_text(encoding="utf-8"))

        existing[library_name] = {
            pkg: asdict(pv) for pkg, pv in self._versions.items()
        }

        meta_file.write_text(json.dumps(existing, indent=2), encoding="utf-8")

    def load(self, library_name: str) -> dict[str, PackageVersion]:
        """Load saved version information."""
        meta_file = self.metadata_dir / "versions.json"
        if not meta_file.exists():
            return {}

        data = json.loads(meta_file.read_text(encoding="utf-8"))
        lib_data = data.get(library_name, {})

        result: dict[str, PackageVersion] = {}
        for pkg, info in lib_data.items():
            result[pkg] = PackageVersion(**info)
        return result

    def format_status(self) -> str:
        """Format version status for display."""
        lines = []
        for pkg, pv in sorted(self._versions.items()):
            status = pv.installed_version or "NOT INSTALLED"
            if pv.latest_version and pv.installed_version != pv.latest_version:
                status += f" (latest: {pv.latest_version})"
            lines.append(f"  {pkg}: {status}")
        return "\n".join(lines)
