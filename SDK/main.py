"""Run the scenario on the SDK version.

    python SDK/main.py --scenario scenario.json --out results/sdk.json

Runs on your Claude Code login. ANTHROPIC_API_KEY must NOT be set, or the
run is billed to that key instead. Every run wipes state/sdk first.
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

from importlib.metadata import version  # noqa: E402

from agent import DEFAULTS, TripAgentSDK  # noqa: E402
from shared.results import load_scenario, loc_sdk, print_summary, write_results  # noqa: E402
from shared.state import ROOT, use_state_dir  # noqa: E402


async def run(scenario: dict, state: Path, settings: dict) -> list[dict]:
    turns = []
    for s, session in enumerate(scenario["sessions"], 1):
        print(f"\n######## session {s}: new agent instance, state loaded from {state}")
        agent = TripAgentSDK(state, **settings)
        await agent.start()
        try:
            for t, text in enumerate(session["turns"], 1):
                print(f"\n>>> [{s}.{t}] {text}")
                record = await agent.ask(text, s, t)
                print(f"<<< {record['reply']}")
                turns.append(record)
        finally:
            await agent.close()
    return turns


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is set - unset it so the SDK uses your Claude Code login.")
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", default="scenario.json")
    p.add_argument("--out", default="results/sdk.json")
    p.add_argument("--state", default=str(ROOT / "state" / "sdk"))
    p.add_argument("--model", default=DEFAULTS["model"])
    p.add_argument("--effort", default=DEFAULTS["effort"])
    args = p.parse_args()

    scenario = load_scenario(args.scenario)
    state = use_state_dir(args.state, fresh=True)
    settings = {"model": args.model, "effort": args.effort}
    turns = asyncio.run(run(scenario, state, settings))
    config = {**settings, "max_turns": DEFAULTS["max_turns"],
              "claude_agent_sdk": version("claude-agent-sdk")}
    print_summary(write_results(args.out, "sdk", config, scenario, turns, loc_sdk()))


if __name__ == "__main__":
    main()
