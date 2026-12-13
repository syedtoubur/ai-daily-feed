from pathlib import Path

import pytest

from ai_daily_feed import schedule
from ai_daily_feed.cli import main


def test_windows_script_starts_when_available_and_quotes_paths():
    script = schedule.windows_script("09:00", Path("C:/Users/O'Neil/.ai-daily-feed"),
                                     Path("C:/Users/O'Neil/.ai-daily-feed/data/run.log"))
    assert "-StartWhenAvailable" in script
    assert "New-ScheduledTaskTrigger -Daily -At '09:00'" in script
    assert "O''Neil" in script                        # single quote escaped for PowerShell
    assert "-m ai_daily_feed --home" in script and "run --log-file" in script


def test_cron_lines_have_daily_and_boot_entries():
    lines = schedule.cron_lines("07:30", Path("/home/a/.ai-daily-feed"), Path("/tmp/run.log"))
    assert "\n30 7 * * * " in lines
    assert "@reboot sleep 300 && " in lines


def test_validate_time():
    assert schedule.validate_time("9:05") == "09:05"
    for bad in ("25:00", "9am", "09:60"):
        with pytest.raises(ValueError):
            schedule.validate_time(bad)


def test_install_runs_powershell_on_windows(monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setattr(schedule, "_run_powershell", lambda script: seen.setdefault("script", script) and 0)
    assert schedule.install("09:00", tmp_path, platform="win32") == 0
    assert "Register-ScheduledTask" in seen["script"]


def test_cli_schedule_dry_run(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("sys.platform", "win32")
    assert main(["--home", str(tmp_path), "schedule", "install", "--dry-run"]) == 0
    assert "Register-ScheduledTask" in capsys.readouterr().out
    assert main(["--home", str(tmp_path), "schedule", "install", "--time", "nine"]) == 2


def test_run_log_file(tmp_path, monkeypatch, fixture_bytes):
    import ai_daily_feed.pipeline as pipeline
    from conftest import FakeWeb
    monkeypatch.setattr(pipeline, "get", FakeWeb({"": fixture_bytes("atom.xml")}))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    (tmp_path / "sources.toml").write_text('[[source]]\nname="W"\ntype="rss"\nurl="https://w.example/feed"\n')
    log = tmp_path / "data" / "run.log"
    assert main(["--home", str(tmp_path), "run", "--offline", "--log-file", str(log)]) == 0
    assert "Feed for" in log.read_text()
