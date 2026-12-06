"""Where the agent's on-disk state lives, and safe JSON read/write.

Every run points TRIP_AGENT_STATE at its own folder (state/api, state/sdk),
so the two versions never share memory and each run can start clean.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_STATE = ROOT / "state" / "default"


def state_dir() -> Path:
    path = Path(os.environ.get("TRIP_AGENT_STATE", DEFAULT_STATE))
    path.mkdir(parents=True, exist_ok=True)
    return path


def use_state_dir(path: str | Path, fresh: bool = False) -> Path:
    """Point all shared tools at `path`. fresh=True wipes it first (clean run)."""
    path = Path(path).resolve()
    if fresh and path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)
    os.environ["TRIP_AGENT_STATE"] = str(path)
    return path


def load_json(name: str, default):
    path = state_dir() / name
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def save_json(name: str, data) -> None:
    path = state_dir() / name
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def compact(data) -> str:
    """Token-lean JSON for tool results: no spaces, no ASCII escaping."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
