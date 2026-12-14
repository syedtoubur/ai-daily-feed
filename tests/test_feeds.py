from datetime import datetime, timezone

from ai_daily_feed.feeds import parse_feed
from ai_daily_feed.sources import Source, fetch_rss
from ai_daily_feed.text import parse_date, shorten, strip_html

from conftest import FakeWeb


def test_parse_rss2(fixture_bytes):
    entries = parse_feed(fixture_bytes("rss.xml"))
    assert [e.title for e in entries] == ["Introducing Model X: a faster open model", "An old post", "No date post"]
    assert entries[0].author == "Jane Doe"


def test_parse_atom(fixture_bytes):
    (entry,) = parse_feed(fixture_bytes("atom.xml"))
    assert entry.link == "https://blog.example.org/2026/Dec/12/agents/"
    assert entry.author == "Sam Writer"
    assert parse_date(entry.published) == datetime(2026, 12, 12, 8, 30, tzinfo=timezone.utc)


def test_fetch_rss_filters_old_and_cleans_html(fixture_bytes):
    src = Source(name="Example", type="rss", url="https://example.com/feed", hint="models")
    since = datetime(2026, 12, 10, tzinfo=timezone.utc)
    items = fetch_rss(src, since, FakeWeb({"example.com/feed": fixture_bytes("rss.xml")}))
    titles = [i.title for i in items]
    assert "An old post" not in titles               # older than the window
    assert "No date post" in titles                   # undated items are kept
    first = items[0]
    assert first.summary == "Model X is twice as fast as Model W."
    assert first.published == "2026-12-11T15:00:00Z"
    assert first.hint == "models"


def test_text_helpers():
    assert strip_html("<p>a <script>x()</script>b</p>") == "a b"
    assert shorten("one two three four", 9) == "one two…"
    assert parse_date(0) == datetime(1970, 1, 1, tzinfo=timezone.utc)
    assert parse_date("not a date") is None
