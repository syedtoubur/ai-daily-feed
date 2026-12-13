"""Build the sample feed in examples/ from made-up items and a scripted LLM.

The items are fictional (Acme, Example Labs) and exist only to show what the
output looks like. Run:  python scripts/make_sample.py
"""

import json
import shutil
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from ai_daily_feed.compose import build_feed  # noqa: E402
from ai_daily_feed.llm import LLMClient, LLMConfig  # noqa: E402
from ai_daily_feed.models import Item  # noqa: E402
from ai_daily_feed.render import write_all  # noqa: E402
from ai_daily_feed.triage import Triage  # noqa: E402

ITEMS = [
    (Item("OpenRouter new models", "Acme: Nova 2", "https://openrouter.ai/acme/nova-2", hint="models",
          signals={"model_id": "acme/nova-2", "free_variant": True, "context": 262144,
                   "usd_per_m_input": 0.3, "usd_per_m_output": 1.2}, also_in=["Hacker News"]),
     Triage("models", 5, ["reasoning", "long-context"]),
     {"headline": "Acme ships Nova 2 with a 256K context and a free tier",
      "what": "Nova 2 is Acme's new general model, listed on OpenRouter with a free variant.",
      "why": "A strong model you can call for free makes it a good default for side projects and agents.",
      "try": "Call acme/nova-2:free on OpenRouter"}),
    (Item("Hugging Face trending", "example-labs/tiny-coder-3b-gguf", "https://huggingface.co/example-labs/tiny-coder-3b-gguf",
          hint="local", signals={"likes": 840, "downloads": 52000, "license": "apache-2.0"}),
     Triage("local", 4, ["coding", "gguf", "cpu"]),
     {"headline": "Tiny Coder 3B runs on a laptop CPU in 4 GB of RAM",
      "what": "A 3-billion-parameter coding model published in GGUF format for llama.cpp and Ollama.",
      "why": "Useful code completion with no GPU and no API bill.",
      "try": "Load the Q4 GGUF file in Ollama or LM Studio"}),
    (Item("GitHub new AI repos", "example/agent-checklist", "https://github.com/example/agent-checklist",
          hint="tools", signals={"stars": 2300, "language": "Python"}),
     Triage("tools", 4, ["agents", "mcp"]),
     {"headline": "agent-checklist: an MCP server that gives coding agents a task list",
      "what": "An MCP server that lets an agent write, tick off and review a plan while it works.",
      "why": "Agents that keep an explicit plan drift less on long tasks.",
      "try": "pip install agent-checklist, then add it to your agent's MCP settings"}),
    (Item("Simon Willison", "Notes on giving agents a test command", "https://example.com/notes/agents-tests",
          hint="agents"),
     Triage("agents", 4, ["coding", "testing"]),
     {"headline": "Give your coding agent one command that runs the tests",
      "what": "A write-up on why agents do better when the repo has a single, fast test command they can run.",
      "why": "The agent can check its own work instead of guessing.",
      "try": "Add a 'how to run tests' line to AGENTS.md"}),
    (Item("Hugging Face Daily Papers", "Self-Refine Loops for Small Models", "https://huggingface.co/papers/0000.00000",
          hint="papers", signals={"upvotes": 64}),
     Triage("papers", 3, ["reasoning"]),
     {"headline": "Small models improve their own answers with a refine loop",
      "what": "A paper on letting a small model critique and rewrite its first answer two or three times.",
      "why": "Cheap models can close part of the gap with larger ones at the cost of a few more calls.",
      "try": ""}),
    (Item("Hacker News", "Example Labs raises a seed round for on-device AI", "https://example.com/news/seed",
          hint="news", signals={"points": 210}),
     Triage("news", 2, []),
     {"headline": "Example Labs raises a seed round for on-device AI",
      "what": "The startup plans to ship small models that run fully on phones.",
      "why": "More money is going into local, private AI.", "try": ""}),
]


def main() -> None:
    items = [i for i, _, _ in ITEMS]
    triage = {i.id: t for i, t, _ in ITEMS}
    texts = {i.id: x for i, _, x in ITEMS}

    def transport(url, headers, body):
        system = body["messages"][0]["content"]
        if "Section:" in system:
            rows = json.loads(body["messages"][1]["content"].split("\n", 1)[1])
            out = {"entries": [{"id": r["id"], **texts[r["id"]]} for r in rows]}
        else:
            out = {"overview": "Acme's Nova 2 brings a free 256K-context model to OpenRouter, and a 3B coding "
                               "model now runs on an ordinary laptop. On the agent side, the theme is giving agents "
                               "explicit plans and one test command.",
                   "top": [items[0].id, items[1].id, items[2].id],
                   "tip": {"title": "Give your agent a plan and a test command",
                           "body": "Before a long task, ask the agent to write its plan to a file and tick items off. "
                                   "Add one command that runs the tests, and tell the agent to run it after each change.",
                           "based_on": items[3].id}}
        return {"choices": [{"message": {"content": json.dumps(out)}}]}

    client = LLMClient(LLMConfig(writer_models=["openai/gpt-oss-120b:free"]), transport=transport)
    feed = build_feed(items, triage, client, date(2026, 12, 13),
                      {"fetched": 214, "new": 63, "errors": {}, "sample": True})
    out = ROOT / "examples" / "output"
    shutil.rmtree(out, ignore_errors=True)
    write_all(feed, out)
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
