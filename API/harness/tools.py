"""Tool definitions (JSON schemas) and dispatch.

Our six tools run here, in this process. Web search is an Anthropic server
tool: the API runs it, so it has no dispatch entry. Any exception from a tool
goes back to the model as a tool_result with is_error=true, so the model can
correct itself instead of the run crashing.
"""
from __future__ import annotations

from shared.memory_store import KINDS
from shared.state import compact
from shared.tools import DESCRIPTIONS, FUNCTIONS
from shared.geo import KINDS as PLACE_KINDS
from . import tracer

log = tracer("tools.py")
MAX_RESULT_CHARS = 8000
WEB_SEARCH_MAX_USES = 5


def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties,
            "required": required, "additionalProperties": False}


STR = {"type": "string"}
BOOL = {"type": "boolean"}
INT = {"type": "integer"}

CUSTOM_TOOLS = [
    {"name": "remember", "input_schema": _schema({
        "key": STR, "value": STR, "kind": {"type": "string", "enum": list(KINDS)},
        "confirm": BOOL}, ["key", "value", "kind"])},
    {"name": "recall", "input_schema": _schema({
        "query": STR, "kind": {"type": "string", "enum": list(KINDS)}}, [])},
    {"name": "shortlist", "input_schema": _schema({
        "action": {"type": "string", "enum": ["add", "remove", "list"]},
        "url": STR, "title": STR, "price": STR, "notes": STR, "ref": STR,
        "reason": STR, "include_rejected": BOOL, "confirm": BOOL}, ["action"])},
    {"name": "read_page", "input_schema": _schema({
        "url": STR, "focus": STR, "max_chars": INT}, ["url"])},
    {"name": "find_nearby", "input_schema": _schema({
        "place": STR, "kind": {"type": "string", "enum": sorted(PLACE_KINDS)},
        "radius_m": INT, "limit": INT}, ["place", "kind"])},
    {"name": "travel_time", "input_schema": _schema({
        "origin": STR, "destination": STR,
        "mode": {"type": "string", "enum": ["walk", "drive"]}}, ["origin", "destination"])},
]
for _tool in CUSTOM_TOOLS:
    _tool["description"] = DESCRIPTIONS[_tool["name"]]
    _tool["strict"] = True

WEB_SEARCH = {"type": "web_search_20260209", "name": "web_search", "max_uses": WEB_SEARCH_MAX_USES}


def definitions() -> list[dict]:
    """Same list, same order, every request - a stable prefix for the cache."""
    return [*CUSTOM_TOOLS, WEB_SEARCH]


def run(block) -> dict:
    """Execute one tool_use block and return its tool_result block."""
    name, args = block.name, dict(block.input or {})
    func = FUNCTIONS.get(name)
    try:
        if func is None:
            raise ValueError(f"unknown tool {name!r}")
        text = compact(func(**args))
        if len(text) > MAX_RESULT_CHARS:
            text = text[:MAX_RESULT_CHARS] + "...[truncated]"
        log(f"{name}({compact(args)[:120]}) -> {len(text)} chars")
        return {"type": "tool_result", "tool_use_id": block.id, "content": text}
    except Exception as exc:  # every failure goes back to the model
        log(f"{name} ERROR {type(exc).__name__}: {exc}")
        return {"type": "tool_result", "tool_use_id": block.id, "is_error": True,
                "content": f"{type(exc).__name__}: {exc}"}
