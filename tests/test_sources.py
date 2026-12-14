from datetime import timedelta

from ai_daily_feed.sources import (
    Source, fetch_github, fetch_hf_papers, fetch_hf_trending, fetch_hn,
    fetch_openrouter_models, load_sources,
)

from conftest import NOW, FakeWeb, ago


def test_default_sources_load():
    sources = load_sources()
    names = {s.name for s in sources}
    assert {"Simon Willison", "OpenRouter new models", "Hacker News"} <= names
    gh = next(s for s in sources if s.type == "github")
    assert gh.options["topics"] and gh.options["min_stars"] == 30
    assert all(s.why for s in sources)


def test_hf_trending_keeps_only_new_models():
    web = FakeWeb({"huggingface.co/api/models": [
        {"id": "acme/tiny-7b", "likes": 120, "downloads": 5000, "trendingScore": 90,
         "pipeline_tag": "text-generation", "createdAt": ago(days=3).isoformat(),
         "tags": ["transformers", "license:apache-2.0", "region:us", "gguf"]},
        {"id": "old/classic-bert", "likes": 9000, "trendingScore": 50,
         "createdAt": ago(days=900).isoformat(), "tags": []},
    ]})
    items = fetch_hf_trending(Source("HF", "hf_trending", hint="local"), ago(days=1), web)
    assert [i.title for i in items] == ["acme/tiny-7b"]
    assert items[0].signals["license"] == "apache-2.0"
    assert "region:us" not in items[0].summary


def test_hf_papers_sorted_by_upvotes():
    web = FakeWeb({"daily_papers": [
        {"paper": {"id": "2612.00001", "title": "Paper A", "summary": "a", "upvotes": 3},
         "publishedAt": ago(hours=5).isoformat(), "numComments": 1},
        {"paper": {"id": "2612.00002", "title": "Paper B", "summary": "b", "upvotes": 40},
         "publishedAt": ago(hours=7).isoformat(), "numComments": 4},
    ]})
    items = fetch_hf_papers(Source("Papers", "hf_papers"), ago(days=1), web)
    assert [i.title for i in items] == ["Paper B", "Paper A"]
    assert items[0].url == "https://huggingface.co/papers/2612.00002"


def test_openrouter_new_models_with_price_and_free_flag():
    web = FakeWeb({"openrouter.ai/api/v1/models": {"data": [
        {"id": "acme/model-z", "name": "Acme: Model Z", "created": int(ago(hours=10).timestamp()),
         "description": "A new model.", "context_length": 128000,
         "pricing": {"prompt": "0.0000002", "completion": "0.0000008"}},
        {"id": "acme/model-z:free", "name": "Acme: Model Z (free)",
         "created": int(ago(hours=10).timestamp()), "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "old/model", "name": "Old", "created": int(ago(days=200).timestamp()), "pricing": {}},
    ]}})
    (item,) = fetch_openrouter_models(Source("OR", "openrouter_models"), ago(days=1), web)
    assert item.title == "Acme: Model Z"
    assert item.signals["free_variant"] is True
    assert item.signals["usd_per_m_input"] == 0.2
    assert item.signals["usd_per_m_output"] == 0.8


def test_hn_keyword_filter_and_points():
    web = FakeWeb({"hn.algolia.com": {"hits": [
        {"objectID": "1", "title": "Show HN: An open-source agent for spreadsheets",
         "url": "https://x.dev", "points": 150, "num_comments": 40,
         "created_at_i": int(ago(hours=3).timestamp()), "author": "a"},
        {"objectID": "2", "title": "The history of the bicycle", "url": "https://bike.example",
         "points": 400, "created_at_i": int(ago(hours=2).timestamp())},
        {"objectID": "3", "title": "Ask HN: Which LLM do you use for coding?", "url": None,
         "points": 90, "created_at_i": int(ago(hours=1).timestamp())},
    ]}})
    items = fetch_hn(Source("HN", "hn"), ago(days=1), web)
    assert [i.signals["points"] for i in items] == [150, 90]
    assert items[1].url == "https://news.ycombinator.com/item?id=3"   # no link -> discussion page
    assert "created_at_i%3E" in web.calls[0]


def test_github_merges_topics_and_sorts_by_stars():
    repo = lambda name, stars: {"full_name": name, "html_url": f"https://github.com/{name}",
                                "description": "d", "stargazers_count": stars,
                                "created_at": ago(days=2).isoformat(), "topics": ["llm"]}
    web = FakeWeb({"topic%3Allm": {"items": [repo("a/one", 50), repo("b/two", 300)]},
                   "topic%3Amcp": {"items": [repo("a/one", 50), repo("c/three", 80)]}})
    src = Source("GH", "github", options={"topics": ["llm", "mcp"]})
    items = fetch_github(src, ago(days=1), web)
    assert [i.title for i in items] == ["b/two", "c/three", "a/one"]
    assert len(web.calls) == 2
