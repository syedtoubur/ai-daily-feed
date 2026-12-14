"""Stage 4: sort items into sections and score them.

Why a separate, cheap pass: most fetched items are noise. Tagging and scoring
~25 items per call costs a handful of requests, and only the best items go on
to the more expensive writing pass.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from .llm import LLMClient
from .models import Item
from .sections import SECTION_KEYS, SECTIONS


@dataclass
class Triage:
    section: str        # one of SECTION_KEYS, or "skip"
    score: int          # 1 (minor) .. 5 (major)
    tags: list[str]


SYSTEM = """You are the editor of a daily AI newsletter for a practical AI engineer who wants to
know which new models, tools and agent techniques are worth their time.

Sections:
{sections}
- skip: off-topic, marketing fluff, duplicates, or nothing new.

For each item, choose one section and an importance score:
5 = major release or must-know, 4 = notable, 3 = useful, 2 = minor, 1 = barely relevant.
Prefer items a practitioner can try today. Add up to 3 short lowercase tags (e.g. "open-weight",
"coding", "rag", "vision", "mcp").

Reply with JSON only, in this shape:
{{"items": [{{"id": "<id>", "section": "<key>", "score": <1-5>, "tags": ["..."]}}]}}"""


def _compact(item: Item) -> dict:
    signals = {k: v for k, v in item.signals.items()
               if k in ("stars", "likes", "points", "upvotes", "free_variant", "usd_per_m_input",
                        "license", "open_weight") and v not in (None, "", 0)}
    data = {"id": item.id, "source": item.source, "title": item.title,
            "summary": item.summary[:300], "hint": item.hint}
    if signals:
        data["signals"] = signals
    if item.also_in:
        data["also_in"] = item.also_in
    return data


def heuristic_score(item: Item) -> int:
    """Score from public signals, used when no LLM is available or a call fails."""
    s = item.signals
    raw = (math.log10(1 + s.get("stars", 0)) + math.log10(1 + s.get("points", 0))
           + math.log10(1 + s.get("likes", 0)) + math.log10(1 + 3 * s.get("upvotes", 0)))
    score = 2 + min(2, int(raw // 1.2)) + min(1, len(item.also_in))
    return max(1, min(5, score))


def heuristic_triage(item: Item) -> Triage:
    section = item.hint if item.hint in SECTION_KEYS else "news"
    return Triage(section=section, score=heuristic_score(item), tags=[])


def triage_items(items: list[Item], client: LLMClient | None) -> dict[str, Triage]:
    """Return a Triage for every item id. Items in a batch whose call fails fall
    back to the heuristic, so a bad call costs quality, never the whole feed."""
    results = {it.id: heuristic_triage(it) for it in items}
    if client is None or not items:
        return results
    system = SYSTEM.format(sections="\n".join(f"- {k}: {d}" for k, _, d in SECTIONS))
    size = client.config.batch_size
    for start in range(0, len(items), size):
        batch = items[start : start + size]
        user = "Items:\n" + json.dumps([_compact(it) for it in batch], ensure_ascii=False)
        try:
            reply = client.chat_json(system, user, client.config.triage_models)
        except Exception:  # noqa: BLE001 - keep the heuristic result for this batch
            continue
        for row in reply.get("items", []) if isinstance(reply, dict) else []:
            item_id = str(row.get("id", ""))
            if item_id not in results:
                continue
            section = row.get("section", "skip")
            if section not in SECTION_KEYS and section != "skip":
                section = results[item_id].section
            try:
                score = max(1, min(5, int(row.get("score", 3))))
            except (TypeError, ValueError):
                score = 3
            tags = [str(t).lower()[:24] for t in row.get("tags", [])][:3]
            results[item_id] = Triage(section=section, score=score, tags=tags)
    return results
