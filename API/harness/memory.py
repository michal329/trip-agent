"""Long-term memory: where it is stored and what gets pulled out of it.

Storage: state/<run>/memory.json and shortlist.json, written by the
remember / shortlist tools (shared/memory_store.py, shared/shortlist.py).

Retrieval: before every user turn we build a short <memory> block:
  - all requirements (small, and always relevant)
  - other facts only if they share words with the user's message
  - the shortlist as one line per candidate (id, title, price) - no URLs or
    notes; the model calls shortlist(action=list) when it needs details.
"""
from __future__ import annotations

from shared import memory_store, shortlist
from . import tracer

log = tracer("memory.py")
MAX_FACTS = 8


def context_block(user_text: str) -> str:
    facts = memory_store.recall(user_text, limit=MAX_FACTS)
    candidates = shortlist.listing()["active"]
    if not facts and not candidates:
        log("memory is empty - nothing to add")
        return ""

    lines = ["<memory>"]
    for f in facts:
        lines.append(f"{f['kind']}: {f['key']} = {f['value']}")
    if candidates:
        lines.append("shortlist: " + "; ".join(
            f"{c['id']} {c['title']}" + (f" ({c['price']})" if c.get("price") else "")
            for c in candidates))
    lines.append("</memory>")
    total = len(memory_store.facts())
    log(f"injecting {len(facts)}/{total} facts and {len(candidates)} shortlist items")
    return "\n".join(lines)
