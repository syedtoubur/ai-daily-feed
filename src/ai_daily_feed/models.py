"""The one record every source is turned into.

Why one shared record: later stages (dedup, LLM triage, rendering) never need to
know whether an item came from an RSS feed or a JSON API.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Item:
    source: str                 # source name from sources.toml, e.g. "Simon Willison"
    title: str
    url: str
    published: str | None = None   # ISO 8601 in UTC, or None when the source gives no date
    summary: str = ""           # plain text, already stripped of HTML and shortened
    author: str = ""
    hint: str = ""              # section hint from the source config, e.g. "models"
    signals: dict[str, Any] = field(default_factory=dict)   # stars, likes, points, price...
    also_in: list[str] = field(default_factory=list)       # other sources that had the same story

    @property
    def id(self) -> str:
        # Imported here to avoid a circular import (dedup imports models).
        from .dedup import canonical_url

        return hashlib.sha1(canonical_url(self.url).encode()).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["id"] = self.id
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Item":
        data = {k: v for k, v in data.items() if k != "id"}
        return cls(**data)
