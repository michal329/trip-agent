"""Conversation history, saved to disk, append-only (history.jsonl).

Each line is one event:
  {"type": "message", "role": ..., "content": [...]}   a turn sent or received
  {"type": "compaction", "summary": ...}                 start of a new context
  {"type": "usage", "prompt_tokens": n}                  size of the last request

Nothing is ever rewritten. The working conversation is every message after
the last compaction. Keeping it append-only also keeps the prompt cache warm
and keeps thinking blocks valid (the API rejects edited history).
"""
from __future__ import annotations

import json
from pathlib import Path

from . import tracer

log = tracer("history.py")


def _plain(content):
    """SDK content blocks -> JSON-safe dicts, exactly as returned."""
    if isinstance(content, str):
        return content
    return [b if isinstance(b, dict) else b.model_dump(mode="json", exclude_none=True)
            for b in content]


class History:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._events = []
        if self.path.exists():
            with self.path.open(encoding="utf-8") as f:
                self._events = [json.loads(line) for line in f if line.strip()]
            log(f"loaded {len(self._events)} events from {self.path.name}")

    def _write(self, event: dict) -> None:
        self._events.append(event)
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def append(self, role: str, content) -> None:
        self._write({"type": "message", "role": role, "content": _plain(content)})
        log(f"+{role} message ({len(self.messages())} in context)")

    def append_compaction(self, summary: str) -> None:
        self._write({"type": "compaction", "summary": summary})
        log(f"compaction marker written ({len(summary)} chars summary)")

    def note_prompt_tokens(self, tokens: int) -> None:
        self._write({"type": "usage", "prompt_tokens": tokens})

    def _since_compaction(self) -> list[dict]:
        for i in range(len(self._events) - 1, -1, -1):
            if self._events[i]["type"] == "compaction":
                return self._events[i + 1:]
        return self._events

    def messages(self) -> list[dict]:
        return [{"role": e["role"], "content": e["content"]}
                for e in self._since_compaction() if e["type"] == "message"]

    def pending_summary(self) -> str | None:
        """The latest summary, if no message has been sent since it was made."""
        for e in reversed(self._events):
            if e["type"] == "message":
                return None
            if e["type"] == "compaction":
                return e["summary"]
        return None

    def last_prompt_tokens(self) -> int:
        for e in reversed(self._since_compaction()):
            if e["type"] == "usage":
                return e["prompt_tokens"]
        return 0
