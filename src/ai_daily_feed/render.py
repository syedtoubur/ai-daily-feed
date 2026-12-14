"""Stage 6: write the feed to disk.

Three outputs, each for a different reader:
- JSON  (feeds/YYYY-MM-DD.json, latest.json): for coding agents, scripts and other LLMs.
- Markdown (feeds/YYYY-MM-DD.md): for reading in an editor or pasting into a chat.
- HTML  (feeds/YYYY-MM-DD.html, index.html, archive.html): a page that opens in any
  browser with no server, with an archive of past days.

Why static files: nothing has to keep running after the daily job exits.
"""

from __future__ import annotations

import json
from html import escape
from pathlib import Path
from typing import Any

SIGNAL_LABELS = [
    ("stars", "★ {:,}"), ("points", "▲ {:,} points"), ("upvotes", "▲ {:,} upvotes"),
    ("likes", "♥ {:,}"), ("downloads", "⬇ {:,}"), ("context", "{:,} ctx"),
]


def signal_chips(signals: dict[str, Any]) -> list[str]:
    chips = []
    for key, fmt in SIGNAL_LABELS:
        value = signals.get(key)
        if isinstance(value, (int, float)) and value > 0:
            chips.append(fmt.format(value))
    if signals.get("free_variant"):
        chips.append("free on OpenRouter")
    price_in, price_out = signals.get("usd_per_m_input"), signals.get("usd_per_m_output")
    if isinstance(price_in, (int, float)) and isinstance(price_out, (int, float)) and (price_in or price_out):
        chips.append(f"${price_in:g} / ${price_out:g} per M tokens")
    if signals.get("license"):
        chips.append(str(signals["license"]))
    return chips


