"""The daily run, start to finish: fetch, dedup, triage, write, render.

Why "run once and exit": the job has nothing to do between days, so a
scheduler starting it is lighter than a process that sits in memory all day.
Why "skip if today's feed exists": the scheduler can then start it both at a
fixed time and at login. Whichever comes first does the work; the other exits.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .compose import build_feed
from .config import Settings
from .fetch import fetch_all
from .http import Fetcher, get
from .llm import LLMClient, Transport
from .render import write_all
from .sources import load_sources
from .store import Store
from .triage import triage_items

log = logging.getLogger("ai_daily_feed")


@dataclass
class RunResult:
    status: str                      # "done" | "skipped"
    feed: dict[str, Any] | None
    paths: dict[str, Path]
    message: str


def _since(store: Store, lookback_hours: int) -> datetime:
    now = datetime.now(timezone.utc)
    last = store.last_run()
    if last:
        finished = datetime.fromisoformat(last[1])
        # Overlap by two hours so nothing posted during the last run is missed;
        # the store removes anything already shown. Never look back more than a week.
        return max(finished - timedelta(hours=2), now - timedelta(days=7))
    return now - timedelta(hours=lookback_hours)


def run_daily(settings: Settings, *, today: date | None = None, force: bool = False,
              offline: bool = False, fetch: Fetcher | None = None,
              transport: Transport | None = None) -> RunResult:
    today = today or date.today()
    fetch = fetch or get
    out_dir = settings.output_dir
    today_json = out_dir / "feeds" / f"{today.isoformat()}.json"
    if today_json.exists() and not force:
        return RunResult("skipped", None, {"json": today_json},
                         f"Today's feed already exists: {today_json}. Use --force to rebuild it.")

    sources = load_sources(settings.sources_path)
    with Store(settings.db_path) as store:
        since = _since(store, settings.lookback_hours)
        log.info("Fetching %d sources (items since %s)", sum(s.enabled for s in sources), since.isoformat())
        fetched = fetch_all(sources, since, fetch=fetch)
        new_items = store.filter_new(fetched.items)
        # A forced rebuild keeps what today's earlier run already took in.
        items = (store.items_for(today) + new_items) if force else new_items
        log.info("Fetched %d, %d new, %d source errors", len(fetched.items), len(new_items), len(fetched.errors))

        client = None
        if not offline and settings.llm.available:
            client = LLMClient(settings.llm, transport=transport)
        elif not offline:
            log.warning("No API key in %s; building the feed without an LLM.", settings.llm.api_key_env)

        triage = triage_items(items, client)
        stats = {"fetched": len(fetched.items), "new": len(items), "by_source": fetched.counts,
                 "errors": fetched.errors, "since": since.strftime("%Y-%m-%dT%H:%M:%SZ")}
        feed = build_feed(items, triage, client, today, stats)
        paths = write_all(feed, out_dir)
        store.mark_seen(new_items, today)
        store.record_run(today, {k: v for k, v in feed["stats"].items() if k != "by_source"})
    return RunResult("done", feed, paths,
                     f"Feed for {today.isoformat()}: {feed['stats']['items_in_feed']} items, mode {feed['mode']}.")
