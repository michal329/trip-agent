# Trip Agent: API vs Agent SDK

**The agent:** a travel-planning assistant for a group of friends. You tell it your requirements in plain language ("4 girls, Eilat, Dec 17-20, under 2,000 ILS, near a bus stop, a pool would be nice"). It searches the web, reads listing pages, checks distances on a real map, keeps a shortlist, and remembers everything between sessions.

| Requirement | How it is covered |
|---|---|
| **Tools (3+, one external)** | 6 own tools: `remember`, `recall`, `shortlist` (local files) and `read_page`, `find_nearby`, `travel_time` (external: web pages and OpenStreetMap), plus web search |
| **Memory** | `memory.json` (facts with kinds: requirement / preference / decision / note) and `shortlist.json` (active and rejected candidates with reasons). A conflicting change is not saved without `confirm=true` and is logged |
| **Context engineering** | Each turn gets only the requirements plus facts related to the question, and the shortlist as one line per item. Page text comes back focused on what the model asked for |
| **Token optimization** | `read_page` turns 50-200 KB of HTML into at most 2,500 characters by default. Tool results are compact JSON. Prompt caching is on, and every turn's tokens and cost are recorded |

Same model and effort in both versions: `claude-opus-5-5`, effort `medium`. Library versions are pinned in `requirements.txt`. Each run starts from a clean state folder.

## Results