def _entry_index(feed: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {e["id"]: e for s in feed["sections"] for e in s["entries"]}


# --- JSON -------------------------------------------------------------------------

def write_json(feed: dict[str, Any], out_dir: Path) -> Path:
    feeds = out_dir / "feeds"
    feeds.mkdir(parents=True, exist_ok=True)
    text = json.dumps(feed, ensure_ascii=False, indent=2)
    path = feeds / f"{feed['date']}.json"
    path.write_text(text, encoding="utf-8")
    (out_dir / "latest.json").write_text(text, encoding="utf-8")
    return path


# --- Markdown ---------------------------------------------------------------------

def to_markdown(feed: dict[str, Any]) -> str:
    entries = _entry_index(feed)
    lines = [f"# AI daily feed: {feed['date']}", ""]
    if feed.get("overview"):
        lines += [feed["overview"], ""]
    if feed.get("top"):
        lines.append("## Top stories")
        for eid in feed["top"]:
            e = entries[eid]
            lines.append(f"- [{e['headline']}]({e['url']}) ({e['source']})")
        lines.append("")
    tip = feed.get("tip")
    if tip:
        lines += [f"> **Agent tip: {tip['title']}**  ", f"> {tip['body']}", ""]
    for section in feed["sections"]:
        lines += [f"## {section['title']}", ""]
        for e in section["entries"]:
            meta = [e["source"]] + (["also in " + ", ".join(e["also_in"])] if e["also_in"] else [])
            meta += signal_chips(e["signals"])
            lines.append(f"### [{e['headline']}]({e['url']})")
            lines.append(f"*{' · '.join(meta)}*")
            lines.append("")
            if e["what"]:
                lines.append(e["what"])
            if e["why"]:
                lines.append(f"**Why it matters:** {e['why']}")
            if e["try"]:
                lines.append(f"**Try it:** {e['try']}")
            lines.append("")
    stats = feed.get("stats", {})
    lines += ["---", f"_Generated {feed['generated_at']} · mode: {feed['mode']}"
              + (f" · models: {', '.join(feed['models'])}" if feed.get("models") else "")
              + f" · {stats.get('items_in_feed', 0)} items_"]
    return "\n".join(lines).rstrip() + "\n"


def write_markdown(feed: dict[str, Any], out_dir: Path) -> Path:
    feeds = out_dir / "feeds"
    feeds.mkdir(parents=True, exist_ok=True)
    path = feeds / f"{feed['date']}.md"
    path.write_text(to_markdown(feed), encoding="utf-8")
    return path


# --- HTML -------------------------------------------------------------------------

CSS = """
:root{--bg:#fafaf9;--card:#fff;--text:#1c1917;--muted:#78716c;--line:#e7e5e4;--accent:#4f46e5;--chip:#f5f5f4;--tip:#eef2ff}
@media (prefers-color-scheme:dark){:root{--bg:#0c0a09;--card:#1c1917;--text:#f5f5f4;--muted:#a8a29e;--line:#292524;--accent:#818cf8;--chip:#292524;--tip:#1e1b4b}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:860px;margin:0 auto;padding:24px 16px 64px}
header h1{font-size:1.6rem;margin:0 0 4px}header .date{color:var(--muted)}
nav.days{display:flex;gap:12px;flex-wrap:wrap;margin:8px 0 16px;font-size:.9rem}
nav.sections{position:sticky;top:0;background:var(--bg);padding:8px 0;border-bottom:1px solid var(--line);display:flex;gap:8px;flex-wrap:wrap;z-index:2}
nav.sections a{font-size:.85rem;padding:4px 10px;border-radius:999px;background:var(--chip);color:var(--text);text-decoration:none}
a{color:var(--accent)}
.overview{font-size:1.1rem;margin:16px 0}
.top ol{padding-left:20px}.top li{margin:4px 0}
.tip{background:var(--tip);border-radius:12px;padding:14px 16px;margin:20px 0}.tip strong{display:block;margin-bottom:4px}
section h2{margin:32px 0 8px;font-size:1.25rem}
.entry{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;margin:10px 0}
.entry h3{margin:0 0 4px;font-size:1.05rem}.entry h3 a{color:var(--text);text-decoration:none}.entry h3 a:hover{color:var(--accent)}
.meta{color:var(--muted);font-size:.82rem;display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.chip{background:var(--chip);border-radius:6px;padding:1px 7px}
.entry p{margin:8px 0 0}.label{font-weight:600}
.try code{background:var(--chip);padding:1px 5px;border-radius:5px;font-size:.88rem;word-break:break-word}
.tags{margin-top:8px;display:flex;gap:6px;flex-wrap:wrap}.tags span{font-size:.75rem;color:var(--muted)}
footer{margin-top:40px;color:var(--muted);font-size:.82rem;border-top:1px solid var(--line);padding-top:12px}
.archive li{margin:10px 0}.archive .ov{color:var(--muted);font-size:.9rem}
"""


def _page(title: str, body: str) -> str:
    return (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{escape(title)}</title><style>{CSS}</style></head>"
            f"<body><div class=\"wrap\">{body}</div></body></html>")


def _entry_html(e: dict[str, Any], prefix: str) -> str:
    meta = [f"<span>{escape(e['source'])}</span>"]
    if e["also_in"]:
        meta.append(f"<span>also in {escape(', '.join(e['also_in']))}</span>")
    meta += [f"<span class=\"chip\">{escape(c)}</span>" for c in signal_chips(e["signals"])]
    parts = [f"<article class=\"entry\" id=\"{prefix}{escape(e['id'])}\">",
             f"<h3><a href=\"{escape(e['url'])}\" target=\"_blank\" rel=\"noopener\">{escape(e['headline'])}</a></h3>",
             f"<div class=\"meta\">{' · '.join(meta)}</div>"]
    if e["what"]:
        parts.append(f"<p>{escape(e['what'])}</p>")
    if e["why"]:
        parts.append(f"<p><span class=\"label\">Why it matters:</span> {escape(e['why'])}</p>")
    if e["try"]:
        parts.append(f"<p class=\"try\"><span class=\"label\">Try it:</span> <code>{escape(e['try'])}</code></p>")
    if e["tags"]:
        parts.append("<div class=\"tags\">" + "".join(f"<span>#{escape(t)}</span>" for t in e["tags"]) + "</div>")
    parts.append("</article>")
    return "".join(parts)


def to_html(feed: dict[str, Any], prev_date: str | None = None, next_date: str | None = None,
            link_prefix: str = "") -> str:
    """link_prefix lets index.html (in the output root) link into feeds/."""
    entries = _entry_index(feed)
    days = [f"<a href=\"{link_prefix}archive.html\">All days</a>"]
    if prev_date:
        days.insert(0, f"<a href=\"{link_prefix}{prev_date}.html\">← {prev_date}</a>")
    if next_date:
        days.append(f"<a href=\"{link_prefix}{next_date}.html\">{next_date} →</a>")
    body = [f"<header><h1>AI daily feed</h1><div class=\"date\">{escape(feed['date'])}</div></header>",
            f"<nav class=\"days\">{''.join(days)}</nav>"]
    body.append("<nav class=\"sections\">" + "".join(
        f"<a href=\"#{escape(s['key'])}\">{escape(s['title'])} ({len(s['entries'])})</a>"
        for s in feed["sections"]) + "</nav>")
    if feed.get("overview"):
        body.append(f"<p class=\"overview\">{escape(feed['overview'])}</p>")
    if feed.get("top"):
        body.append("<div class=\"top\"><h2>Top stories</h2><ol>" + "".join(
            f"<li><a href=\"#e-{escape(eid)}\">{escape(entries[eid]['headline'])}</a></li>"
            for eid in feed["top"]) + "</ol></div>")
    tip = feed.get("tip")
    if tip:
        body.append(f"<div class=\"tip\"><strong>Agent tip: {escape(tip['title'])}</strong>{escape(tip['body'])}</div>")
    for s in feed["sections"]:
        body.append(f"<section id=\"{escape(s['key'])}\"><h2>{escape(s['title'])}</h2>"
                    + "".join(_entry_html(e, "e-") for e in s["entries"]) + "</section>")
    stats = feed.get("stats", {})
    errors = stats.get("errors") or {}
    foot = [f"Generated {escape(feed['generated_at'])}", f"mode: {escape(feed['mode'])}"]
    if feed.get("models"):
        foot.append("models: " + escape(", ".join(feed["models"])))
    foot.append(f"{stats.get('items_in_feed', 0)} items from {stats.get('new', '?')} new of {stats.get('fetched', '?')} fetched")
    if errors:
        foot.append("sources that failed today: " + escape(", ".join(sorted(errors))))
    body.append(f"<footer>{' · '.join(foot)}</footer>")
    return _page(f"AI daily feed · {feed['date']}", "".join(body))


def _archive_html(feeds_dir: Path) -> str:
    rows = []
    for path in sorted(feeds_dir.glob("*.json"), reverse=True):
        try:
            feed = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        count = sum(len(s["entries"]) for s in feed.get("sections", []))
        rows.append(f"<li><a href=\"{escape(feed['date'])}.html\">{escape(feed['date'])}</a> · {count} items"
                    + (f"<div class=\"ov\">{escape(feed['overview'])}</div>" if feed.get("overview") else "")
                    + "</li>")
    body = "<header><h1>AI daily feed</h1><div class=\"date\">Archive</div></header><ul class=\"archive\">" + "".join(rows) + "</ul>"
    return _page("AI daily feed · archive", body)


def write_html(feed: dict[str, Any], out_dir: Path) -> Path:
    feeds = out_dir / "feeds"
    feeds.mkdir(parents=True, exist_ok=True)
    dates = sorted(p.stem for p in feeds.glob("*.json"))
    if feed["date"] not in dates:
        dates = sorted(dates + [feed["date"]])
    i = dates.index(feed["date"])
    prev_date = dates[i - 1] if i > 0 else None
    next_date = dates[i + 1] if i + 1 < len(dates) else None
    path = feeds / f"{feed['date']}.html"
    path.write_text(to_html(feed, prev_date, next_date), encoding="utf-8")
    # The previous day's page gets a "next" link now that today exists.
    if prev_date and (feeds / f"{prev_date}.json").exists():
        prev = json.loads((feeds / f"{prev_date}.json").read_text(encoding="utf-8"))
        before = dates[i - 2] if i > 1 else None
        (feeds / f"{prev_date}.html").write_text(to_html(prev, before, feed["date"]), encoding="utf-8")
    (feeds / "archive.html").write_text(_archive_html(feeds), encoding="utf-8")
    if next_date is None:   # newest day: also the front page
        (out_dir / "index.html").write_text(to_html(feed, prev_date, None, link_prefix="feeds/"), encoding="utf-8")
    return path


def write_all(feed: dict[str, Any], out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    return {"json": write_json(feed, out), "markdown": write_markdown(feed, out),
            "html": write_html(feed, out)}
