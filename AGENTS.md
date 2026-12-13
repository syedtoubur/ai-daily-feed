# AGENTS.md

Notes for coding agents and LLMs that read this repository or its output.

## Reading the feed

After a run, the feed lives in the settings folder (default `~/.ai-daily-feed`, or `$AIFEED_HOME`):

| Path | What |
|---|---|
| `output/latest.json` | The newest feed (JSON, schema below) |
| `output/feeds/YYYY-MM-DD.json` | Each day's feed |
| `output/feeds/YYYY-MM-DD.md` | The same day as Markdown |
| `output/index.html` | Human page for the newest day |

From a shell, without knowing the path:

```bash
aifeed show                       # newest feed as Markdown
aifeed show --format json         # newest feed as JSON
aifeed show --section agents      # one section only
aifeed show --date 2026-12-13
```

## JSON schema (schema_version 1)

```jsonc
{
  "schema_version": 1,
  "date": "2026-12-13",                 // the feed's day (local date of the run)
  "generated_at": "2026-12-13T03:00:12Z",
  "mode": "llm",                        // "llm", or "offline" when no model was reachable
  "models": ["openai/gpt-oss-120b:free"],
  "overview": "Two sentences on the day.",
  "top": ["<entry id>", "..."],         // most important entries, in order
  "tip": {"title": "...", "body": "...", "based_on": "<entry id or empty>"},   // or null
  "sections": [
    {
      "key": "models",                  // models | local | tools | agents | papers | news
      "title": "New models",
      "entries": [
        {
          "id": "3f9c0a1b2c3d4e5f",     // stable: hash of the canonical URL
          "headline": "...",
          "what": "...",                // what it is
          "why": "...",                 // why it matters (empty in offline mode)
          "try": "...",                 // a first step, or ""
          "url": "https://...",
          "source": "Hacker News",
          "also_in": ["Simon Willison"],// other sources that carried the same story
          "published": "2026-12-12T08:30:00Z",   // or null
          "score": 4,                   // 1..5 importance
          "tags": ["coding", "mcp"],
          "signals": {"stars": 2300}    // raw source data: stars, points, likes, prices, model_id...
        }
      ]
    }
  ],
  "stats": {"fetched": 214, "new": 63, "items_in_feed": 31, "errors": {"<source>": "<error>"},
            "llm_calls": 12, "llm_failures": []}
}
```

## Working on the code

- Runtime code uses the **Python standard library only** (3.11+). Do not add dependencies.
- Run the tests: `python -m pytest -q`. Tests never use the network; sources take a `fetch`
  function and the LLM client takes a `transport`, so tests pass fakes.
- Pipeline: `sources.py` (fetch) → `dedup.py` / `store.py` → `triage.py` → `compose.py` → `render.py`,
  wired together in `pipeline.py`; `cli.py` is the entry point.
- Add a feed of a known kind: one `[[source]]` block in `default_sources.toml`.
  Add a new kind of source: one function in `sources.py` plus an entry in `SOURCE_TYPES`, with a test.
- The JSON schema above is a public contract. If you change it, bump `SCHEMA_VERSION` in `compose.py`
  and update this file.
