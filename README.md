# Trip Agent: one agent, two harnesses

A travel-planning agent for a group of friends, built twice:

- **`API/`** runs on the raw Messages API. The whole harness is hand-written, one file per responsibility in `API/harness/`.
- **`SDK/`** runs on the Claude Agent SDK. Claude Code runs the harness; every line that replaces a harness file is marked `# replaces: <part>`.

Both versions use the same domain code in `shared/`, the same system prompt, the same tool descriptions, and the same model and effort (`claude-opus-5-5`, `medium`).

```
shared/        tools and state used by both versions
  tools.py       the 6 tool functions + their descriptions
  memory_store.py, shortlist.py   memory.json / shortlist.json
  web.py         read_page (HTML -> short focused text, URL safety, cache)
  geo.py         find_nearby / travel_time (OpenStreetMap, no key)
  prompt.py      the frozen system prompt
  checks.py      pass/fail checks from scenario.json
  results.py     results files + lines-of-code counts
API/           main.py  agent.py  harness/{loop,tools,history,memory,context,compaction,caching,tokens}.py
SDK/           main.py  agent.py  tools.py
tests/         offline tests (fake client, no key, no network)
scenario.json  8 requests over 2 sessions + 9 checks
results/       api.json  sdk.json   (written by the runs)
REPORT.md      comparison and analysis (tables filled by report.py)
```

## Setup (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

## Run the offline tests

```powershell
.\.venv\Scripts\python -m pytest tests -q
```

## Run the scenario

**API version.** This needs a key from the Claude Console. Set it only in the terminal, never in code or git:

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."
.\.venv\Scripts\python API\main.py --scenario scenario.json --out results\api.json
Remove-Item Env:ANTHROPIC_API_KEY
```

**SDK version.** This uses your Claude Code login. `ANTHROPIC_API_KEY` must not be set, otherwise the run is billed to the key:

```powershell
.\.venv\Scripts\python SDK\main.py --scenario scenario.json --out results\sdk.json
```

Then fill the report tables:

```powershell
.\.venv\Scripts\python report.py
```

Each run wipes its own state folder (`state/api`, `state/sdk`) first, so it starts clean. Session 2 always starts a new agent instance that loads its state from disk. To see compaction happen during the API run, add `--compact-at 20000`.

## What each run records

For every turn, the results file records:
- tokens: input, cache read, cache write, output
- number of model calls
- tools used
- web searches, cost and time

It also records the check results and the lines of code for each harness part.
