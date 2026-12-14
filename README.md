# ai-daily-feed

**A lightweight daily AI news feed that runs on any PC.** Once a day it reads the best AI sources, drops anything you've already seen, ranks and summarizes the rest with a free LLM, and writes an organized feed: new models, free and local models, tools, agent techniques, research and news.

- **No GPU, no server, no dependencies.** Pure Python standard library. Runs in seconds on a laptop with 8 GB of RAM, then exits.
- **Free to run.** Uses OpenRouter's free models by default; works with any OpenAI-compatible endpoint (Ollama, LM Studio, Groq, vLLM) by changing one line.
- **Organized, not a stream.** Sections you can act on, each entry with *what it is*, *why it matters* and *how to try it*, plus the day's top stories and one agent tip.
- **Built for people and agents.** A browsable HTML page with an archive, Markdown, and a documented JSON schema that coding agents can read ([AGENTS.md](AGENTS.md)).
- **Never breaks the morning.** A failed source or a rate-limited model is skipped; with no model at all, the feed is still built from source text and public signals.

See a sample: [Markdown](examples/output/feeds/2026-12-13.md) · [JSON](examples/output/latest.json) · HTML (`examples/output/index.html`, open it in a browser). The sample uses made-up items.

## Quick start

Requires Python 3.11 or newer.

```bash
git clone https://github.com/syedtoubur/ai-daily-feed
cd ai-daily-feed
pip install .

aifeed init        # creates ~/.ai-daily-feed with config.toml, sources.toml and .env
# put your free OpenRouter key in ~/.ai-daily-feed/.env  (https://openrouter.ai/keys)
aifeed run --open  # builds today's feed and opens it in your browser
```

On Windows the folder is `C:\Users\<you>\.ai-daily-feed`. Without a key the tool still runs in offline mode.

| Command | What it does |
|---|---|
| `aifeed run` | Build today's feed. Skips if it already exists (`--force` rebuilds, `--offline` skips the LLM). |
| `aifeed open` | Open the newest feed in the browser. |
| `aifeed show` | Print a feed as Markdown or JSON (`--format json`, `--section agents`, `--date`). |
| `aifeed check-sources` | Fetch every source once and report which work. |
| `aifeed models` | List the free models OpenRouter offers today, newest first. |
| `aifeed schedule install` | Run it every day at 09:00 (`--time 07:30` to change, `--dry-run` to preview, `remove` to undo). |

## Run it every day

```bash
aifeed schedule install            # daily at 09:00
```

- **Windows:** creates a Task Scheduler task with *start when available*, so if the PC was off at 9 it runs as soon as it's back on. It uses `pythonw.exe`, so no window pops up, and writes progress to `~/.ai-daily-feed/data/run.log`.
- **Linux and macOS:** prints two cron lines (daily, and 5 minutes after boot) for you to add with `crontab -e`.

`aifeed run` skips when today's feed already exists, so an extra start never does extra work or spends extra model calls.

## How it works

```
sources.toml ──► fetch ──► dedup ──► triage (LLM) ──► write (LLM) ──► render
                 feeds &    SQLite     section +        headline, what,    HTML + archive,
                 JSON APIs  memory     score 1-5        why, try; overview Markdown, JSON
```

Each stage, and why it is built that way:

1. **Fetch** (`sources.py`, `feeds.py`, `fetch.py`). Only RSS/Atom feeds and public JSON APIs, no HTML scraping, so sources rarely break and need no keys. Sources run in parallel threads (the work is waiting on the network), and errors are collected per source instead of stopping the run.
2. **Normalize** (`models.py`). Every source becomes one `Item` record, so nothing downstream cares where an item came from.
3. **Dedup** (`dedup.py`, `store.py`). Two layers, cheapest first: canonical URLs (tracking parameters, `www.` and trailing slashes removed), then title similarity with `difflib`. Within a run, duplicates are merged and the other sources are kept in `also_in`, because a story that appears in several places is more likely to matter. Across days, a small SQLite file remembers what was shown.
4. **Triage** (`triage.py`). A free model reads items 25 at a time and assigns a section and a 1-5 importance score. Batching keeps a whole day to roughly 10-15 calls, well inside OpenRouter's free limit of 50 requests a day. If a batch fails, those items keep a score computed from public signals (stars, points, likes, upvotes).
5. **Write** (`compose.py`). One call per section turns the best items (up to 8) into entries; one final call writes the overview, picks the top stories and gives an agent tip. The prompts say to use only facts present in the items. Small calls fit free models' limits, and a failed call costs one section its polish, not the feed.
6. **Render** (`render.py`). Static files only, so nothing keeps running: a page per day with light and dark themes, an archive and previous/next links; Markdown; and JSON with a versioned schema.

The LLM client (`llm.py`) speaks the OpenAI chat format over `urllib`, tries a list of models in order, waits once on a 429, and stops at a per-run call cap.

## Sources

Edit `~/.ai-daily-feed/sources.toml` to add or remove sources; `aifeed check-sources` tests them.

| Source | Kind | Why it's there |
|---|---|---|
| Smol AI News | RSS | Daily roundup of AI Twitter, Discord and Reddit; the best single daily source |
| Simon Willison | Atom | Hands-on posts on new models, tools and using LLMs and agents well |
| Latent Space | RSS | AI engineering and agent practice |
| OpenAI, Google DeepMind, Mistral, Hugging Face blogs | RSS | Official releases and guides |
| OpenRouter new models | API | Newly callable models with price and whether a free variant exists |
| Hugging Face trending | API | New open-weight models people are downloading now |
| Hugging Face Daily Papers | API | A curated short list of papers |
| Hacker News | API | AI launches and discussions developers upvoted |
| GitHub new AI repos | API | New repos on `llm`, `ai-agents`, `mcp` and `local-llm` gaining stars |

## Configuration

`~/.ai-daily-feed/config.toml` (created by `aifeed init`):

```toml
[llm]
base_url = "https://openrouter.ai/api/v1"     # or http://localhost:11434/v1 for Ollama
api_key_env = "OPENROUTER_API_KEY"             # the variable name; the key goes in .env
triage_models = ["openai/gpt-oss-120b:free", "meta-llama/llama-3.3-70b-instruct:free"]
writer_models = ["openai/gpt-oss-120b:free", "meta-llama/llama-3.3-70b-instruct:free"]
max_calls = 40

[run]
lookback_hours = 36
```

Free model names change over time; `aifeed models` shows the current list.

## Development

```bash
pip install -e ".[dev]"
python -m pytest -q
python scripts/make_sample.py     # rebuild examples/output
```

Tests never touch the network: sources receive a `fetch` function and the LLM client a `transport`, so tests pass fakes and saved fixtures.

## Roadmap

- Optional MCP server so coding agents can query the feed directly.
- Optional phone notification with the day's top stories.
