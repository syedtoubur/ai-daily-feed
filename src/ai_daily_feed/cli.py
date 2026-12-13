"""Command-line interface: `aifeed <command>`.

    aifeed init            create ~/.ai-daily-feed with config.toml, sources.toml and .env
    aifeed run             build today's feed (skips if it already exists; --force to rebuild)
    aifeed open            open the newest feed in the browser
    aifeed show            print a day's feed as Markdown or JSON (for agents and pipes)
    aifeed check-sources   fetch every source once and report what works
    aifeed models          list the free models OpenRouter offers today
    aifeed schedule install   run it every day at 09:00 (Windows Task Scheduler, or cron lines)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import webbrowser
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import __version__, schedule
from .config import init_home, load_settings
from .fetch import fetch_source
from .http import get_json
from .pipeline import run_daily
from .render import to_markdown
from .sources import load_sources


def _settings(args):
    return load_settings(Path(args.home) if args.home else None)


def cmd_init(args) -> int:
    settings = _settings(args)
    created = init_home(settings.home)
    print(f"Folder: {settings.home}")
    for path in created:
        print(f"  created {path.name}")
    if not created:
        print("  nothing to create; it was already set up")
    print("\nNext: put your OpenRouter key in .env (free at https://openrouter.ai/keys), then run: aifeed run")
    return 0


def cmd_run(args) -> int:
    settings = _settings(args)
    if args.log_file:
        Path(args.log_file).parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(args.log_file, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logging.getLogger().addHandler(handler)
        logging.getLogger().setLevel(logging.INFO)
    today = date.fromisoformat(args.date) if args.date else None
    result = run_daily(settings, today=today, force=args.force, offline=args.offline)
    logging.getLogger("ai_daily_feed").info(result.message)
    print(result.message)
    if result.status == "done":
        print(f"Open: {settings.output_dir / 'index.html'}")
        errors = result.feed["stats"].get("errors") or {}
        for name, err in errors.items():
            print(f"  source failed: {name}: {err}", file=sys.stderr)
    if args.open:
        webbrowser.open((settings.output_dir / "index.html").resolve().as_uri())
    return 0


def cmd_open(args) -> int:
    settings = _settings(args)
    index = settings.output_dir / "index.html"
    if not index.exists():
        print("No feed yet. Run: aifeed run", file=sys.stderr)
        return 1
    webbrowser.open(index.resolve().as_uri())
    return 0


def cmd_show(args) -> int:
    settings = _settings(args)
    path = (settings.output_dir / "feeds" / f"{args.date}.json") if args.date else settings.output_dir / "latest.json"
    if not path.exists():
        print(f"No feed at {path}. Run: aifeed run", file=sys.stderr)
        return 1
    feed = json.loads(path.read_text(encoding="utf-8"))
    if args.section:
        feed["sections"] = [s for s in feed["sections"] if s["key"] == args.section]
    sys.stdout.write(json.dumps(feed, ensure_ascii=False, indent=2) + "\n" if args.format == "json"
                     else to_markdown(feed))
    return 0


def cmd_check_sources(args) -> int:
    settings = _settings(args)
    since = datetime.now(timezone.utc) - timedelta(hours=args.hours)
    failed = 0
    for src in load_sources(settings.sources_path):
        if not src.enabled:
            print(f"  off   {src.name}")
            continue
        try:
            items = fetch_source(src, since)
            print(f"  ok    {src.name}: {len(items)} items in the last {args.hours}h")
        except Exception as exc:  # noqa: BLE001
            failed += 1
            print(f"  FAIL  {src.name}: {type(exc).__name__}: {str(exc)[:120]}")
    return 1 if failed else 0


def cmd_models(args) -> int:
    data = get_json("https://openrouter.ai/api/v1/models")
    models = data.get("data", [])
    if not args.all:
        models = [m for m in models if m["id"].endswith(":free")]
    models.sort(key=lambda m: m.get("created", 0), reverse=True)
    for m in models[: args.limit]:
        created = datetime.fromtimestamp(m.get("created", 0), tz=timezone.utc).date()
        print(f"{m['id']:<60} {m.get('context_length') or '':>8}  {created}")
    return 0


def cmd_schedule(args) -> int:
    settings = _settings(args)
    if args.action == "remove":
        return schedule.remove(dry_run=args.dry_run)
    try:
        time = schedule.validate_time(args.time)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    return schedule.install(time, settings.home, dry_run=args.dry_run)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aifeed", description="A lightweight daily AI news feed.")
    p.add_argument("--version", action="version", version=f"ai-daily-feed {__version__}")
    p.add_argument("--home", help="settings and data folder (default ~/.ai-daily-feed or $AIFEED_HOME)")
    p.add_argument("-v", "--verbose", action="store_true", help="show progress")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create the settings folder").set_defaults(func=cmd_init)

    r = sub.add_parser("run", help="build today's feed")
    r.add_argument("--force", action="store_true", help="rebuild even if today's feed exists")
    r.add_argument("--offline", action="store_true", help="skip the LLM; use source text only")
    r.add_argument("--open", action="store_true", help="open the feed in the browser afterwards")
    r.add_argument("--date", help="feed date to write, YYYY-MM-DD (default: today)")
    r.add_argument("--log-file", help="also write progress to this file (used by the scheduler)")
    r.set_defaults(func=cmd_run)

    sub.add_parser("open", help="open the newest feed in the browser").set_defaults(func=cmd_open)

    s = sub.add_parser("show", help="print a feed as Markdown or JSON")
    s.add_argument("--date", help="YYYY-MM-DD (default: newest)")
    s.add_argument("--format", choices=["md", "json"], default="md")
    s.add_argument("--section", help="only this section: models, local, tools, agents, papers, news")
    s.set_defaults(func=cmd_show)

    c = sub.add_parser("check-sources", help="fetch each source once and report")
    c.add_argument("--hours", type=int, default=48, help="look-back window (default 48)")
    c.set_defaults(func=cmd_check_sources)

    sc = sub.add_parser("schedule", help="run the feed every day (Windows Task Scheduler or cron)")
    sc.add_argument("action", choices=["install", "remove"])
    sc.add_argument("--time", default="09:00", help="daily time, HH:MM (default 09:00)")
    sc.add_argument("--dry-run", action="store_true", help="print what would be set up, change nothing")
    sc.set_defaults(func=cmd_schedule)

    m = sub.add_parser("models", help="list OpenRouter models (free ones by default)")
    m.add_argument("--all", action="store_true", help="include paid models")
    m.add_argument("--limit", type=int, default=40)
    m.set_defaults(func=cmd_models)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(levelname)s %(message)s")
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
