"""Offline test helpers: a fake Anthropic client and isolated state folders.

No API key and no network: HTTP calls go to httpx.MockTransport and model
calls go to FakeClient, which returns scripted responses.
"""
from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import httpx
import pytest
from anthropic.types import Message

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "API")]

from shared import geo, web  # noqa: E402
from shared.state import use_state_dir  # noqa: E402


def _offline(request):
    return httpx.Response(503, text="network disabled in tests")


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    """Every test gets an empty state folder and no real network."""
    path = use_state_dir(tmp_path / "state", fresh=True)
    web.set_client(httpx.Client(transport=httpx.MockTransport(_offline)))
    geo.set_client(httpx.Client(transport=httpx.MockTransport(_offline)))
    monkeypatch.setattr(geo.time, "sleep", lambda s: None)
    yield path
    web.set_client(None)
    geo.set_client(None)


def load_sdk_module(name: str):
    """SDK/agent.py would clash with API/agent.py, so load it under its own name."""
    sdk = str(ROOT / "SDK")
    if sdk not in sys.path:
        sys.path.append(sdk)
    spec = importlib.util.spec_from_file_location(f"sdk_{name}", ROOT / "SDK" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def usage(inp=100, out=20, read=0, write=0, searches=0) -> dict:
    u = {"input_tokens": inp, "output_tokens": out,
         "cache_read_input_tokens": read, "cache_creation_input_tokens": write}
    if searches:
        u["server_tool_use"] = {"web_search_requests": searches, "web_fetch_requests": 0}
    return u


def message(content: list[dict], stop: str = "end_turn", **u) -> Message:
    return Message.model_validate({
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": content, "stop_reason": stop, "stop_sequence": None, "usage": usage(**u),
    })


def text(t: str) -> dict:
    return {"type": "text", "text": t}


def tool_use(name: str, args: dict, id_: str = "toolu_1") -> dict:
    return {"type": "tool_use", "id": id_, "name": name, "input": args}


class FakeClient:
    """Stands in for anthropic.Anthropic(): returns scripted responses in order."""

    def __init__(self, responses: list[Message]):
        self.responses = list(responses)
        self.requests: list[dict] = []
        self.messages = self

    def create(self, **kwargs):
        # copy so later history appends don't change what we recorded
        self.requests.append(copy.deepcopy(kwargs))
        if not self.responses:
            raise AssertionError("FakeClient ran out of scripted responses")
        return self.responses.pop(0)
