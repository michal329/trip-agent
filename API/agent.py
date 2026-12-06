"""TripAgent on the raw Messages API: wires the harness parts together."""
from __future__ import annotations

from pathlib import Path

import anthropic

from harness import compaction, context, history, loop, memory, tokens

DEFAULTS = {"model": "claude-opus-5-5", "effort": "medium", "max_tokens": 16000,
            "compact_at": compaction.DEFAULT_THRESHOLD}


class TripAgent:
    def __init__(self, state_dir: str | Path, client=None, **settings):
        self.settings = {**DEFAULTS, **settings}
        self.client = client or anthropic.Anthropic()
        self.history = history.History(Path(state_dir) / "history.jsonl")

    def _request(self, messages: list[dict]) -> dict:
        return context.request(messages, self.settings)

    def ask(self, text: str, session: int = 1, turn: int = 1) -> dict:
        tracker = tokens.TurnTracker(self.settings["model"])
        if compaction.needed(self.history, self.settings["compact_at"]):
            compaction.compact(self.client, self.history, self._request, tracker)
        block = memory.context_block(text)
        self.history.append("user", context.user_turn(text, block, self.history.pending_summary()))
        reply = loop.run_turn(self.client, self.history, self._request, tracker)
        return tracker.record(session, turn, text, reply)
