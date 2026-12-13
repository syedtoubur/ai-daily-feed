"""A minimal client for any OpenAI-compatible chat endpoint.

Why OpenAI-compatible: OpenRouter, Ollama, LM Studio, vLLM, Groq and many more
all speak this format, so switching provider is a change of `base_url`, not of
code. Why not the `openai` package: it is one request type, and staying on the
standard library keeps the tool installable anywhere.

Why a list of models: free models are sometimes rate-limited or retired. The
client tries each model in order and remembers which one answered.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
# Free on OpenRouter as of December 2026. Run `aifeed models` to see today's list.
DEFAULT_TRIAGE_MODELS = ["openai/gpt-oss-120b:free", "meta-llama/llama-3.3-70b-instruct:free"]
DEFAULT_WRITER_MODELS = ["openai/gpt-oss-120b:free", "meta-llama/llama-3.3-70b-instruct:free"]


class LLMError(RuntimeError):
    pass


@dataclass
class LLMConfig:
    base_url: str = DEFAULT_BASE_URL
    api_key_env: str = "OPENROUTER_API_KEY"   # name of the environment variable, never the key itself
    triage_models: list[str] = field(default_factory=lambda: list(DEFAULT_TRIAGE_MODELS))
    writer_models: list[str] = field(default_factory=lambda: list(DEFAULT_WRITER_MODELS))
    temperature: float = 0.2
    timeout: float = 120.0
    max_calls: int = 40          # hard cap per run; OpenRouter's free tier allows 50 a day
    batch_size: int = 25         # items per triage call

    @property
    def api_key(self) -> str:
        return os.environ.get(self.api_key_env, "")

    @property
    def needs_key(self) -> bool:
        # Local servers (Ollama, LM Studio) don't need a key.
        return not re.match(r"https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)", self.base_url)

    @property
    def available(self) -> bool:
        return bool(self.api_key) or not self.needs_key


# A transport takes (url, headers, body) and returns the parsed JSON response.
Transport = Callable[[str, dict[str, str], dict[str, Any]], dict[str, Any]]


def http_transport(timeout: float) -> Transport:
    def send(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    return send


def extract_json(text: str) -> Any:
    """Models wrap JSON in prose or ``` fences now and then; take the first JSON object."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return json.loads(text[start : end + 1])
    raise ValueError("no JSON object in model output")


class LLMClient:
    def __init__(self, config: LLMConfig, transport: Transport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.config = config
        self.transport = transport or http_transport(config.timeout)
        self.sleep = sleep
        self.calls = 0
        self.models_used: set[str] = set()
        self.failures: list[str] = []

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json",
                   # Optional OpenRouter app name; harmless elsewhere.
                   "X-Title": "ai-daily-feed"}
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        return headers

    def chat_json(self, system: str, user: str, models: list[str]) -> Any:
        """Send one chat request and return parsed JSON. Tries each model in order;
        a model that rate-limits, errors or returns unparseable text is skipped."""
        url = self.config.base_url.rstrip("/") + "/chat/completions"
        for model in models:
            for attempt in range(2):
                if self.calls >= self.config.max_calls:
                    raise LLMError(f"reached the limit of {self.config.max_calls} LLM calls for this run")
                self.calls += 1
                body = {
                    "model": model,
                    "temperature": self.config.temperature,
                    "messages": [{"role": "system", "content": system},
                                 {"role": "user", "content": user}],
                }
                try:
                    data = self.transport(url, self._headers(), body)
                    content = data["choices"][0]["message"]["content"] or ""
                    result = extract_json(content)
                    self.models_used.add(model)
                    return result
                except urllib.error.HTTPError as exc:
                    self.failures.append(f"{model}: HTTP {exc.code}")
                    if exc.code == 429 and attempt == 0:
                        self.sleep(8)       # free tier allows 20 requests a minute
                        continue
                    break                   # other HTTP errors: move to the next model
                except (urllib.error.URLError, TimeoutError, KeyError, IndexError,
                        TypeError, ValueError) as exc:
                    self.failures.append(f"{model}: {type(exc).__name__}: {str(exc)[:120]}")
                    if attempt == 0 and isinstance(exc, ValueError):
                        continue            # bad JSON: one retry on the same model
                    break
        raise LLMError("every model failed: " + "; ".join(self.failures[-4:]))
