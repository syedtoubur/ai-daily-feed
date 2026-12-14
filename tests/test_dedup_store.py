from datetime import date

from ai_daily_feed.dedup import canonical_url, merge_duplicates, normalize_title, similar_titles
from ai_daily_feed.fetch import fetch_all
from ai_daily_feed.models import Item
from ai_daily_feed.sources import Source
from ai_daily_feed.store import Store

from conftest import FakeWeb, ago


def test_canonical_url_drops_tracking_and_www():
    a = canonical_url("http://www.Example.com/post/?utm_source=x&id=3#top")
    b = canonical_url("https://example.com/post?id=3")
    assert a == b == "https://example.com/post?id=3"


def test_title_similarity():
    assert normalize_title("Show HN: Model X is out!") == "model x is out"
    assert similar_titles(normalize_title("OpenAI releases GPT-6 today"),
                          normalize_title("OpenAI releases GPT-6, today"))
    assert not similar_titles("gemma 4", "gemma 5")          # short titles must match exactly


def test_merge_duplicates_records_other_sources():
    items = [
        Item("Blog", "Model X released with open weights", "https://lab.ai/model-x"),
        Item("HN", "Model X released with open weights!", "https://news.example/123"),
        Item("Reddit", "Something else", "https://lab.ai/model-x?utm_source=reddit"),
    ]
    merged = merge_duplicates(items)
    assert len(merged) == 1
    assert merged[0].also_in == ["HN", "Reddit"]


def test_store_drops_items_seen_on_earlier_days(tmp_path):
    with Store(tmp_path / "feed.db") as store:
        day1 = [Item("Blog", "Model X released with open weights", "https://lab.ai/model-x")]
        assert store.filter_new(day1) == day1
        store.mark_seen(day1, date(2026, 12, 12))
        day2 = [
            Item("Blog", "Model X released with open weights", "https://lab.ai/model-x/"),
            Item("HN", "Model X released, with open weights", "https://news.example/9"),
            Item("Blog", "A brand new agent framework", "https://lab.ai/agents"),
        ]
        assert [i.title for i in store.filter_new(day2)] == ["A brand new agent framework"]
        assert [i.url for i in store.items_for(date(2026, 12, 12))] == ["https://lab.ai/model-x"]
        store.record_run(date(2026, 12, 12), {"items": 1})
        assert store.last_run()[0] == "2026-12-12"


def test_fetch_all_survives_a_broken_source(fixture_bytes):
    web = FakeWeb({"good.example": fixture_bytes("atom.xml"), "bad.example": OSError("boom")})
    sources = [Source("Good", "rss", url="https://good.example/feed"),
               Source("Bad", "rss", url="https://bad.example/feed"),
               Source("Off", "rss", url="https://off.example/feed", enabled=False)]
    result = fetch_all(sources, ago(days=3650), fetch=web)
    assert [i.source for i in result.items] == ["Good"]
    assert result.counts == {"Good": 1, "Bad": 0}
    assert "boom" in result.errors["Bad"]
