"""TripAgent on the Claude Agent SDK: Claude Code runs the harness, we configure it.

Lines marked `# replaces: <part>` stand in for API/harness/<part>.py.
Parts with no line here are handled by Claude Code itself:
  compaction - automatic when the context window fills
  caching    - automatic prompt caching
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ClaudeSDKClient,
                              ResultMessage, ServerToolUseBlock, ToolUseBlock)

from shared import memory_store, shortlist
from shared.prompt import SYSTEM_PROMPT
from tools import ALLOWED, SERVER, server, short_name

DEFAULTS = {"model": "claude-opus-5-5", "effort": "medium", "max_turns": 15}
TOKEN_KEYS = {"input": "inputTokens", "cache_read": "cacheReadInputTokens",
              "cache_write": "cacheCreationInputTokens", "output": "outputTokens"}


def log(message: str) -> None:
    print(f"[SDK/agent.py] {message}", flush=True)


def write_claude_md(workspace: Path) -> None:
    """Render memory.json + shortlist into CLAUDE.md, loaded at session start."""
    lines = ["# Trip memory (generated at session start - use the tools for live state)", ""]
    for key, fact in memory_store.facts().items():
        lines.append(f"- {fact['kind']}: {key} = {fact['value']}")
    for c in shortlist.listing()["active"]:
        lines.append(f"- shortlist {c['id']}: {c['title']} {c.get('price', '')}".rstrip())
    (workspace / "CLAUDE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


class TripAgentSDK:
    def __init__(self, state_dir: str | Path, **settings):
        self.settings = {**DEFAULTS, **settings}
        self.state = Path(state_dir)
        self.session_file = self.state / "sdk_session.json"
        self.workspace = self.state / "sdk_workspace"
        self.workspace.mkdir(parents=True, exist_ok=True)
        saved = (json.loads(self.session_file.read_text(encoding="utf-8"))
                 if self.session_file.exists() else {})
        self.session_id = saved.get("session_id")  # replaces: history (Claude Code keeps the transcript)
        self.totals = saved.get("totals", {})       # running totals restored on resume
        self.client: ClaudeSDKClient | None = None

    def options(self) -> ClaudeAgentOptions:
        return ClaudeAgentOptions(
            model=self.settings["model"],
            effort=self.settings["effort"],
            system_prompt=SYSTEM_PROMPT,                 # replaces: context (system prompt)
            tools=["WebSearch"],                         # replaces: tools (only built-in tool kept)
            mcp_servers={SERVER: server},                # replaces: tools
            allowed_tools=ALLOWED,                       # replaces: tools
            strict_mcp_config=True,
            permission_mode="dontAsk",                   # anything not allowed is denied
            setting_sources=["project"],                 # replaces: memory (CLAUDE.md)
            cwd=str(self.workspace),                     # replaces: memory (CLAUDE.md lives here)
            resume=self.session_id,                      # replaces: history
            max_turns=self.settings["max_turns"],        # replaces: loop (step cap)
        )

    async def start(self) -> None:
        write_claude_md(self.workspace)                  # replaces: memory
        self.client = ClaudeSDKClient(self.options())
        await self.client.connect()
        log(f"connected ({'resuming ' + self.session_id if self.session_id else 'new session'})")

    async def close(self) -> None:
        if self.client:
            await self.client.disconnect()

    def _save(self) -> None:
        self.session_file.write_text(json.dumps(
            {"session_id": self.session_id, "totals": self.totals}), encoding="utf-8")

    def _delta(self, result: ResultMessage) -> dict:
        """Result totals are running totals for the session; this turn = difference."""
        now = {k: 0 for k in TOKEN_KEYS} | {"web_searches": 0, "cost": result.total_cost_usd or 0.0}
        for usage in (result.model_usage or {}).values():
            for k, camel in TOKEN_KEYS.items():
                now[k] += usage.get(camel, 0)
            now["web_searches"] += usage.get("webSearchRequests", 0)
        before = self.totals or {}
        if now["cost"] < before.get("cost", 0):  # older CLIs restart totals on resume
            before = {}
        delta = {k: max(0, now[k] - before.get(k, 0)) for k in now}
        self.totals = now
        return delta

    async def ask(self, text: str, session: int = 1, turn: int = 1) -> dict:
        started = time.perf_counter()
        await self.client.query(text)                    # replaces: loop
        calls, tools, reply = set(), [], ""
        delta = {k: 0 for k in TOKEN_KEYS} | {"web_searches": 0, "cost": 0.0}
        async for message in self.client.receive_response():  # replaces: loop
            if isinstance(message, AssistantMessage) and not message.parent_tool_use_id:
                calls.add(message.message_id)
                for block in message.content:
                    if isinstance(block, (ToolUseBlock, ServerToolUseBlock)):
                        tools.append(short_name(block.name))
                        log(f"tool call: {block.name}")
            elif isinstance(message, ResultMessage):
                reply = message.result or ""
                self.session_id = message.session_id
                delta = self._delta(message)             # replaces: tokens
                if message.is_error:
                    log(f"result error: {message.subtype} {message.errors}")
        self._save()
        log(f"turn total: {len(calls)} calls, ${delta['cost']:.4f}")
        return {
            "session": session, "turn": turn, "user": text, "reply": reply,
            "tokens": {k: delta[k] for k in TOKEN_KEYS},
            "model_calls": len(calls), "tools": tools,
            "web_searches": delta["web_searches"],
            "cost_usd": round(delta["cost"], 5),
            "seconds": round(time.perf_counter() - started, 1),
        }
