"""Token usage and cost, per model call and per user turn.

Prices are USD per million tokens (platform.claude.com pricing, Oct 2026).
Web search is billed per search on top of tokens.
"""
from __future__ import annotations

import time

from . import tracer

log = tracer("tokens.py")
PRICES = {
    "claude-opus-5-5": {"input": 4.00, "cache_write": 5.00, "cache_read": 0.20, "output": 20.00},
}
WEB_SEARCH_USD = 10.00 / 1000


def call_cost(model: str, usage: dict) -> float:
    p = PRICES[model]
    return (usage["input"] * p["input"] + usage["cache_write"] * p["cache_write"]
            + usage["cache_read"] * p["cache_read"] + usage["output"] * p["output"]
            ) / 1_000_000 + usage["web_searches"] * WEB_SEARCH_USD


class TurnTracker:
    """Collects every model call and tool call made while answering one turn."""

    def __init__(self, model: str):
        self.model = model
        self.started = time.perf_counter()
        self.usage = {"input": 0, "cache_read": 0, "cache_write": 0, "output": 0, "web_searches": 0}
        self.calls = 0
        self.cost = 0.0
        self.tools: list[str] = []

    def add(self, usage) -> int:
        """Record one response's usage. Returns that request's prompt size."""
        server = getattr(usage, "server_tool_use", None)
        this = {
            "input": usage.input_tokens,
            "cache_read": usage.cache_read_input_tokens or 0,
            "cache_write": usage.cache_creation_input_tokens or 0,
            "output": usage.output_tokens,
            "web_searches": (server.web_search_requests if server else 0) or 0,
        }
        for k, v in this.items():
            self.usage[k] += v
        cost = call_cost(self.model, this)
        self.calls += 1
        self.cost += cost
        log(f"call {self.calls}: in={this['input']} cache_read={this['cache_read']} "
            f"cache_write={this['cache_write']} out={this['output']} "
            f"searches={this['web_searches']} ${cost:.4f}")
        return this["input"] + this["cache_read"] + this["cache_write"]

    def tool(self, name: str) -> None:
        self.tools.append(name)

    def record(self, session: int, turn: int, user: str, reply: str) -> dict:
        seconds = time.perf_counter() - self.started
        log(f"turn total: {self.calls} calls, ${self.cost:.4f}, {seconds:.1f}s")
        return {
            "session": session, "turn": turn, "user": user, "reply": reply,
            "tokens": {k: self.usage[k] for k in ("input", "cache_read", "cache_write", "output")},
            "model_calls": self.calls, "tools": self.tools,
            "web_searches": self.usage["web_searches"],
            "cost_usd": round(self.cost, 5), "seconds": round(seconds, 1),
        }
