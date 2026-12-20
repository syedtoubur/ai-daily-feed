import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime.now(timezone.utc)


def ago(**kw) -> datetime:
    return NOW - timedelta(**kw)


class FakeWeb:
    """Maps URL substrings to response bodies, so tests never touch the network."""

    def __init__(self, routes: dict[str, bytes | str | dict | list | Exception]):
        self.routes = routes
        self.calls: list[str] = []

    def __call__(self, url: str) -> bytes:
        self.calls.append(url)
        for key, body in self.routes.items():
            if key in url:
                if isinstance(body, Exception):
                    raise body
                if isinstance(body, (dict, list)):
                    return json.dumps(body).encode()
                return body.encode() if isinstance(body, str) else body
        raise AssertionError(f"unexpected URL in test: {url}")


@pytest.fixture
def fixture_bytes():
    return lambda name: (FIXTURES / name).read_bytes()
