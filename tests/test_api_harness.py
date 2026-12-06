"""API harness with a fake client: loop, tools, history, memory, context,
compaction, caching, tokens. No API key needed."""
from __future__ import annotations

import json

from agent import TripAgent
from conftest import FakeClient, message, text, tool_use
from harness import context, tokens
from harness.history import History
from shared import memory_store, shortlist


def agent_with(state, responses, **settings):
    client = FakeClient(responses)
    return TripAgent(state, client=client, **settings), client


def test_tool_round_sends_all_results_in_one_message(state):
    agent, client = agent_with(state, [
        message([text("Saving."),
                 tool_use("remember", {"key": "group_size", "value": "4", "kind": "requirement"}, "t1"),
                 tool_use("remember", {"key": "destination", "value": "Eilat", "kind": "requirement"}, "t2")],
                stop="tool_use"),
        message([text("Saved both.")]),
    ])
    record = agent.ask("We are 4, going to Eilat")
    assert record["reply"] == "Saved both."
    assert record["tools"] == ["remember", "remember"] and record["model_calls"] == 2
    last = client.requests[1]["messages"][-1]
    assert last["role"] == "user" and [b["tool_use_id"] for b in last["content"]] == ["t1", "t2"]
    assert memory_store.get("group_size") == "4"


def test_tool_errors_go_back_as_is_error(state):
    agent, client = agent_with(state, [
        message([tool_use("shortlist", {"action": "remove", "ref": "c9", "reason": "x"}, "t1"),
                 tool_use("no_such_tool", {}, "t2")], stop="tool_use"),
        message([text("Sorry, that failed.")]),
    ])
    agent.ask("remove c9")
    results = client.requests[1]["messages"][-1]["content"]
    assert all(r["is_error"] for r in results)
    assert "no active candidate" in results[0]["content"] and "unknown tool" in results[1]["content"]


def test_pause_turn_resends_without_extra_user_message(state):
    paused = message([{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search",
                       "input": {"query": "eilat apartments"}}], stop="pause_turn", searches=1)
    agent, client = agent_with(state, [paused, message([text("Found some.")])])
    record = agent.ask("search")
    assert record["reply"] == "Found some." and record["web_searches"] == 1
    assert client.requests[1]["messages"][-1]["role"] == "assistant"
    assert "web_search" in record["tools"]


def test_refusal_and_max_tokens_are_handled(state):
    agent, _ = agent_with(state, [message([], stop="refusal"), message([text("Half")], stop="max_tokens")])
    assert "declined" in agent.ask("a")["reply"]
    assert agent.ask("b")["reply"].endswith("[answer cut off at max_tokens]")


def test_history_is_append_only_and_reloads_in_a_new_agent(state):
    agent, _ = agent_with(state, [message([text("Hi!")])])
    agent.ask("hello", 1, 1)
    path = state / "history.jsonl"
    before = path.read_text(encoding="utf-8")

    agent2, client2 = agent_with(state, [message([text("Welcome back")])])
    agent2.ask("again", 2, 1)
    after = path.read_text(encoding="utf-8")
    assert after.startswith(before)  # nothing rewritten, only appended
    sent = client2.requests[0]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert sent[1]["content"][0]["text"] == "Hi!"


def test_requests_keep_a_stable_cached_prefix(state):
    agent, client = agent_with(state, [message([text("1")]), message([text("2")])])
    agent.ask("one")
    agent.ask("two")
    a, b = client.requests
    assert a["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert a["cache_control"] == {"type": "ephemeral"}
    assert json.dumps(a["tools"]) == json.dumps(b["tools"])
    assert a["system"] == b["system"]
    assert b["messages"][:len(a["messages"])] == a["messages"]  # previous request is a prefix
    assert a["output_config"] == {"effort": "medium"} and a["model"] == "claude-opus-5-5"


def test_tool_definitions_are_strict_and_include_web_search():
    from harness import tools
    defs = tools.definitions()
    custom = [d for d in defs if "input_schema" in d]
    assert len(custom) == 6 and all(d["strict"] for d in custom)
    assert all(d["input_schema"]["additionalProperties"] is False for d in custom)
    assert defs[-1]["type"] == "web_search_20260209"


def test_memory_block_only_relevant_facts_and_compact_shortlist(state):
    memory_store.remember("budget_max", "2000", "requirement")
    memory_store.remember("favourite_snack", "bamba", "note")
    shortlist.add("https://a.example/x", "Coral Suites", "1,900 ILS", "long notes " * 20)
    from harness import memory
    block = memory.context_block("what is our budget?")
    assert "budget_max = 2000" in block and "bamba" not in block
    assert "c1 Coral Suites (1,900 ILS)" in block and "https://" not in block and "long notes" not in block


def test_user_turn_carries_context_and_summary():
    blocks = context.user_turn("hi", "<memory>x</memory>", summary="we chose Eilat")
    assert "we chose Eilat" in blocks[0]["text"]
    assert "today:" in blocks[1]["text"] and "<memory>x</memory>" in blocks[1]["text"]
    assert blocks[-1]["text"] == "hi"


def test_compaction_summarizes_then_starts_fresh_context(state):
    agent, client = agent_with(state, [
        message([text("Big answer")], inp=900),
        message([text("<summary>4 girls, Eilat, budget 2000</summary>")]),
        message([text("Continuing.")]),
    ], compact_at=500)
    agent.ask("first question")
    record = agent.ask("second question")
    summary_req, fresh_req = client.requests[1], client.requests[2]
    assert "Summarize the transcript" in summary_req["messages"][-1]["content"]
    assert summary_req["tools"] == client.requests[0]["tools"]  # same tools, prefix intact
    assert len(fresh_req["messages"]) == 1  # only the new turn
    assert "budget 2000" in fresh_req["messages"][0]["content"][0]["text"]
    assert record["model_calls"] == 2  # summary call is counted in this turn
    lines = [json.loads(l) for l in (state / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(e["type"] == "compaction" for e in lines)


def test_reloaded_history_starts_after_compaction(state):
    h = History(state / "h.jsonl")
    h.append("user", "old")
    h.append_compaction("summary text")
    assert h.messages() == [] and h.pending_summary() == "summary text"
    h.append("user", "new")
    reloaded = History(state / "h.jsonl")
    assert reloaded.messages() == [{"role": "user", "content": "new"}]
    assert reloaded.pending_summary() is None


def test_cost_matches_price_table():
    u = {"input": 1_000_000, "cache_write": 1_000_000, "cache_read": 1_000_000,
         "output": 1_000_000, "web_searches": 3}
    assert round(tokens.call_cost("claude-opus-5-5", u), 4) == round(4 + 5 + 0.2 + 20 + 0.03, 4)


def test_turn_record_has_all_measurements(state):
    agent, _ = agent_with(state, [message([text("ok")], inp=50, out=10, read=1000, write=200)])
    r = agent.ask("x")
    assert r["tokens"] == {"input": 50, "cache_read": 1000, "cache_write": 200, "output": 10}
    assert set(r) >= {"model_calls", "tools", "cost_usd", "seconds", "web_searches"}


def test_runtime_log_names_the_file(state, capsys):
    agent, _ = agent_with(state, [message([text("ok")])])
    agent.ask("x")
    out = capsys.readouterr().out
    for name in ("loop.py", "context.py", "caching.py", "history.py", "memory.py", "tokens.py"):
        assert f"[{name}]" in out
