"""SQLite memory of what has already been shown.

Why SQLite: it ships with Python, is a single file, and survives restarts.
The tool runs once a day and exits, so whatever it must remember between days
has to live on disk.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .dedup import canonical_url, normalize_title, similar_titles
from .models import Item

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id          TEXT PRIMARY KEY,
    url         TEXT NOT NULL,
    title_norm  TEXT NOT NULL,
    source      TEXT NOT NULL,
    first_seen  TEXT NOT NULL,      -- ISO timestamp, UTC
    run_date    TEXT NOT NULL,      -- feed date the item first appeared in
    data        TEXT NOT NULL       -- the full Item as JSON
);
CREATE INDEX IF NOT EXISTS items_run_date ON items(run_date);
CREATE INDEX IF NOT EXISTS items_first_seen ON items(first_seen);

CREATE TABLE IF NOT EXISTS runs (
    run_date    TEXT PRIMARY KEY,
    finished_at TEXT NOT NULL,
    stats       TEXT NOT NULL       -- JSON: counts, errors, model used
);
"""


class Store:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path)
        self.db.executescript(SCHEMA)

    def close(self) -> None:
        self.db.close()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- dedup across days ---------------------------------------------------------

    def filter_new(self, items: list[Item], title_window_days: int = 7) -> list[Item]:
        """Drop items already shown on an earlier day: same canonical link, or a
        very similar title seen within the last week (the same news re-posted)."""
        cutoff = (datetime.now(timezone.utc) - timedelta(days=title_window_days)).isoformat()
        recent_titles = [r[0] for r in self.db.execute(
            "SELECT title_norm FROM items WHERE first_seen >= ?", (cutoff,))]
        fresh = []
        for item in items:
            if self.db.execute("SELECT 1 FROM items WHERE id = ?", (item.id,)).fetchone():
                continue
            title = normalize_title(item.title)
            if any(similar_titles(title, t) for t in recent_titles):
                continue
            fresh.append(item)
        return fresh

    def mark_seen(self, items: list[Item], run_date: date) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.db.executemany(
            "INSERT OR IGNORE INTO items (id, url, title_norm, source, first_seen, run_date, data) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            [(it.id, canonical_url(it.url), normalize_title(it.title), it.source, now,
              run_date.isoformat(), json.dumps(it.to_dict())) for it in items],
        )
        self.db.commit()

    # -- runs -------------------------------------------------------------------

    def record_run(self, run_date: date, stats: dict[str, Any]) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO runs (run_date, finished_at, stats) VALUES (?, ?, ?)",
            (run_date.isoformat(), datetime.now(timezone.utc).isoformat(), json.dumps(stats)),
        )
        self.db.commit()

    def last_run(self) -> tuple[str, str] | None:
        """(run_date, finished_at) of the latest run, used to decide the time window."""
        row = self.db.execute(
            "SELECT run_date, finished_at FROM runs ORDER BY finished_at DESC LIMIT 1").fetchone()
        return (row[0], row[1]) if row else None

    def items_for(self, run_date: date) -> list[Item]:
        rows = self.db.execute("SELECT data FROM items WHERE run_date = ?", (run_date.isoformat(),))
        return [Item.from_dict(json.loads(r[0])) for r in rows]
