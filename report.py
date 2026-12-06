"""Fill the measured tables in REPORT.md from results/api.json and results/sdk.json.

    python report.py

Only the part between the TABLES markers is rewritten; the written analysis
around it is kept.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from shared.results import API_PARTS, loc_api, loc_sdk  # noqa: E402

START, END = "<!-- TABLES:START -->", "<!-- TABLES:END -->"
AUTO = {"compaction": "automatic", "caching": "automatic"}


def load(name: str) -> dict | None:
    path = ROOT / "results" / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def totals_table(api: dict | None, sdk: dict | None) -> str:
    rows = [("Input tokens (uncached)", "input"), ("Cache read tokens", "cache_read"),
            ("Cache write tokens", "cache_write"), ("Output tokens", "output"),
            ("Cache hit % of prompt", "cache_hit_pct"), ("Model calls", "model_calls"),
            ("Web searches", "web_searches"), ("Cost (USD)", "cost_usd"), ("Time (s)", "seconds")]
    cell = lambda r, k: "not run" if r is None else f"{r['totals'][k]:,}"
    lines = ["| Metric | API | SDK |", "|---|---:|---:|"]
    lines += [f"| {label} | {cell(api, k)} | {cell(sdk, k)} |" for label, k in rows]
    passed = lambda r: "not run" if r is None else r["checks_passed"]
    lines.append(f"| Checks passed | {passed(api)} | {passed(sdk)} |")
    return "\n".join(lines)


def per_turn_table(r: dict | None, label: str) -> str:
    if r is None:
        return f"_{label}: not run (see Limitations)._"
    lines = [f"**{label}**", "", "| Turn | In | Cache read | Cache write | Out | Calls | Tools | $ |",
             "|---|---:|---:|---:|---:|---:|---|---:|"]
    for t in r["turns"]:
        k = t["tokens"]
        lines.append(f"| {t['session']}.{t['turn']} | {k['input']:,} | {k['cache_read']:,} | "
                     f"{k['cache_write']:,} | {k['output']:,} | {t['model_calls']} | "
                     f"{', '.join(t['tools']) or '-'} | {t['cost_usd']:.4f} |")
    return "\n".join(lines)


def checks_table(api: dict | None, sdk: dict | None) -> str:
    base = api or sdk
    if base is None:
        return "_Checks: not run (see Limitations)._"
    mark = lambda r, i: "-" if r is None else ("PASS" if r["checks"][i]["passed"] else "FAIL")
    lines = ["| Check | On | API | SDK |", "|---|---|---|---|"]
    for i, c in enumerate(base["checks"]):
        lines.append(f"| {c['name']} | {c['on']} | {mark(api, i)} | {mark(sdk, i)} |")
    return "\n".join(lines)


def loc_table() -> str:
    api, sdk = loc_api(), loc_sdk()
    lines = ["| Harness part | API (lines in harness/<part>.py) | SDK (lines marked `# replaces`) |",
             "|---|---:|---:|"]
    for part in API_PARTS:
        lines.append(f"| {part} | {api[part]} | {sdk[part] or AUTO.get(part, 0)} |")
    lines.append(f"| **total** | **{api['total']}** | **{sdk['total_sdk_code_lines']}** (all SDK/*.py code lines) |")
    return "\n".join(lines)


def main() -> None:
    api, sdk = load("api"), load("sdk")
    tables = "\n\n".join([
        "### Totals", totals_table(api, sdk),
        "### Checks", checks_table(api, sdk),
        "### Lines of code per harness part", loc_table(),
        "### Per turn", per_turn_table(api, "API"), per_turn_table(sdk, "SDK"),
    ])
    report = ROOT / "REPORT.md"
    text = report.read_text(encoding="utf-8")
    new = re.sub(re.escape(START) + ".*?" + re.escape(END),
                 lambda _: f"{START}\n{tables}\n{END}", text, flags=re.S)
    report.write_text(new, encoding="utf-8")
    print("REPORT.md tables updated" + ("" if api and sdk else " (some runs missing)"))


if __name__ == "__main__":
    main()
