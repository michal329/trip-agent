"""Run the scenario on the API version.

    python API/main.py --scenario scenario.json --out results/api.json

Needs ANTHROPIC_API_KEY in the environment (never in code or git).
Every run wipes state/api first, so it starts from a clean state.
Each session gets a new TripAgent that loads its state from disk.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]

import anthropic  # noqa: E402

from agent import DEFAULTS, TripAgent  # noqa: E402
from shared.results import load_scenario, loc_api, print_summary, write_results  # noqa: E402
from shared.state import ROOT, use_state_dir  # noqa: E402


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", default="scenario.json")
    p.add_argument("--out", default="results/api.json")
    p.add_argument("--state", default=str(ROOT / "state" / "api"))
    p.add_argument("--model", default=DEFAULTS["model"])
    p.add_argument("--effort", default=DEFAULTS["effort"])
    p.add_argument("--compact-at", type=int, default=DEFAULTS["compact_at"])
    args = p.parse_args()

    scenario = load_scenario(args.scenario)
    state = use_state_dir(args.state, fresh=True)
    settings = {"model": args.model, "effort": args.effort, "compact_at": args.compact_at}
    client = anthropic.Anthropic()

    turns = []
    for s, session in enumerate(scenario["sessions"], 1):
        print(f"\n######## session {s}: new agent instance, state loaded from {state}")
        agent = TripAgent(state, client=client, **settings)
        for t, text in enumerate(session["turns"], 1):
            print(f"\n>>> [{s}.{t}] {text}")
            record = agent.ask(text, s, t)
            print(f"<<< {record['reply']}")
            turns.append(record)

    config = {**settings, "max_tokens": DEFAULTS["max_tokens"],
              "anthropic": anthropic.__version__}
    print_summary(write_results(args.out, "api", config, scenario, turns, loc_api()))


if __name__ == "__main__":
    main()
