"""Helpers both runners use: load the scenario, count lines, write results."""
from __future__ import annotations

import json
import re
from pathlib import Path

from shared.checks import run_checks
from shared.state import ROOT

API_PARTS = ("loop", "tools", "history", "memory", "context", "compaction", "caching", "tokens")


def load_scenario(path: str | Path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not data.get("sessions") or len(data.get("checks", [])) < 5:
        raise ValueError("scenario needs sessions and at least 5 checks")
    return data


def code_lines(path: Path) -> int:
    """Non-blank lines that are not comments or docstring-only lines."""
    count, in_doc = 0, False
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s.startswith(('"""', "'''")):
            if not (len(s) > 3 and s.endswith(('"""', "'''"))):
                in_doc = not in_doc
            continue
        if in_doc or not s or s.startswith("#"):
            continue
        count += 1
    return count


def loc_api() -> dict:
    harness = ROOT / "API" / "harness"
    parts = {p: code_lines(harness / f"{p}.py") for p in API_PARTS}
    parts["total"] = sum(parts.values())
    return parts


def loc_sdk() -> dict:
    """Lines tagged `# replaces: <part>` in SDK/, grouped by part."""
    parts = {p: 0 for p in API_PARTS}
    total = 0
    for path in sorted((ROOT / "SDK").glob("*.py")):
        total += code_lines(path)
        for line in path.read_text(encoding="utf-8").splitlines():
            for part in re.findall(r"#\s*replaces:\s*([\w, ]+)", line):
                for name in (p.strip() for p in part.split(",")):
                    if name in parts:
                        parts[name] += 1
    parts["total_sdk_code_lines"] = total
    return parts


def totals(turns: list[dict]) -> dict:
    keys = ("input", "cache_read", "cache_write", "output")
    out = {k: sum(t["tokens"][k] for t in turns) for k in keys}
    prompt = out["input"] + out["cache_read"] + out["cache_write"]
    out["cache_hit_pct"] = round(100 * out["cache_read"] / prompt, 1) if prompt else 0.0
    out["model_calls"] = sum(t["model_calls"] for t in turns)
    out["web_searches"] = sum(t.get("web_searches", 0) for t in turns)
    out["cost_usd"] = round(sum(t["cost_usd"] for t in turns), 4)
    out["seconds"] = round(sum(t["seconds"] for t in turns), 1)
    return out


def write_results(out: str | Path, version: str, config: dict, scenario: dict,
                  turns: list[dict], loc: dict) -> dict:
    checks = run_checks(scenario["checks"], turns)
    result = {
        "version": version,
        "config": config,
        "turns": turns,
        "totals": totals(turns),
        "checks": checks,
        "checks_passed": f"{sum(c['passed'] for c in checks)}/{len(checks)}",
        "loc": loc,
    }
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def print_summary(result: dict) -> None:
    t = result["totals"]
    print(f"\n== {result['version']} ==  checks {result['checks_passed']}  "
          f"cost ${t['cost_usd']}  calls {t['model_calls']}  cache {t['cache_hit_pct']}%")
    for c in result["checks"]:
        print(f"  [{'PASS' if c['passed'] else 'FAIL'}] {c['name']}  ({c['detail']})")
