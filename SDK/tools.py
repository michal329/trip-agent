"""The same six tools, exposed to Claude Code as an in-process MCP server.

Lines marked `# replaces: <part>` stand in for API/harness/<part>.py.
"""
from __future__ import annotations

from typing import Any

from claude_agent_sdk import create_sdk_mcp_server, tool

from shared.geo import KINDS as PLACE_KINDS
from shared.memory_store import KINDS
from shared.state import compact
from shared.tools import DESCRIPTIONS, FUNCTIONS

SERVER = "trip"
STR, BOOL, INT = {"type": "string"}, {"type": "boolean"}, {"type": "integer"}


def _schema(properties: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": properties, "required": required}


SCHEMAS = {
    "remember": _schema({"key": STR, "value": STR, "kind": {"type": "string", "enum": list(KINDS)},
                         "confirm": BOOL}, ["key", "value", "kind"]),
    "recall": _schema({"query": STR, "kind": {"type": "string", "enum": list(KINDS)}}, []),
    "shortlist": _schema({"action": {"type": "string", "enum": ["add", "remove", "list"]},
                          "url": STR, "title": STR, "price": STR, "notes": STR, "ref": STR,
                          "reason": STR, "include_rejected": BOOL, "confirm": BOOL}, ["action"]),
    "read_page": _schema({"url": STR, "focus": STR, "max_chars": INT}, ["url"]),
    "find_nearby": _schema({"place": STR, "kind": {"type": "string", "enum": sorted(PLACE_KINDS)},
                            "radius_m": INT, "limit": INT}, ["place", "kind"]),
    "travel_time": _schema({"origin": STR, "destination": STR,
                            "mode": {"type": "string", "enum": ["walk", "drive"]}},
                           ["origin", "destination"]),
}


def _wrap(name: str):
    @tool(name, DESCRIPTIONS[name], SCHEMAS[name])  # replaces: tools
    async def handler(args: dict[str, Any]) -> dict[str, Any]:
        try:
            text = compact(FUNCTIONS[name](**args))
            print(f"[SDK/tools.py] {name} -> {len(text)} chars", flush=True)
            return {"content": [{"type": "text", "text": text}]}
        except Exception as exc:  # replaces: tools (errors go back as is_error)
            print(f"[SDK/tools.py] {name} ERROR {exc}", flush=True)
            return {"content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                    "is_error": True}
    return handler


TOOLS = [_wrap(name) for name in SCHEMAS]
server = create_sdk_mcp_server(SERVER, tools=TOOLS)  # replaces: tools (dispatch)
ALLOWED = [f"mcp__{SERVER}__{name}" for name in SCHEMAS] + ["WebSearch"]  # replaces: tools


def short_name(tool_name: str) -> str:
    """mcp__trip__remember -> remember, WebSearch -> web_search (matches API names)."""
    if tool_name == "WebSearch":
        return "web_search"
    return tool_name.removeprefix(f"mcp__{SERVER}__")