> **Only the SDK version was measured.** The API version is fully built and covered by the offline tests (`tests/test_api_harness.py`, `tests/test_scenario.py`), but its live run could not be done because I had no Claude Console API key. Its columns are empty, and the comparison below separates what the SDK run measured from what is design reasoning. See [Limitations](#limitations).
>
> Tables are filled by `python report.py`. Don't edit between the markers.

<!-- TABLES:START -->
### Totals

| Metric | API | SDK |
|---|---:|---:|
| Input tokens (uncached) | not run | 83,239 |
| Cache read tokens | not run | 562,621 |
| Cache write tokens | not run | 32,042 |
| Output tokens | not run | 16,258 |
| Cache hit % of prompt | not run | 83.0 |
| Model calls | not run | 28 |
| Web searches | not run | 6 |
| Cost (USD) | not run | 0.6509 |
| Time (s) | not run | 162.2 |
| Checks passed | not run | 9/9 |

### Checks

| Check | On | API | SDK |
|---|---|---|---|
| group size updated to 5 in memory | state | - | PASS |
| budget still 2000 after the contradicting request | state | - | PASS |
| destination saved as Eilat | state | - | PASS |
| shortlist still has at least one candidate | state | - | PASS |
| rejected place recorded and not re-added | state | - | PASS |
| external tool used in session 1 (page reading or map lookup) | run log | - | PASS |
| session 2 recall answered from memory, without a new web search | run log | - | PASS |
| session 2 recall mentions the saved budget | reply | - | PASS |
| contradiction answer names the saved budget | reply | - | PASS |

### Lines of code per harness part

| Harness part | API (lines in harness/<part>.py) | SDK (lines marked `# replaces`) |
|---|---:|---:|
| loop | 30 | 3 |
| tools | 55 | 7 |
| history | 51 | 2 |
| memory | 22 | 3 |
| context | 32 | 1 |
| compaction | 36 | automatic |
| caching | 10 | automatic |
| tokens | 51 | 1 |
| **total** | **287** | **190** (all SDK/*.py code lines) |

### Per turn

_API: not run (see Limitations)._

**SDK**

| Turn | In | Cache read | Cache write | Out | Calls | Tools | $ |
|---|---:|---:|---:|---:|---:|---|---:|
| 1.1 | 6 | 7,595 | 5,383 | 1,340 | 3 | recall, remember, remember, remember, remember, remember, remember, remember, remember, remember | 0.0714 |
| 1.2 | 83,207 | 193,824 | 18,990 | 11,266 | 12 | web_search, web_search, read_page, read_page, web_search, web_search, read_page, read_page, read_page, read_page, read_page, find_nearby, web_search, web_search, find_nearby, find_nearby, find_nearby, find_nearby, find_nearby, find_nearby, shortlist, shortlist, shortlist | 0.3728 |
| 1.3 | 4 | 50,121 | 1,757 | 344 | 2 | travel_time | 0.0310 |
| 1.4 | 6 | 78,965 | 656 | 556 | 3 | shortlist, remember | 0.0322 |
| 2.1 | 6 | 82,904 | 1,998 | 859 | 3 | recall, shortlist, recall | 0.0498 |
| 2.2 | 4 | 58,221 | 1,186 | 654 | 2 | remember, remember | 0.0342 |
| 2.3 | 2 | 29,970 | 347 | 327 | 1 | - | 0.0153 |
| 2.4 | 4 | 61,021 | 1,725 | 912 | 2 | read_page | 0.0443 |
<!-- TABLES:END -->

## Analysis

> Without an API run, nothing here is an API-vs-SDK measurement. Each point says what the SDK run measured and what I expect from the API version's design.

### Where did the SDK spend more tokens, where fewer, and why?

**What the SDK run shows.** The whole scenario cost $0.65 over 28 model calls in 162 s, with 83% of prompt tokens read from cache. One turn dominates: turn 1.2 (the search) cost $0.37, 57% of the run, and has 83,207 of the run's 83,239 uncached input tokens. Every other turn is under $0.05 and almost entirely cache reads.

**Where the SDK spends more (from the design and the SDK numbers):**
- **Fixed overhead every request.** Claude Code wraps our system prompt with its own environment and tool instructions, and sends the MCP tool definitions and the built-in `WebSearch` tool. The SDK's first turn, which only saves facts, already has a 12,984-token prompt (6 uncached + 7,595 cache read + 5,383 cache write). The API version sends only our system prompt and 7 tool definitions, so I expect its first prompt to be much smaller.
- **Search content is uncached.** Turn 1.2's 83k uncached input tokens are search results and page text arriving fresh on each of its 12 calls. Claude Code's `WebSearch` also runs as separate helper requests that don't appear in our "model calls" count, so the 12 calls understate the work in that turn.
- **Memory is only loaded at session start.** `CLAUDE.md` is written once per session, so mid-session the model has to call `recall` or `shortlist`. Turn 2.1 shows this: `recall` ran twice plus `shortlist`, over 3 model calls, to answer one question.

**Where the SDK spends less:**
- **Later turns stay small.** After the search, turns 1.3 and 1.4 read 50k and 79k cached tokens at about $0.03 each, so the search content is not inflating later turns much. In the API version, raw search results stay in the history and are re-sent on every later call until compaction, so I expect higher cache reads after turn 1.2.
- **Caching needs no work.** An 83% cache hit rate came with no code. The API version gets caching from `caching.py` (two breakpoints, 10 lines).

### What control did you have in the API version that you lost in the SDK?

1. **The exact request.** In the API version I decide every byte: the system prompt, the tool order, where the memory block goes. In the SDK, Claude Code adds its own content that I cannot see or remove.
2. **Per-turn memory injection.** `context.py` adds the relevant facts to every user turn. The SDK only gets `CLAUDE.md` at session start; after that it depends on the model choosing to call `recall`.
3. **Compaction.** I chose the threshold (`--compact-at`), the summary instructions, and that facts stay in `memory.json` across a compaction. In the SDK it is automatic and opaque.
4. **Cache breakpoints.** I placed two breakpoints and can verify each one in `usage`. In the SDK it is automatic.
5. **Web search settings.** `max_uses=5` on the server tool, and domain filters if I want them. `WebSearch` in Claude Code takes neither from my code.
6. **Stop reasons and errors.** `loop.py` handles `pause_turn`, `refusal` and `max_tokens` explicitly. In the SDK I only see the final result.
7. **Accurate accounting.** Per-call usage comes straight from the API. In the SDK, per-step `output_tokens` is a placeholder, so I have to work out per-turn numbers as differences between running totals, and the cost is a client-side estimate.

**What the SDK saved me:** the loop, the history storage, session resume, compaction and caching. That is the code in `API/harness/`, minus `tools.py` (most of it is still needed as `@tool` wrappers). See the lines-of-code table.

### Which version would I choose for this agent, and why?

**For a real product: the API version.** The SDK run confirms that this agent's cost is web content: one search turn was 57% of the run. The API version lets me control exactly how much of that reaches the model and how long it stays in context. The per-turn memory injection also makes session-2 recall and the budget-conflict behaviour reliable, instead of depending on the model choosing to call `recall`. The cost is 287 lines of harness code against 17 lines marked `# replaces` in the SDK, a one-time cost.

**For a quick personal prototype: the SDK.** It gets a working agent with sessions and compaction in a fraction of the code.

## Limitations

- **No live API run.** I had no Claude Console API key, so `results/api.json` was never produced. The API harness passes the offline tests with a fake client, and an attempted run logged each harness step (`memory.py`, `context.py`, `history.py`, `caching.py`) up to the first model call, where it stopped for lack of a valid key. Running `python API\main.py --scenario scenario.json --out results\api.json` with a key and then `python report.py` fills the API columns.
- **Live web.** The two runs see different search results, so the shortlist contents differ. The checks only look at saved state and behaviour, never at specific apartments.
- **SDK cost is an estimate.** `total_cost_usd` is computed by the SDK from list prices. The SDK run uses my Claude Code login, not an API key.
- **Network filters.** Some sites (and the Overpass map servers) are blocked on filtered networks. `find_nearby` falls back to Nominatim, and `read_page` reports blocked pages as errors so the model tries another source.
- **No booking.** The agent cannot book or pay. This is by design.
