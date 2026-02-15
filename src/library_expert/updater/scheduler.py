"""Windows Task Scheduler setup for daily auto-updates."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from rich.console import Console

logger = logging.getLogger(__name__)
console = Console()


class Scheduler:
    """Set up daily auto-update scheduling via Windows Task Scheduler."""

    TASK_NAME = "LibraryExpertDailyUpdate"

    def setup(self, update_time: str = "03:00", project_root: Path | None = None) -> bool:
        """Create a Windows scheduled task for daily updates.

        Args:
            update_time: Time in HH:MM format.
            project_root: Project root directory.

        Returns:
            True if successful.
        """
        if project_root is None:
            project_root = Path.cwd()

        python_exe = sys.executable
        script = f'"{python_exe}" -m library_expert.cli update'

        cmd = [
            "schtasks", "/Create",
            "/TN", self.TASK_NAME,
            "/TR", f'cmd /c "cd /d {project_root} && {script}"',
            "/SC", "DAILY",
            "/ST", update_time,
            "/F",  # Force overwrite if exists
        ]

        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=30,
            )

            if result.returncode == 0:
                console.print(
                    f"[green]Scheduled daily update at {update_time}[/green]"
                )
                console.print(f"  Task name: {self.TASK_NAME}")
                console.print(f"  Working dir: {project_root}")
                return True
            else:
                console.print(f"[red]Failed to create scheduled task:[/red]")
                console.print(result.stderr)
                return False
        except FileNotFoundError:
            console.print(
                "[red]schtasks not found. Are you running on Windows?[/red]"
            )
            return False
        except subprocess.TimeoutExpired:
            console.print("[red]Scheduling timed out[/red]")
            return False

    def remove(self) -> bool:
        """Remove the scheduled task."""
        try:
            result = subprocess.run(
                ["schtasks", "/Delete", "/TN", self.TASK_NAME, "/F"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode == 0:
                console.print(f"[green]Removed scheduled task: {self.TASK_NAME}[/green]")
                return True
            else:
                console.print(f"[yellow]Could not remove task: {result.stderr}[/yellow]")
                return False
        except Exception as e:
            console.print(f"[red]Error removing task: {e}[/red]")
            return False

    def status(self) -> str | None:
        """Check if the scheduled task exists and its status."""
        try:
            result = subprocess.run(
                ["schtasks", "/Query", "/TN", self.TASK_NAME, "/FO", "LIST"],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if result.returncode == 0:
                return result.stdout
            return None
        except Exception:
            return None
