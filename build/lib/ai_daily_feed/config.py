"""Settings, read from one TOML file.

Everything lives in one folder (default ~/.ai-daily-feed, or $AIFEED_HOME):
    config.toml   settings (this file's format below)
    sources.toml  optional; your own source list (defaults are used without it)
    .env          optional; OPENROUTER_API_KEY=... so the key never sits in config.toml
    data/feed.db  what has already been shown
    output/       the feed: index.html, latest.json, feeds/YYYY-MM-DD.{html,md,json}
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from .llm import LLMConfig

DEFAULT_CONFIG = """# ai-daily-feed settings. Every line is optional.

[llm]
# Any OpenAI-compatible endpoint. Examples:
#   OpenRouter (default): https://openrouter.ai/api/v1
#   Ollama on this PC:    http://localhost:11434/v1
#   LM Studio:            http://localhost:1234/v1
base_url = "https://openrouter.ai/api/v1"
# The *name* of the environment variable (or .env entry) that holds your key.
api_key_env = "OPENROUTER_API_KEY"
# Tried in order. `aifeed models` lists the free models available today.
triage_models = ["openai/gpt-oss-120b:free", "meta-llama/llama-3.3-70b-instruct:free"]
writer_models = ["openai/gpt-oss-120b:free", "meta-llama/llama-3.3-70b-instruct:free"]
max_calls = 40

[run]
# On the first run (or after a long break), look back this many hours.
lookback_hours = 36
"""


@dataclass
class Settings:
    home: Path
    llm: LLMConfig = field(default_factory=LLMConfig)
    lookback_hours: int = 36

    @property
    def config_path(self) -> Path:
        return self.home / "config.toml"

    @property
    def sources_path(self) -> Path | None:
        path = self.home / "sources.toml"
        return path if path.exists() else None

    @property
    def db_path(self) -> Path:
        return self.home / "data" / "feed.db"

    @property
    def output_dir(self) -> Path:
        return self.home / "output"


def default_home() -> Path:
    return Path(os.environ.get("AIFEED_HOME") or Path.home() / ".ai-daily-feed")


def load_dotenv(path: Path) -> None:
    """Minimal .env reader: KEY=value lines. Existing environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_settings(home: Path | None = None) -> Settings:
    home = Path(home) if home else default_home()
    settings = Settings(home=home)
    load_dotenv(home / ".env")
    if settings.config_path.exists():
        data = tomllib.loads(settings.config_path.read_text(encoding="utf-8"))
        llm = data.get("llm", {})
        known = set(LLMConfig.__dataclass_fields__)
        settings.llm = LLMConfig(**{k: v for k, v in llm.items() if k in known})
        settings.lookback_hours = int(data.get("run", {}).get("lookback_hours", 36))
    return settings


def init_home(home: Path | None = None) -> list[Path]:
    """Create the folder with a commented config.toml and sources.toml to edit."""
    from importlib import resources

    home = Path(home) if home else default_home()
    home.mkdir(parents=True, exist_ok=True)
    created = []
    targets = {
        home / "config.toml": DEFAULT_CONFIG,
        home / "sources.toml": resources.files("ai_daily_feed").joinpath("default_sources.toml").read_text(encoding="utf-8"),
        home / ".env": "# Get a free key at https://openrouter.ai/keys\nOPENROUTER_API_KEY=\n",
    }
    for path, text in targets.items():
        if not path.exists():
            path.write_text(text, encoding="utf-8")
            created.append(path)
    return created
