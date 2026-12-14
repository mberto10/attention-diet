# Architecture

One pipeline, small modules, each with one job. The agent does only what Python cannot: call connectors, read a browser, and write one line per kept item.

| Module | Job |
|---|---|
| `scripts/pipeline.py` | One run: `start`, `ingest`, `kept`, `render`. Holds the run state in one folder. |
| `scripts/ranking.py` | Ranks a rolling window from finished runs and separates pinned requests. |
| `scripts/feed_server.py` | Serves the local timeline, persists explicit feedback and card state, and runs refreshes. |
| `scripts/themes.py` | Validates [feed themes](themes.md), loads local designs and stores the selected theme ID and color mode. |
| `scripts/benchmark.py` | Freezes historical candidates and compares three orders from blinded judgments. |
| `scripts/adapters.py` | One interface for every source: `fetch(list) → entries` for Python-read sources, `agent_task(list)` for the rest. |
| `scripts/treg_source.py` | treg calls built from an adapter and a list's values; rows normalized into entries; one retry. |
| `scripts/exa_source.py` | Exa searches; Exa Decisions for watch lists, and the words of their answers. |
| `scripts/feed.py` | RSS, RSS 1.0 and Atom, https only, bounded. |
| `scripts/classify.py` | Classifier questions, the OpenRouter decisions call, and the keep rules. |
| `scripts/memory.py` | The local store of shown items; documents for an optional Supermemory mirror. |
| `scripts/views.py` | One renderer for every view: needs-you list or front page. |
| `scripts/contract.py` | Validate, install and list contracts, views, runs and sources; proposals for contract changes. |
| `scripts/import_following.py` | Store the accounts an X user follows, for `following_of` lists. |
| `scripts/contract_view.py` | A contract in plain words. |
| `scripts/traces.py` | Traces of judged items and your labels, per contract. |
| `scripts/labels.py` | Add labels from the conversation, an exported file or an Artifact database. |
| `scripts/calibrate.py` | Agreement with labels, better keep rules, and re-judging with a proposed contract. |
| `scripts/browser_extract.js` | Bounded DOM extraction for browser sources. |

## One list

```
adapter.fetch or the agent's items ─► drop shown and already taken ─► classify.judge ─► classify.keep ─► records
```

- **Shown** comes from the contract's memory store. **Taken** means an earlier list of the same run already holds the item, so one post shows once even when two lists find it.
- A list with `from` and `pool: not_kept` waits until its source lists are finished, then judges what they did not keep.
- A **watch list** skips judging: Exa answers its questions with the search, and `pipeline.watch_record` turns the answers into one record, kept when `show_when` reaches `show_at` and a page is new. Memory stores the pages it showed, not the watch.
- A record keeps the item, the classifier, the model, the scores, `kept` and the reason. The view reads kept records only.

## What the agent does

`start` prints a task per connector or browser list: the exact tool call with its arguments, the proof field, the account to check and the window. The agent confirms the tools exist, calls them, and hands the items to `ingest`; `ingest` rejects items without proof, with another account, or from another tool. A list it cannot read is reported with `--unavailable`, which shows as an alert on the page.

## Budget

A run's budget (dollars and minutes) is checked before each list. Treg calls and decision-model calls both count. When it runs out, the remaining lists are skipped and named in an alert.

## What is not here

No scheduler (a scheduled task in Claude calls the run skill), no learning from clicks, no account actions, no source-specific code beyond the adapters and the X link normalization in `item_identity.py`.
