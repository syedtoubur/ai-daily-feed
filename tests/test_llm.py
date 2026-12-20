import json
import urllib.error
from datetime import date

import pytest

from ai_daily_feed.compose import build_feed
from ai_daily_feed.llm import LLMClient, LLMConfig, LLMError, extract_json
from ai_daily_feed.models import Item
from ai_daily_feed.triage import heuristic_triage, triage_items


def reply(content):
    text = content if isinstance(content, str) else json.dumps(content)
    return {"choices": [{"message": {"content": text}}]}


class FakeLLM:
    """Answers chat requests from a script: a list of responses or exceptions, in order."""

    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def __call__(self, url, headers, body):
        self.requests.append(body)
        nxt = self.script.pop(0)
        if callable(nxt):
            nxt = nxt(body)
        if isinstance(nxt, Exception):
            raise nxt
        return reply(nxt)


def http_error(code):
    return urllib.error.HTTPError("u", code, "err", {}, None)


def client(script, **cfg):
    config = LLMConfig(triage_models=["a:free", "b:free"], writer_models=["w:free"], **cfg)
    return LLMClient(config, transport=FakeLLM(script), sleep=lambda s: None)


ITEMS = [
    Item("OpenRouter new models", "Acme: Model Z", "https://openrouter.ai/acme/model-z",
         hint="models", signals={"model_id": "acme/model-z", "free_variant": True}),
    Item("GitHub new AI repos", "acme/agent-kit", "https://github.com/acme/agent-kit",
         summary="A toolkit for agents.", hint="tools", signals={"stars": 900}),
    Item("Hacker News", "The history of spreadsheets", "https://example.com/sheets",
         hint="tools", signals={"points": 70}),
]


def test_extract_json_handles_fences_and_prose():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! Here it is: {"a": [1, 2]} Hope that helps.') == {"a": [1, 2]}
    with pytest.raises(ValueError):
        extract_json("no json here")


def test_client_falls_back_to_next_model_and_retries_429():
    c = client([http_error(429), http_error(503), {"ok": True}])
    assert c.chat_json("s", "u", ["a:free", "b:free"]) == {"ok": True}
    models = [r["model"] for r in c.transport.requests]
    assert models == ["a:free", "a:free", "b:free"]      # 429 retried once, then next model
    assert c.models_used == {"b:free"}


def test_client_respects_call_cap():
    c = client([http_error(500)] * 10, max_calls=2)
    with pytest.raises(LLMError, match="limit of 2"):
        c.chat_json("s", "u", ["a", "b", "c"])


def test_local_endpoints_need_no_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    assert not LLMConfig().available
    assert LLMConfig(base_url="http://localhost:11434/v1").available


def test_triage_applies_llm_labels_and_keeps_heuristic_on_failure():
    ids = [it.id for it in ITEMS]
    c = client([
        {"items": [{"id": ids[0], "section": "models", "score": 5, "tags": ["Open-Weight"]},
                   {"id": ids[1], "section": "agents", "score": 4},
                   {"id": ids[2], "section": "skip", "score": 1},
                   {"id": "unknown", "section": "news", "score": 5}]},
    ], batch_size=25)
    result = triage_items(ITEMS, c)
    assert result[ids[0]].score == 5 and result[ids[0]].tags == ["open-weight"]
    assert result[ids[1]].section == "agents"
    assert result[ids[2]].section == "skip"

    failing = client([ValueError("bad")] * 4)
    fallback = triage_items(ITEMS, failing)
    assert fallback[ids[1]] == heuristic_triage(ITEMS[1])


def test_build_feed_offline_uses_source_text():
    tri = {it.id: heuristic_triage(it) for it in ITEMS}
    feed = build_feed(ITEMS, tri, None, date(2026, 12, 13), {"fetched": 3})
    assert feed["mode"] == "offline"
    assert [s["key"] for s in feed["sections"]] == ["models", "tools"]
    model_entry = feed["sections"][0]["entries"][0]
    assert "acme/model-z:free" in model_entry["try"]
    assert feed["top"] and feed["stats"]["fetched"] == 3
    json.dumps(feed)  # must be JSON-serializable


def test_build_feed_with_llm_writes_entries_overview_and_tip():
    ids = [it.id for it in ITEMS]
    tri = triage_items(ITEMS, None)

    def section_reply(body):
        items = json.loads(body["messages"][1]["content"].split("\n", 1)[1])
        return {"entries": [{"id": it["id"], "headline": f"H {it['title']}", "what": "W",
                             "why": "Y", "try": "T"} for it in items]}

    c = client([section_reply, section_reply,
                {"overview": "Big day.", "top": [ids[1], "bogus"],
                 "tip": {"title": "Pin your agent's tools", "body": "Do this.", "based_on": ids[1]}}])
    feed = build_feed(ITEMS, tri, c, date(2026, 12, 13))
    assert feed["mode"] == "llm"
    assert feed["overview"] == "Big day."
    assert feed["top"] == [ids[1]]
    assert feed["tip"]["based_on"] == ids[1]
    entry = feed["sections"][0]["entries"][0]
    assert entry["headline"].startswith("H ") and entry["why"] == "Y"
    assert feed["stats"]["llm_calls"] == 3
