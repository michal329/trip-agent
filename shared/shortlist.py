"""Candidate places the group is considering (shortlist.json).

Removed candidates move to `rejected` with the reason, so a later session
knows not to suggest them again.
"""
from __future__ import annotations

from datetime import datetime, timezone

from shared.state import load_json, save_json

FILE = "shortlist.json"


def _load() -> dict:
    return load_json(FILE, {"active": [], "rejected": [], "next_id": 1})


def _find(items: list, ref: str) -> dict | None:
    ref = ref.strip()
    return next((i for i in items if i["id"] == ref or i["url"] == ref), None)


def add(url: str, title: str, price: str = "", notes: str = "", confirm: bool = False) -> dict:
    url, title = url.strip(), title.strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("url must start with http:// or https://")
    if not title:
        raise ValueError("title must not be empty")
    data = _load()
    if existing := _find(data["active"], url):
        return {"status": "already_listed", "id": existing["id"]}
    if (rejected := _find(data["rejected"], url)) and not confirm:
        return {
            "status": "previously_rejected", "id": rejected["id"],
            "reason": rejected["reason"],
            "hint": "Not added. Re-add with confirm=true only if the user asks for it.",
        }
    if rejected:
        data["rejected"].remove(rejected)
    item = {
        "id": f"c{data['next_id']}", "url": url, "title": title[:120],
        "price": price.strip()[:60], "notes": notes.strip()[:300],
        "added_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    data["next_id"] += 1
    data["active"].append(item)
    save_json(FILE, data)
    return {"status": "added", "id": item["id"]}


def remove(ref: str, reason: str) -> dict:
    if not reason.strip():
        raise ValueError("reason must not be empty - it is what stops the agent re-suggesting it")
    data = _load()
    item = _find(data["active"], ref)
    if not item:
        raise ValueError(f"no active candidate with id or url {ref!r}")
    data["active"].remove(item)
    data["rejected"].append({**item, "reason": reason.strip()[:200]})
    save_json(FILE, data)
    return {"status": "removed", "id": item["id"]}


def listing(include_rejected: bool = False) -> dict:
    data = _load()
    out = {"active": [
        {k: i[k] for k in ("id", "title", "price", "url", "notes") if i.get(k)}
        for i in data["active"]
    ]}
    if include_rejected:
        out["rejected"] = [
            {"id": i["id"], "title": i["title"], "reason": i["reason"]} for i in data["rejected"]
        ]
    return out


def raw() -> dict:
    return _load()
