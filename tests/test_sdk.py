"""SDK version offline: tool wrappers, options, memory file, per-turn usage.

The Claude Code process is never started - a fake client replays messages.
"""
from __future__ import annotations

import asyncio
import json

from claude_agent_sdk import AssistantMessage, ResultMessage, TextBlock, ToolUseBlock

from conftest import load_sdk_module
from shared import memory_store, shortlist
from shared.results import loc_sdk

sdk_tools = load_sdk_module("tools")
sdk_agent = load_sdk_module("agent")


def call_tool(name: str, args: dict) -> dict:
    tool = next(t for t in sdk_tools.TOOLS if t.name == name)
    return asyncio.run(tool.handler(args))


def test_tool_wrapper_calls_shared_function():
    out = call_tool("remember", {"key": "budget_max", "value": "2000", "kind": "requirement"})
    assert json.loads(out["content"][0]["text"])["status"] == "saved"
    assert memory_store.get("budget_max") == "2000"


def test_tool_wrapper_returns_is_error():
    out = call_tool("shortlist", {"action": "remove", "ref": "c1", "reason": "x"})
    assert out["is_error"] is True and "no active candidate" in out["content"][0]["text"]


def test_six_tools_plus_web_search_allowed():
    assert len(sdk_tools.TOOLS) == 6
    assert sdk_tools.ALLOWED[-1] == "WebSearch" and "mcp__trip__read_page" in sdk_tools.ALLOWED
    assert sdk_tools.short_name("mcp__trip__recall") == "recall"
    assert sdk_tools.short_name("WebSearch") == "web_search"


def test_options_are_locked_down(state):
    opts = sdk_agent.TripAgentSDK(state).options()
    assert opts.strict_mcp_config is True
    assert opts.tools == ["WebSearch"] and opts.permission_mode == "dontAsk"
    assert opts.setting_sources == ["project"] and opts.resume is None
    assert opts.model == "claude-opus-5-5" and opts.effort == "medium"
    assert "Trip Agent" in opts.system_prompt


def test_new_instance_resumes_saved_session(state):
    (state / "sdk_session.json").write_text(json.dumps({"session_id": "abc", "totals": {}}))
    assert sdk_agent.TripAgentSDK(state).options().resume == "abc"


def test_claude_md_renders_memory(state):
    memory_store.remember("budget_max", "2000", "requirement")
    shortlist.add("https://a.example/", "Coral Suites", "1,900 ILS")
    agent = sdk_agent.TripAgentSDK(state)
    sdk_agent.write_claude_md(agent.workspace)
    md = (agent.workspace / "CLAUDE.md").read_text(encoding="utf-8")
    assert "requirement: budget_max = 2000" in md and "c1: Coral Suites 1,900 ILS" in md


def result(cost: float, inp: int, searches: int = 0) -> ResultMessage:
    return ResultMessage(
        subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
        session_id="sess-1", total_cost_usd=cost, result="done",
        model_usage={"claude-opus-5-5": {
            "inputTokens": inp, "outputTokens": 10, "cacheReadInputTokens": 100,
            "cacheCreationInputTokens": 50, "webSearchRequests": searches, "costUSD": cost,
            "contextWindow": 1, "maxOutputTokens": 1}},
    )


class FakeSDKClient:
    def __init__(self, scripted):
        self.scripted = list(scripted)

    async def query(self, prompt):
        self.prompt = prompt

    async def receive_response(self):
        for m in self.scripted.pop(0):
            yield m


def test_ask_records_turn_as_difference_of_running_totals(state):
    agent = sdk_agent.TripAgentSDK(state)
    step = lambda mid, blocks: AssistantMessage(content=blocks, model="claude-opus-5-5", message_id=mid)
    agent.client = FakeSDKClient([
        [step("m1", [ToolUseBlock(id="t1", name="mcp__trip__remember", input={}),
                     ToolUseBlock(id="t2", name="WebSearch", input={})]),
         step("m1", [TextBlock(text="...")]),
         step("m2", [TextBlock(text="done")]),
         result(0.10, 1000, searches=1)],
        [step("m3", [TextBlock(text="ok")]), result(0.15, 1600, searches=1)],
    ])
    first = asyncio.run(agent.ask("a", 1, 1))
    second = asyncio.run(agent.ask("b", 1, 2))
    assert first["model_calls"] == 2 and first["tools"] == ["remember", "web_search"]
    assert first["tokens"]["input"] == 1000 and first["web_searches"] == 1
    assert second["tokens"]["input"] == 600 and second["cost_usd"] == 0.05
    assert second["web_searches"] == 0 and second["tokens"]["cache_read"] == 0
    saved = json.loads((state / "sdk_session.json").read_text())
    assert saved["session_id"] == "sess-1" and saved["totals"]["input"] == 1600


def test_totals_reset_on_resume_is_handled(state):
    agent = sdk_agent.TripAgentSDK(state)
    agent.totals = {"input": 5000, "cost": 1.0}
    delta = agent._delta(result(0.2, 700))
    assert delta["input"] == 700 and round(delta["cost"], 2) == 0.2


def test_replaces_markers_cover_the_harness_parts():
    loc = loc_sdk()
    for part in ("loop", "tools", "history", "memory", "context", "tokens"):
        assert loc[part] >= 1, part
    assert loc["compaction"] == 0 and loc["caching"] == 0  # automatic in Claude Code
