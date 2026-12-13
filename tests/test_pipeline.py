import json
from datetime import date

from ai_daily_feed.cli import main
from ai_daily_feed.config import init_home, load_settings
from ai_daily_feed.pipeline import run_daily

from conftest import FakeWeb

SOURCES = """
[[source]]
name = "Weblog"
type = "rss"
url = "https://blog.example.org/feed"
hint = "agents"
why = "test"

[[source]]
name = "Broken"
type = "rss"
url = "https://broken.example/feed"
why = "test"
"""


def setup_home(tmp_path, monkeypatch, key="sk-test"):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    home = tmp_path / "home"
    init_home(home)
    (home / "sources.toml").write_text(SOURCES)
    (home / ".env").write_text(f"OPENROUTER_API_KEY={key}\n")
    return load_settings(home)


def web(fixture_bytes):
    return FakeWeb({"blog.example.org": fixture_bytes("atom.xml"), "broken.example": OSError("down")})


def test_full_run_offline_then_skip_then_force(tmp_path, monkeypatch, fixture_bytes):
    settings = setup_home(tmp_path, monkeypatch, key="")
    monkeypatch.setenv("AIFEED_HOME", str(settings.home))
    settings.lookback_hours = 24 * 3650           # the fixture is from 2026-12-12

    first = run_daily(settings, today=date(2026, 12, 13), fetch=web(fixture_bytes))
    assert first.status == "done" and first.feed["mode"] == "offline"
    assert first.feed["stats"]["errors"].keys() == {"Broken"}
    assert (settings.output_dir / "index.html").exists()
    entry = first.feed["sections"][0]["entries"][0]
    assert entry["headline"] == "Using agents to refactor a codebase"

    second = run_daily(settings, today=date(2026, 12, 13), fetch=web(fixture_bytes))
    assert second.status == "skipped"

    forced = run_daily(settings, today=date(2026, 12, 13), force=True, fetch=web(fixture_bytes))
    assert forced.status == "done"
    assert forced.feed["stats"]["items_in_feed"] == 1   # kept from the first run, not duplicated

    next_day = run_daily(settings, today=date(2026, 12, 14), fetch=web(fixture_bytes))
    assert next_day.feed["stats"]["items_in_feed"] == 0  # already shown yesterday


def test_run_with_llm(tmp_path, monkeypatch, fixture_bytes):
    settings = setup_home(tmp_path, monkeypatch)
    settings.lookback_hours = 24 * 3650
    calls = []

    def transport(url, headers, body):
        calls.append((url, headers.get("Authorization"), body["model"]))
        content = body["messages"][1]["content"]
        items = json.loads(content.split("\n", 1)[1]) if content.startswith("Items:") else []
        system = body["messages"][0]["content"]
        if "importance score" in system:
            out = {"items": [{"id": it["id"], "section": "agents", "score": 4, "tags": ["coding"]} for it in items]}
        elif "Section:" in system:
            out = {"entries": [{"id": it["id"], "headline": "Agents refactor code", "what": "W",
                                "why": "Y", "try": ""} for it in items]}
        else:
            out = {"overview": "Agents day.", "top": [], "tip": {"title": "T", "body": "B"}}
        return {"choices": [{"message": {"content": json.dumps(out)}}]}

    result = run_daily(settings, today=date(2026, 12, 13), fetch=web(fixture_bytes), transport=transport)
    assert result.feed["mode"] == "llm"
    assert result.feed["overview"] == "Agents day."
    assert result.feed["sections"][0]["entries"][0]["tags"] == ["coding"]
    assert calls[0][0] == "https://openrouter.ai/api/v1/chat/completions"
    assert calls[0][1] == "Bearer sk-test"
    assert len(calls) == 3


def test_cli_show_and_init(tmp_path, monkeypatch, capsys, fixture_bytes):
    settings = setup_home(tmp_path, monkeypatch, key="")
    settings.lookback_hours = 24 * 3650
    run_daily(settings, today=date(2026, 12, 13), fetch=web(fixture_bytes))

    assert main(["--home", str(settings.home), "show"]) == 0
    assert "# AI daily feed: 2026-12-13" in capsys.readouterr().out
    assert main(["--home", str(settings.home), "show", "--format", "json", "--section", "agents"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert [s["key"] for s in data["sections"]] == ["agents"]

    fresh = tmp_path / "fresh"
    assert main(["--home", str(fresh), "init"]) == 0
    assert {p.name for p in fresh.iterdir()} == {"config.toml", "sources.toml", ".env"}
    assert load_settings(fresh).llm.triage_models[0].endswith(":free")
