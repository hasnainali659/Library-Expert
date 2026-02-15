"""Version detection and management."""

__all__ = ["VersionManager"]


def __getattr__(name: str):
    if name == "VersionManager":
        from library_expert.version.manager import VersionManager
        return VersionManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
