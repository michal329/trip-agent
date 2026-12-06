"""Long-term memory: facts the agent keeps between sessions (memory.json).

Each fact has a key, a value and a kind:
  requirement  - must-haves and limits (budget, dates, group size)
  preference   - nice-to-haves (pool, quiet area)
  decision     - things the group settled on
  note         - anything else worth remembering

Changing an existing fact to a different value is a *conflict*: it is not
written unless confirm=True, and every conflict is logged. This is what keeps
the agent from silently overwriting the budget when a later request
contradicts it.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from shared.state import load_json, save_json

FILE = "memory.json"
KINDS = ("requirement", "preference", "decision", "note")
STANDARD_KEYS = (
    "destination", "check_in", "check_out", "group_size", "group_notes",
    "budget_max", "budget_basis", "must_have", "nice_to_have",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load() -> dict:
    return load_json(FILE, {"facts": {}, "conflicts": []})


def normalize_key(key: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", key.strip().lower()).strip("_")
    if not key:
        raise ValueError("key must contain letters or digits")
    return key


def _same(a: str, b: str) -> bool:
    return " ".join(a.lower().split()) == " ".join(b.lower().split())


def remember(key: str, value: str, kind: str = "note", confirm: bool = False) -> dict:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    value = str(value).strip()
    if not value:
        raise ValueError("value must not be empty")
    key = normalize_key(key)
    data = _load()
    current = data["facts"].get(key)

    if current and _same(current["value"], value):
        return {"status": "unchanged", "key": key, "value": value}

    if current and not confirm:
        data["conflicts"].append({
            "key": key, "current": current["value"], "proposed": value, "at": _now(),
        })
        save_json(FILE, data)
        return {
            "status": "conflict", "key": key,
            "current": current["value"], "proposed": value,
            "hint": "Not saved. If the user's latest message itself asks for this change "
                    "(e.g. 'we are 5 now'), call again with confirm=true. If the change only "
                    "follows from something else (e.g. a pricier place), tell the user about "
                    "the conflict and ask first.",
        }

    history = (current or {}).get("history", [])
    if current:
        history.append({"value": current["value"], "until": _now()})
    data["facts"][key] = {
        "value": value, "kind": kind, "updated_at": _now(), "history": history,
    }
    save_json(FILE, data)
    return {"status": "updated" if current else "saved", "key": key, "value": value}


def facts() -> dict:
    return _load()["facts"]


def conflicts() -> list:
    return _load()["conflicts"]


def get(key: str) -> str | None:
    fact = facts().get(normalize_key(key))
    return fact["value"] if fact else None


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[\w֐-׿]+", text.lower()) if len(w) > 2}


def recall(query: str = "", kind: str | None = None, limit: int = 8) -> list[dict]:
    """Facts ranked by word overlap with `query`; requirements always first.

    An empty query returns everything (up to `limit`). Only key, value and kind
    are returned - the history stays on disk, to keep the result small.
    """
    q = _words(query)
    scored = []
    for key, fact in facts().items():
        if kind and fact["kind"] != kind:
            continue
        overlap = len(q & _words(f"{key} {fact['value']}")) if q else 0
        if q and not overlap and fact["kind"] != "requirement":
            continue
        rank = (fact["kind"] == "requirement", overlap)
        scored.append((rank, {"key": key, "value": fact["value"], "kind": fact["kind"]}))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [fact for _, fact in scored[:limit]]
