"""What goes into each request.

  system   frozen prompt (shared/prompt.py) - identical on every request
  tools    the same definitions in the same order - identical on every request
  messages the working history, plus the new user turn, which carries:
             - the conversation summary, once, right after a compaction
             - today's date and the <memory> block for this question
             - the user's text

Per-turn context rides inside the new user turn and is never removed later:
the history stays append-only, so the cached prefix and thinking blocks stay
valid. Old turns are not re-sent with fresh memory - only the new one is.
"""
from __future__ import annotations

from datetime import date

from shared.prompt import SYSTEM_PROMPT
from . import caching, tools, tracer

log = tracer("context.py")


def user_turn(user_text: str, memory_block: str, summary: str | None = None) -> list[dict]:
    blocks = []
    if summary:
        blocks.append({"type": "text", "text":
                       f"<conversation_summary>\n{summary}\n</conversation_summary>"})
    context = f"<context>today: {date.today().isoformat()}</context>"
    if memory_block:
        context += "\n" + memory_block
    blocks.append({"type": "text", "text": context})
    blocks.append({"type": "text", "text": user_text})
    log(f"user turn: {len(user_text)} chars text + {len(memory_block)} chars memory"
        + (" + summary" if summary else ""))
    return blocks


def request(messages: list[dict], settings: dict) -> dict:
    kwargs = {
        "model": settings["model"],
        "max_tokens": settings["max_tokens"],
        "system": caching.system_blocks(SYSTEM_PROMPT),
        "tools": tools.definitions(),
        "messages": messages,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": settings["effort"]},
    }
    caching.apply(kwargs)
    log(f"request: {len(messages)} messages, {len(kwargs['tools'])} tools, "
        f"effort={settings['effort']}")
    return kwargs
