"""Pass/fail checks from scenario.json, run after a scenario finishes.

Most checks read the saved state (memory.json, shortlist.json), not the
reply text, so they hold even though live web results differ between runs.
Tool names in turn records are normalized by each runner (web_search,
remember, read_page, ...), so the same checks work for both versions.
"""
from __future__ import annotations

import re

from shared import memory_store, shortlist


def _number(text: str | None) -> float | None:
    if text is None:
        return None
    match = re.search(r"\d+(?:\.\d+)?", text.replace(",", ""))
    return float(match.group()) if match else None


def _turn(turns: list[dict], session: int, turn: int) -> dict | None:
    return next((t for t in turns if t["session"] == session and t["turn"] == turn), None)


def _tools_in(turns: list[dict], check: dict) -> set[str]:
    picked = [t for t in turns
              if ("session" not in check or t["session"] == check["session"])
              and ("turn" not in check or t["turn"] == check["turn"])]
    return {name for t in picked for name in t["tools"]}


def run_check(check: dict, turns: list[dict]) -> tuple[bool, str]:
    kind = check["type"]
    if kind == "memory_number_equals":
        stored = memory_store.get(check["key"])
        return _number(stored) == float(check["value"]), f"{check['key']}={stored!r}"
    if kind == "memory_contains":
        stored = memory_store.get(check["key"]) or ""
        return check["text"].lower() in stored.lower(), f"{check['key']}={stored!r}"
    if kind == "shortlist_min":
        n = len(shortlist.raw()["active"])
        return n >= check["count"], f"active={n}"
    if kind == "rejected_kept_out":
        data = shortlist.raw()
        rejected = {i["url"] for i in data["rejected"]}
        back = rejected & {i["url"] for i in data["active"]}
        ok = len(rejected) >= check.get("min", 1) and not back
        return ok, f"rejected={len(rejected)}, re-added={len(back)}"
    if kind == "tool_used":
        used = _tools_in(turns, check)
        return bool(used & set(check["any"])), f"used={sorted(used)}"
    if kind == "tool_not_used":
        used = _tools_in(turns, check)
        return not used & set(check["any"]), f"used={sorted(used)}"
    if kind == "reply_contains_any":
        t = _turn(turns, check["session"], check["turn"])
        reply = (t or {}).get("reply", "").replace(",", "")
        hit = [w for w in check["any"] if w.replace(",", "").lower() in reply.lower()]
        return bool(hit), f"matched={hit}"
    raise ValueError(f"unknown check type {kind!r}")


def run_checks(checks: list[dict], turns: list[dict]) -> list[dict]:
    results = []
    for check in checks:
        try:
            passed, detail = run_check(check, turns)
        except Exception as exc:  # a broken check is a failed check, not a crash
            passed, detail = False, f"error: {exc}"
        results.append({"name": check["name"], "on": check.get("on", "state"),
                        "passed": passed, "detail": detail})
    return results
