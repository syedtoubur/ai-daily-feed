"""Run every enabled source, in parallel, and collect items and errors.

Why threads: the work is waiting on the network, so a few threads cut a daily
run from about a minute to a few seconds without any extra library.
Why errors are collected, not raised: one broken feed must never stop the feed.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime

from .dedup import merge_duplicates
from .http import Fetcher, get
from .models import Item
from .sources import SOURCE_TYPES, Source


@dataclass
class FetchResult:
    items: list[Item] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)    # items per source
    errors: dict[str, str] = field(default_factory=dict)    # source name -> error


def fetch_source(src: Source, since: datetime, fetch: Fetcher = get) -> list[Item]:
    func = SOURCE_TYPES.get(src.type)
    if func is None:
        raise ValueError(f"unknown source type {src.type!r}")
    return func(src, since, fetch)


def fetch_all(sources: list[Source], since: datetime, fetch: Fetcher = get,
              workers: int = 6) -> FetchResult:
    result = FetchResult()
    active = [s for s in sources if s.enabled]
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {s.name: pool.submit(fetch_source, s, since, fetch) for s in active}
    # Keep config order, so earlier sources win ties in dedup.
    for src in active:
        try:
            items = futures[src.name].result()
        except Exception as exc:  # noqa: BLE001 - one bad source must not stop the run
            result.errors[src.name] = f"{type(exc).__name__}: {exc}"[:300]
            result.counts[src.name] = 0
            continue
        result.counts[src.name] = len(items)
        result.items.extend(items)
    result.items = merge_duplicates(result.items)
    return result
