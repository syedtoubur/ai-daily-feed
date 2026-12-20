"""Source definitions and one fetch function per source type.

Each function takes the source's config, the cut-off time and a fetcher, and
returns Items. Adding a new kind of source means adding one function here and
one entry in SOURCE_TYPES; adding another feed of a known kind is only a line
in sources.toml.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from importlib import resources
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote, urlencode

from .feeds import parse_feed
from .http import Fetcher, get_json
from .models import Item
from .text import iso, parse_date, shorten, strip_html


@dataclass
class Source:
    name: str
    type: str
    url: str = ""
    hint: str = ""                 # suggested section: news, models, local, tools, agents, papers
    max_items: int = 30
    enabled: bool = True
    why: str = ""                  # one line on why the source is in the list (shown by check-sources)
    options: dict[str, Any] = field(default_factory=dict)


def load_sources(path: str | Path | None = None) -> list[Source]:
    """Read sources.toml. With no path, use the defaults shipped with the package."""
    if path is None:
        raw = resources.files("ai_daily_feed").joinpath("default_sources.toml").read_bytes()
    else:
        raw = Path(path).read_bytes()
    data = tomllib.loads(raw.decode("utf-8"))
    known = {"name", "type", "url", "hint", "max_items", "enabled", "why"}
    out = []
    for entry in data.get("source", []):
        opts = {k: v for k, v in entry.items() if k not in known}
        base = {k: v for k, v in entry.items() if k in known}
        out.append(Source(**base, options=opts))
    return out


def _recent(dt: datetime | None, since: datetime) -> bool:
    # Items without a date are kept; the SQLite store makes sure they show only once.
    return dt is None or dt >= since


# --- RSS / Atom -----------------------------------------------------------------

def fetch_rss(src: Source, since: datetime, fetch: Fetcher) -> list[Item]:
    items = []
    for entry in parse_feed(fetch(src.url)):
        dt = parse_date(entry.published)
        if not _recent(dt, since):
            continue
        items.append(Item(
            source=src.name, title=strip_html(entry.title), url=entry.link.strip(),
            published=iso(dt), summary=shorten(strip_html(entry.summary)),
            author=entry.author, hint=src.hint,
        ))
    return items[: src.max_items]


# --- Hugging Face ---------------------------------------------------------------

def fetch_hf_trending(src: Source, since: datetime, fetch: Fetcher) -> list[Item]:
    """Trending models. Old models can trend too, so only models created in the
    last `max_age_days` days are kept: the point is what is new."""
    limit = src.options.get("limit", 50)
    url = src.url or (
        "https://huggingface.co/api/models?sort=trendingScore&direction=-1"
        f"&limit={limit}&expand[]=downloads&expand[]=likes&expand[]=pipeline_tag"
        "&expand[]=createdAt&expand[]=tags"
    )
    max_age = timedelta(days=src.options.get("max_age_days", 21))
    cutoff = datetime.now(timezone.utc) - max_age
    items = []
    for m in get_json(url, fetch):
        created = parse_date(m.get("createdAt"))
        if created and created < cutoff:
            continue
        tags = [t for t in m.get("tags", []) if not t.startswith(("region:", "license:", "arxiv:"))]
        licence = next((t.split(":", 1)[1] for t in m.get("tags", []) if t.startswith("license:")), "")
        items.append(Item(
            source=src.name, title=m["id"], url=f"https://huggingface.co/{m['id']}",
            published=iso(created), hint=src.hint,
            summary=shorten(f"{m.get('pipeline_tag') or 'model'}; tags: {', '.join(tags[:12])}"),
            signals={"likes": m.get("likes", 0), "downloads": m.get("downloads", 0),
                     "trending": m.get("trendingScore"), "license": licence},
        ))
    return items[: src.max_items]


def fetch_hf_papers(src: Source, since: datetime, fetch: Fetcher) -> list[Item]:
    """Hugging Face Daily Papers, a community-curated short list of new papers."""
    url = src.url or f"https://huggingface.co/api/daily_papers?limit={src.options.get('limit', 50)}"
    items = []
    for entry in get_json(url, fetch):
        paper = entry.get("paper", entry)
        dt = parse_date(entry.get("publishedAt") or paper.get("publishedAt"))
        if not _recent(dt, since - timedelta(days=1)):
            continue
        pid = paper.get("id", "")
        items.append(Item(
            source=src.name, title=paper.get("title") or entry.get("title", ""),
            url=f"https://huggingface.co/papers/{pid}", published=iso(dt), hint=src.hint,
            summary=shorten(strip_html(paper.get("summary", "")), 500),
            signals={"upvotes": paper.get("upvotes", 0), "comments": entry.get("numComments", 0)},
        ))
    items.sort(key=lambda it: it.signals.get("upvotes", 0), reverse=True)
    return items[: src.max_items]


# --- OpenRouter -----------------------------------------------------------------

def _price_per_million(value: Any) -> float | None:
    try:
        return round(float(value) * 1_000_000, 4)
    except (TypeError, ValueError):
        return None


def fetch_openrouter_models(src: Source, since: datetime, fetch: Fetcher) -> list[Item]:
    """Models newly listed on OpenRouter, with price and whether a free variant exists.
    This turns "which new models can I call today" into data, not guesswork."""
    data = get_json(src.url or "https://openrouter.ai/api/v1/models", fetch)
    models = data.get("data", [])
    free_bases = {m["id"].removesuffix(":free") for m in models if m["id"].endswith(":free")}
    items = []
    for m in models:
        created = parse_date(m.get("created"))
        if created is None or created < since or m["id"].endswith(":free"):
            continue
        pricing = m.get("pricing", {})
        items.append(Item(
            source=src.name, title=m.get("name") or m["id"],
            url=f"https://openrouter.ai/{m['id']}", published=iso(created), hint=src.hint,
            summary=shorten(strip_html(m.get("description", "")), 500),
            signals={
                "model_id": m["id"],
                "context": m.get("context_length"),
                "usd_per_m_input": _price_per_million(pricing.get("prompt")),
                "usd_per_m_output": _price_per_million(pricing.get("completion")),
                "free_variant": m["id"] in free_bases,
                "open_weight": m.get("is_open_weight"),
            },
        ))
    return items[: src.max_items]


# --- Hacker News ----------------------------------------------------------------

DEFAULT_HN_KEYWORDS = [
    "ai", "llm", "llms", "gpt", "claude", "gemini", "llama", "qwen", "mistral", "deepseek",
    "openai", "anthropic", "agent", "agents", "agentic", "mcp", "rag", "transformer",
    "diffusion", "model", "models", "inference", "fine-tuning", "finetuning", "embedding",
    "ollama", "copilot", "cursor", "chatbot", "neural", "machine learning", "prompt",
]


def _matches_keywords(text: str, keywords: list[str]) -> bool:
    words = set(re.findall(r"[a-z0-9][a-z0-9\-]*", text.lower()))
    low = text.lower()
    return any((k in words) if " " not in k else (k in low) for k in keywords)


def fetch_hn(src: Source, since: datetime, fetch: Fetcher) -> list[Item]:
    """Hacker News stories above a points threshold, filtered to AI topics.
    One request gets the day's popular stories; the keyword filter runs locally."""
    min_points = src.options.get("min_points", 60)
    keywords = src.options.get("keywords", DEFAULT_HN_KEYWORDS)
    params = {
        "tags": "story",
        "hitsPerPage": 200,
        "numericFilters": f"created_at_i>{int(since.timestamp())},points>={min_points}",
    }
    url = src.url or f"https://hn.algolia.com/api/v1/search_by_date?{urlencode(params)}"
    items = []
    for hit in get_json(url, fetch).get("hits", []):
        title = hit.get("title") or ""
        if not title or not _matches_keywords(title, keywords):
            continue
        discussion = f"https://news.ycombinator.com/item?id={hit['objectID']}"
        items.append(Item(
            source=src.name, title=title, url=hit.get("url") or discussion,
            published=iso(parse_date(hit.get("created_at_i"))), author=hit.get("author", ""),
            hint=src.hint,
            signals={"points": hit.get("points", 0), "comments": hit.get("num_comments", 0),
                     "discussion": discussion},
        ))
    items.sort(key=lambda it: it.signals["points"], reverse=True)
    return items[: src.max_items]


