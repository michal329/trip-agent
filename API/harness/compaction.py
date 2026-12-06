"""Context-window management: summarize the whole conversation past a threshold.

Checked between turns (never in the middle of a tool round). When the last
request's prompt was larger than `threshold` tokens:
  1. send the working conversation + a summarization instruction
  2. write a compaction marker with the summary to history.jsonl
  3. the next user turn starts a fresh context: summary + new question only

This is the "simple compaction" shape: nothing from before the summary is
replayed, so no old thinking block is sent against a changed history.
Long-term facts don't depend on the summary - they live in memory.json.
"""
from __future__ import annotations

import re

from . import tracer

log = tracer("compaction.py")
DEFAULT_THRESHOLD = 60_000

PROMPT = (
    "Summarize the transcript inside <summary></summary> tags. Include relevant information "
    "in the summary such that this conversation will be continued by a new context window "
    "without needing to redo work or be reprovided with relevant constraints or context. "
    "Be sure to preserve: (1) any difficulties or problems that came up, and how they were "
    "handled or resolved; (2) any possibilities, options, or approaches that were raised, "
    "tried, or set aside, and why; (3) anything that was asked for, decided, agreed, ruled "
    "out, or established as a preference, constraint, or boundary - stated exactly; "
    "(4) exactly where things stand now; (5) anything still open or expected to happen next; "
    "(6) specific details that would be hard to reconstruct - names, numbers, dates, prices, "
    "links - kept exactly. Keep what the user said close to their own words; condense your "
    "own explanations. Do not call any tools while writing this summary; respond with text only."
)


def needed(history, threshold: int) -> bool:
    size = history.last_prompt_tokens()
    if size > threshold:
        log(f"last prompt {size} tokens > {threshold} - compacting")
        return True
    return False


def compact(client, history, build_request, tracker) -> str:
    messages = history.messages() + [{"role": "user", "content": PROMPT}]
    response = client.messages.create(**build_request(messages))
    tracker.add(response.usage)
    text = "".join(b.text for b in response.content if b.type == "text")
    match = re.search(r"<summary>(.*?)</summary>", text, re.S)
    summary = (match.group(1) if match else text).strip()
    if not summary:
        raise RuntimeError("compaction returned an empty summary; history left as is")
    history.append_compaction(summary)
    log(f"{len(history.messages())} messages in context after compaction")
    return summary
