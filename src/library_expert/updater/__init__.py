"""Daily update pipeline and scheduling."""

__all__ = ["DailyUpdater", "Scheduler"]


def __getattr__(name: str):
    if name == "DailyUpdater":
        from library_expert.updater.daily_updater import DailyUpdater
        return DailyUpdater
    if name == "Scheduler":
        from library_expert.updater.scheduler import Scheduler
        return Scheduler
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
