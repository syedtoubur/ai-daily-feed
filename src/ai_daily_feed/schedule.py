"""Run the feed once a day with the operating system's own scheduler.

Why the OS scheduler and not a loop in Python: nothing stays in memory between
runs, and the scheduler already knows how to wake up after the PC was off.

Windows: a Task Scheduler task at 09:00 with "start when available", so if the
PC was off at 9 the task runs as soon as it is back on. Because `aifeed run`
skips when today's feed already exists, an extra start never does extra work.
Linux and macOS: the lines to add to cron, printed for you to review.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

TASK_NAME = "ai-daily-feed"


def python_command(windows: bool) -> str:
    exe = Path(sys.executable)
    if windows:
        # pythonw.exe runs without opening a console window every morning.
        candidate = exe.with_name("pythonw.exe")
        if candidate.exists():
            exe = candidate
    return str(exe)


def _ps_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def windows_script(time: str, home: Path, log_file: Path) -> str:
    exe = python_command(windows=True)
    args = f'-m ai_daily_feed --home "{home}" run --log-file "{log_file}"'
    return "\n".join([
        f"$action = New-ScheduledTaskAction -Execute {_ps_quote(exe)} -Argument {_ps_quote(args)}",
        f"$trigger = New-ScheduledTaskTrigger -Daily -At {_ps_quote(time)}",
        "$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -RunOnlyIfNetworkAvailable "
        "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 30)",
        f"Register-ScheduledTask -TaskName {_ps_quote(TASK_NAME)} -Action $action -Trigger $trigger "
        f"-Settings $settings -Description 'Builds the daily AI feed' -Force | Out-Null",
        f"Write-Output 'Scheduled {TASK_NAME} daily at {time}.'",
    ])


def windows_remove_script() -> str:
    return (f"Unregister-ScheduledTask -TaskName {_ps_quote(TASK_NAME)} -Confirm:$false; "
            f"Write-Output 'Removed {TASK_NAME}.'")


def cron_lines(time: str, home: Path, log_file: Path) -> str:
    hour, minute = (int(x) for x in time.split(":"))
    cmd = f'{python_command(windows=False)} -m ai_daily_feed --home "{home}" run --log-file "{log_file}"'
    return "\n".join([
        f"# {TASK_NAME}: daily at {time}, and 5 minutes after boot in case the PC was off at {time}",
        f"{minute} {hour} * * * {cmd}",
        f"@reboot sleep 300 && {cmd}",
    ])


def _run_powershell(script: str) -> int:
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if not shell:
        print("PowerShell not found. Run these lines in PowerShell yourself:\n\n" + script)
        return 1
    return subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script]).returncode


def install(time: str, home: Path, *, platform: str | None = None, dry_run: bool = False) -> int:
    platform = platform or sys.platform
    log_file = home / "data" / "run.log"
    if platform.startswith("win"):
        script = windows_script(time, home, log_file)
        if dry_run:
            print(script)
            return 0
        return _run_powershell(script)
    print("Add these lines with `crontab -e` (macOS can use cron too):\n")
    print(cron_lines(time, home, log_file))
    return 0


def remove(*, platform: str | None = None, dry_run: bool = False) -> int:
    platform = platform or sys.platform
    if platform.startswith("win"):
        script = windows_remove_script()
        if dry_run:
            print(script)
            return 0
        return _run_powershell(script)
    print(f"Remove the {TASK_NAME} lines with `crontab -e`.")
    return 0


def validate_time(value: str) -> str:
    parts = value.split(":")
    if len(parts) != 2 or not all(p.isdigit() for p in parts):
        raise ValueError("time must look like 09:00")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError("time must look like 09:00")
    return f"{hour:02d}:{minute:02d}"



