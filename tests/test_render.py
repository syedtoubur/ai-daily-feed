import json
from datetime import date

from ai_daily_feed.compose import build_feed
from ai_daily_feed.models import Item
from ai_daily_feed.render import signal_chips, to_markdown, write_all
from ai_daily_feed.triage import heuristic_triage

ITEMS = [
    Item("OpenRouter new models", "Acme: Model Z <beta>", "https://openrouter.ai/acme/model-z",
         summary="A new model.", hint="models",
         signals={"model_id": "acme/model-z", "free_variant": True,
                  "usd_per_m_input": 0.2, "usd_per_m_output": 0.8}),
    Item("GitHub new AI repos", "acme/agent-kit", "https://github.com/acme/agent-kit",
         summary="A toolkit for agents.", hint="tools", signals={"stars": 1200}, also_in=["Hacker News"]),
]


def make_feed(day):
    tri = {it.id: heuristic_triage(it) for it in ITEMS}
    feed = build_feed(ITEMS, tri, None, day, {"fetched": 10, "new": 2, "errors": {"Broken": "x"}})
    feed["overview"] = "A quiet day."
    feed["tip"] = {"title": "Keep agents small", "body": "One task per agent.", "based_on": ""}
    return feed


def test_signal_chips():
    assert signal_chips({"stars": 1200, "free_variant": True}) == ["★ 1,200", "free on OpenRouter"]
    assert signal_chips({"usd_per_m_input": 0.2, "usd_per_m_output": 0.8}) == ["$0.2 / $0.8 per M tokens"]
    assert signal_chips({"stars": 0, "license": ""}) == []


def test_markdown_has_sections_tip_and_links():
    md = to_markdown(make_feed(date(2026, 12, 13)))
    assert md.startswith("# AI daily feed: 2026-12-13")
    assert "## New models" in md and "## Tools & repos" in md
    assert "> **Agent tip: Keep agents small**" in md
    assert "[acme/agent-kit](https://github.com/acme/agent-kit)" in md
    assert "also in Hacker News" in md


def test_write_all_builds_pages_archive_and_navigation(tmp_path):
    write_all(make_feed(date(2026, 12, 12)), tmp_path)
    paths = write_all(make_feed(date(2026, 12, 13)), tmp_path)
    feeds = tmp_path / "feeds"
    assert json.loads((tmp_path / "latest.json").read_text())["date"] == "2026-12-13"
    assert paths["html"] == feeds / "2026-12-13.html"

    today = (feeds / "2026-12-13.html").read_text()
    assert "&lt;beta&gt;" in today and "<beta>" not in today       # titles are escaped
    assert 'href="2026-12-12.html"' in today
    assert "sources that failed today: Broken" in today

    yesterday = (feeds / "2026-12-12.html").read_text()
    assert 'href="2026-12-13.html"' in yesterday                    # gets a "next" link

    index = (tmp_path / "index.html").read_text()
    assert 'href="feeds/archive.html"' in index and 'href="feeds/2026-12-12.html"' in index
    archive = (feeds / "archive.html").read_text()
    assert archive.index("2026-12-13") < archive.index("2026-12-12")
