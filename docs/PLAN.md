# ai-daily-feed: build plan

A tool that runs **once a day** on an ordinary PC (no GPU, 8 GB RAM is plenty),
reads the best AI sources, ranks and summarizes what is new with a free LLM,
and writes an organized daily AI feed.

## Goals

- **Lightweight:** Python standard library only at runtime. No GPU, no local model needed.
- **Runs once, then exits:** no server, no background process. The OS scheduler starts it.
- **LLM-agnostic:** any OpenAI-compatible endpoint (OpenRouter free models by default; Ollama or LM Studio by changing one URL).
- **Organized output:** sections, not a list of messages. HTML page with an archive, plus Markdown and JSON.
- **Agent-friendly:** stable JSON schema and an `AGENTS.md`, so coding agents and other LLMs can read the feed.
- **Portfolio quality:** clear README with design rationale, tests, sample output.

## Pipeline

```
sources.toml ──► fetch ──► normalize ──► dedup (SQLite) ──► triage (LLM) ──► write (LLM) ──► render
                 RSS/Atom    Item           seen links,        tag + score      sections,       HTML / MD / JSON
                 JSON APIs   records        title matching     in batches       agent tip
```

| Stage | Why it exists |
|---|---|
| Fetch | Feeds and public JSON APIs only, no HTML scraping, so it rarely breaks and needs no keys. |
| Normalize | Every source becomes one `Item` record, so later stages don't care where it came from. |
| Dedup | A small SQLite file remembers what was already shown; one story from several sites becomes one entry. |
| Triage | A cheap model tags each item (section) and scores importance 1-5, ~20 items per call. |
| Write | A model writes each section from the top items: what it is, why it matters, how to try it. |
| Render | Daily JSON (for agents), Markdown, and an HTML page with an archive of past days. |

## Phases (one branch and pull request each)

1. **Fetch and store:** source config, RSS/Atom and API fetchers, `Item` model, SQLite store with dedup, tests on saved fixtures.
2. **LLM steps:** OpenAI-compatible client (stdlib), triage and section writing, model fallback, offline mode without an LLM.
3. **Output:** JSON schema, Markdown and HTML renderers, archive index.
4. **CLI and agent access:** `aifeed run | check-sources | show | open`, `AGENTS.md`, sample output in `examples/`.
5. **Daily schedule:** `aifeed schedule install` registers a Windows Task Scheduler task at 9 AM with *start when available* (runs as soon as the PC is back on if it was off at 9); prints cron lines for Linux/macOS.

## Defaults agreed (2026-12-13)

- OS: Windows; Task Scheduler at 9 AM with catch-up when the PC was off.
- LLM: OpenRouter free models; local models optional, never required.
- Output: HTML + Markdown + JSON; no phone alert.
- Repo: `ai-daily-feed`, public (portfolio project). A website built on the daily JSON may come later.
- Language: English.
- Agents: any model, plus `AGENTS.md` and JSON. MCP server is a possible later phase.
- Topics: no extras.
