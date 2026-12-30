"""The agent's way to the UnderCover backend."""

import json
from typing import Any

import httpx

BACKEND_URL = "http://127.0.0.1:8000"


class RefusedError(Exception):
    """The backend refused a request, and says why."""


def backend() -> httpx.Client:
    """Return a client for the UnderCover backend."""
    return httpx.Client(base_url=BACKEND_URL, timeout=10)


def reply(response: httpx.Response) -> Any:
    """Return the backend's reply, or raise its refusal or error."""
    if response.is_client_error:
        raise RefusedError(f"Refused: {json.dumps(response.json()['detail'])}")
    return response.raise_for_status().json()


def get(client: httpx.Client, path: str) -> Any:
    """Read from the backend."""
    return reply(client.get(path))


def post(client: httpx.Client, path: str, body: dict[str, Any] | None = None) -> Any:
    """Write to the backend."""
    return reply(client.post(path, json=body))


def put(client: httpx.Client, path: str, body: dict[str, Any]) -> Any:
    """Replace a record on the backend."""
    return reply(client.put(path, json=body))


def describe(error: Exception) -> str:
    """Say in one line what went wrong."""
    text = " ".join(str(error).split())[:200]
    if isinstance(error, RefusedError):
        return text
    return f"{type(error).__name__}: {text}"