# --- GitHub ---------------------------------------------------------------------

def fetch_github(src: Source, since: datetime, fetch: Fetcher) -> list[Item]:
    """New repositories on AI topics that are already gaining stars.
    GitHub search can't OR topics reliably, so there is one request per topic
    (unauthenticated search allows 10 requests a minute, plenty for a daily run)."""
    topics = src.options.get("topics", ["llm", "ai-agents", "mcp"])
    min_stars = src.options.get("min_stars", 30)
    days = src.options.get("created_within_days", 14)
    created = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
    by_name: dict[str, Item] = {}
    for topic in topics:
        q = f"topic:{topic} created:>{created} stars:>={min_stars}"
        url = f"https://api.github.com/search/repositories?q={quote(q)}&sort=stars&order=desc&per_page=30"
        for repo in get_json(url, fetch).get("items", []):
            if repo["full_name"] in by_name:
                continue
            by_name[repo["full_name"]] = Item(
                source=src.name, title=repo["full_name"], url=repo["html_url"],
                published=iso(parse_date(repo.get("created_at"))), hint=src.hint,
                summary=shorten(repo.get("description") or "", 400),
                signals={"stars": repo.get("stargazers_count", 0), "language": repo.get("language"),
                         "topics": repo.get("topics", [])[:8]},
            )
    items = sorted(by_name.values(), key=lambda it: it.signals["stars"], reverse=True)
    return items[: src.max_items]


SOURCE_TYPES: dict[str, Callable[[Source, datetime, Fetcher], list[Item]]] = {
    "rss": fetch_rss,
    "hf_trending": fetch_hf_trending,
    "hf_papers": fetch_hf_papers,
    "openrouter_models": fetch_openrouter_models,
    "hn": fetch_hn,
    "github": fetch_github,
}
