"""Stage 5: write the feed.

Two kinds of call:
1. One call per section turns the best items into entries: a headline, what it
   is, why it matters, and how to try it.
2. One final call reads all the headlines and writes a two-sentence overview of
   the day, picks the top stories, and gives one practical agent tip.

Why per section: each call stays small (fits free models' limits) and a failed
call only costs that section its polish, not the whole feed.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

from .llm import LLMClient
from .models import Item
from .sections import MAX_PER_SECTION, SECTION_TITLES, SECTIONS
from .text import shorten
from .triage import Triage, heuristic_score

SCHEMA_VERSION = 1

WRITER_SYSTEM = """You write entries for a daily AI feed read by a practical AI engineer.
Section: {title} ({desc})

For each item write:
- headline: at most 12 words, plain and specific (name the model/tool).
- what: one or two sentences on what it is.
- why: one sentence on why it matters to someone building with AI.
- try: one short, concrete first step (a command, a model id, or where to try it), or "" if unclear.

Use only facts present in the item. Do not invent numbers, prices, benchmarks or commands.
Reply with JSON only:
{{"entries": [{{"id": "<id>", "headline": "...", "what": "...", "why": "...", "try": "..."}}]}}"""

EDITOR_SYSTEM = """You are the editor of a daily AI feed for a practical AI engineer.
Given today's headlines by section:
- overview: two sentences on what mattered most today.
- top: the ids of the 3 to 5 most important entries, most important first.
- tip: one practical tip for using AI agents or coding agents effectively, grounded in
  today's "Using AI agents" or "Tools & repos" entries when possible: {{"title": "...", "body": "two or three sentences", "based_on": "<id or empty>"}}.
Use only what the headlines support. Reply with JSON only:
{{"overview": "...", "top": ["<id>", ...], "tip": {{"title": "...", "body": "...", "based_on": "..."}}}}"""


def _rank_key(item: Item, tri: Triage) -> tuple:
    return (tri.score, len(item.also_in), heuristic_score(item))


def _offline_try(item: Item) -> str:
    s = item.signals
    if s.get("model_id"):
        free = f" (free variant: {s['model_id']}:free)" if s.get("free_variant") else ""
        return f"Call it on OpenRouter as {s['model_id']}{free}"
    if "huggingface.co/" in item.url and "/papers/" not in item.url:
        return f"Model page: {item.url}"
    if "github.com/" in item.url:
        return f"Repo: {item.url}"
    return ""


def _first_sentences(text: str, limit: int = 220) -> str:
    return shorten(text, limit) if text else ""


def offline_entry(item: Item) -> dict[str, str]:
    return {"headline": item.title, "what": _first_sentences(item.summary), "why": "",
            "try": _offline_try(item)}


def _entry_record(item: Item, tri: Triage, text: dict[str, str]) -> dict[str, Any]:
    return {
        "id": item.id,
        "headline": text.get("headline") or item.title,
        "what": text.get("what", ""),
        "why": text.get("why", ""),
        "try": text.get("try", ""),
        "url": item.url,
        "source": item.source,
        "also_in": item.also_in,
        "published": item.published,
        "score": tri.score,
        "tags": tri.tags,
        "signals": item.signals,
    }


def _write_section(client: LLMClient, key: str, items: list[Item]) -> dict[str, dict[str, str]]:
    desc = next(d for k, _, d in SECTIONS if k == key)
    payload = [{"id": it.id, "source": it.source, "title": it.title, "summary": it.summary,
                "url": it.url, "signals": {k: v for k, v in it.signals.items() if v not in (None, "", [])}}
               for it in items]
    reply = client.chat_json(WRITER_SYSTEM.format(title=SECTION_TITLES[key], desc=desc),
                             "Items:\n" + json.dumps(payload, ensure_ascii=False),
                             client.config.writer_models)
    out = {}
    for row in reply.get("entries", []) if isinstance(reply, dict) else []:
        if isinstance(row, dict) and row.get("id"):
            out[str(row["id"])] = {k: str(row.get(k, "") or "").strip()
                                   for k in ("headline", "what", "why", "try")}
    return out


def build_feed(items: list[Item], triage: dict[str, Triage], client: LLMClient | None,
               feed_date: date, stats: dict[str, Any] | None = None) -> dict[str, Any]:
    """Assemble the day's feed as a plain dict (the JSON schema in AGENTS.md)."""
    stats = dict(stats or {})
    by_section: dict[str, list[Item]] = {k: [] for k, _, _ in SECTIONS}
    for item in items:
        tri = triage[item.id]
        if tri.section in by_section:
            by_section[tri.section].append(item)

    sections = []
    written_sections = 0
    for key, title, _ in SECTIONS:
        chosen = sorted(by_section[key], key=lambda it: _rank_key(it, triage[it.id]), reverse=True)
        chosen = chosen[:MAX_PER_SECTION]
        if not chosen:
            continue
        texts: dict[str, dict[str, str]] = {}
        if client is not None:
            try:
                texts = _write_section(client, key, chosen)
                written_sections += 1
            except Exception:  # noqa: BLE001 - fall back to source text for this section
                texts = {}
        entries = [_entry_record(it, triage[it.id], texts.get(it.id) or offline_entry(it))
                   for it in chosen]
        sections.append({"key": key, "title": title, "entries": entries})

    all_entries = {e["id"]: e for s in sections for e in s["entries"]}
    overview, top_ids, tip = "", [], None
    if client is not None and all_entries:
        listing = {s["title"]: [{"id": e["id"], "headline": e["headline"], "why": e["why"]}
                                for e in s["entries"]] for s in sections}
        try:
            reply = client.chat_json(EDITOR_SYSTEM, json.dumps(listing, ensure_ascii=False),
                                     client.config.writer_models)
            overview = str(reply.get("overview", "")).strip()
            top_ids = [str(i) for i in reply.get("top", []) if str(i) in all_entries][:5]
            raw_tip = reply.get("tip") or {}
            if isinstance(raw_tip, dict) and raw_tip.get("title") and raw_tip.get("body"):
                tip = {"title": str(raw_tip["title"]).strip(), "body": str(raw_tip["body"]).strip(),
                       "based_on": str(raw_tip.get("based_on", "")) if str(raw_tip.get("based_on", "")) in all_entries else ""}
        except Exception:  # noqa: BLE001
            pass
    if not top_ids:
        ranked = sorted(all_entries.values(), key=lambda e: (e["score"], len(e["also_in"])), reverse=True)
        top_ids = [e["id"] for e in ranked[:5]]

    llm_used = client is not None and written_sections > 0
    stats.update({
        "items_in_feed": len(all_entries),
        "llm_calls": client.calls if client else 0,
        "llm_failures": client.failures[-10:] if client else [],
    })
    return {
        "schema_version": SCHEMA_VERSION,
        "date": feed_date.isoformat(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mode": "llm" if llm_used else "offline",
        "models": sorted(client.models_used) if client else [],
        "overview": overview,
        "top": top_ids,
        "tip": tip,
        "sections": sections,
        "stats": stats,
    }
