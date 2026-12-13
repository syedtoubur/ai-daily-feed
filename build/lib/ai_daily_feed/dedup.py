"""Duplicate detection.

Two layers, cheapest first:
1. Canonical URL: the same link with tracking parameters, "www." or a trailing
   slash is still the same link.
2. Normalized title similarity: the same story posted by two sites under two
   links ("OpenAI releases X" on a blog and on Hacker News). difflib is in the
   standard library and fast enough for a few hundred items a day.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from .models import Item

_TRACKING = re.compile(r"^(utm_|ref$|ref_|source$|fbclid$|gclid$|mc_)")
TITLE_SIMILARITY = 0.88


def canonical_url(url: str) -> str:
    parts = urlsplit(url.strip())
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    query = urlencode(sorted(
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not _TRACKING.match(k.lower())
    ))
    path = parts.path.rstrip("/") or "/"
    return urlunsplit(("https", host, path, query, ""))


def normalize_title(title: str) -> str:
    title = title.lower()
    title = re.sub(r"^(show hn|ask hn|launch hn)\s*:\s*", "", title)
    title = re.sub(r"[^a-z0-9 ]+", " ", title)
    return re.sub(r"\s+", " ", title).strip()


def similar_titles(a: str, b: str, threshold: float = TITLE_SIMILARITY) -> bool:
    if not a or not b:
        return False
    if a == b:
        return True
    # Very short titles ("Gemma 4") match too easily, so they must be identical.
    if min(len(a), len(b)) < 12:
        return False
    return SequenceMatcher(None, a, b).ratio() >= threshold


def merge_duplicates(items: list[Item]) -> list[Item]:
    """Collapse duplicates within one run. The first item wins; the others are
    recorded in `also_in`, because appearing in several sources is itself a
    signal that a story matters."""
    kept: list[Item] = []
    seen_urls: dict[str, Item] = {}
    kept_titles: list[tuple[str, Item]] = []
    for item in items:
        url = canonical_url(item.url)
        title = normalize_title(item.title)
        match = seen_urls.get(url)
        if match is None:
            match = next((it for t, it in kept_titles if similar_titles(title, t)), None)
        if match is not None:
            if item.source != match.source and item.source not in match.also_in:
                match.also_in.append(item.source)
            continue
        seen_urls[url] = item
        kept_titles.append((title, item))
        kept.append(item)
    return kept
