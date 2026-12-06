"""Prompt-cache breakpoints (cache_control).

The API renders tools -> system -> messages and caches by prefix.
  1. A breakpoint on the system prompt caches tools + system together. They
     never change during a run, so after the first call they are cache reads.
  2. Top-level cache_control puts a moving breakpoint on the last block of
     the request, so each call reuses everything the previous call sent
     (history only grows - see history.py).
Two of the four allowed breakpoints. Cache reads on this model cost 5% of
the normal input price; writes cost 125%.
"""
from __future__ import annotations

from . import tracer

log = tracer("caching.py")
EPHEMERAL = {"type": "ephemeral"}


def system_blocks(text: str) -> list[dict]:
    return [{"type": "text", "text": text, "cache_control": EPHEMERAL}]


def apply(kwargs: dict) -> dict:
    kwargs["cache_control"] = EPHEMERAL
    log("breakpoints: system (tools+system prefix) + auto (end of messages)")
    return kwargs
