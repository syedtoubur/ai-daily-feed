"""Tiny HTTP helper on top of urllib, so the tool has no runtime dependencies."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable

USER_AGENT = "ai-daily-feed/0.1 (+https://github.com/syedtoubur/ai-daily-feed)"

# A fetcher takes a URL and returns the response body. Sources receive one as an
# argument, which is what lets the tests swap in saved fixtures instead of the network.
Fetcher = Callable[[str], bytes]


def get(url: str, *, headers: dict[str, str] | None = None, timeout: float = 20.0,
        retries: int = 2) -> bytes:
    """GET a URL and return the body. Retries on network errors and 429/5xx."""
    hdrs = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    hdrs.update(headers or {})
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code not in (429, 500, 502, 503, 504):
                break
        except (urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
        if attempt < retries:
            time.sleep(2 ** attempt)
    assert last_error is not None
    raise last_error


def get_json(url: str, fetch: Fetcher = get) -> Any:
    return json.loads(fetch(url).decode("utf-8"))
