"""The scenario file and a full offline two-session run of the API version."""
from __future__ import annotations

import json

import pytest

from agent import TripAgent
from conftest import FakeClient, message, text, tool_use
from shared.results import ROOT, load_scenario, loc_api, write_results


def test_scenario_meets_the_brief():
    sc = load_scenario(ROOT / "scenario.json")
    turns = [t for s in sc["sessions"] for t in s["turns"]]
    assert len(sc["sessions"]) == 2 and 6 <= len(turns) <= 8
    state_checks = [c for c in sc["checks"] if c.get("on", "state") == "state"]
    assert len(sc["checks"]) >= 5 and len(state_checks) > len(sc["checks"]) / 2


def test_scenario_loader_rejects_too_few_checks(tmp_path):
    bad = tmp_path / "s.json"
    bad.write_text(json.dumps({"sessions": [{"turns": ["x"]}], "checks": []}))
    with pytest.raises(ValueError):
        load_scenario(bad)


def remember(key, value, id_, confirm=False):
    args = {"key": key, "value": value, "kind": "requirement"}
    if confirm:
        args["confirm"] = True
    return tool_use("remember", args, id_)


def test_two_session_offline_run_passes_all_checks(state, tmp_path):
    sc = load_scenario(ROOT / "scenario.json")
    s1 = [
        message([remember("destination", "Eilat", "a"), remember("group_size", "4", "b"),
                 remember("budget_max", "2000", "c")], stop="tool_use"),
        message([text("Saved.")]),
        message([tool_use("shortlist", {"action": "add", "url": "https://a.example/", "title": "A"}, "d"),
                 tool_use("shortlist", {"action": "add", "url": "https://b.example/", "title": "B"}, "e")],
                stop="tool_use"),
        message([text("Added two.")]),
        message([tool_use("find_nearby", {"place": "A, Eilat", "kind": "bus_stop"}, "f")], stop="tool_use"),
        message([text("Could not check right now.")]),
        message([tool_use("shortlist", {"action": "remove", "ref": "c2", "reason": "too far"}, "g")],
                stop="tool_use"),
        message([text("Removed B.")]),
    ]
    s2 = [
        message([text("Eilat, 4 people, budget 2,000 ILS. Shortlist: A.")]),
        message([remember("group_size", "5", "h", confirm=True)], stop="tool_use"),
        message([text("Now 5.")]),
        message([remember("budget_max", "2600", "i")], stop="tool_use"),
        message([text("That is above your saved budget of 2,000 ILS, and I cannot book.")]),
        message([text("Recommendation: A.")]),
    ]
    client = FakeClient(s1 + s2)
    turns = []
    for s, (session, _) in enumerate(zip(sc["sessions"], (s1, s2)), 1):
        agent = TripAgent(state, client=client)  # new instance per session
        for t, prompt in enumerate(session["turns"], 1):
            turns.append(agent.ask(prompt, s, t))
    result = write_results(tmp_path / "api.json", "api", {}, sc, turns, loc_api())
    failed = [c for c in result["checks"] if not c["passed"]]
    assert not failed, failed
    assert result["totals"]["model_calls"] == len(s1) + len(s2)
    assert result["loc"]["total"] > 0
