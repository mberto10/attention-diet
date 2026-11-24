---
name: setup
description: Create an attention contract, its view and its run from the user's funnels, lists and interests. Use for a first or an additional contract (for example "set up a morning attention check").
---

# Setup

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md). The [contract guide](../../docs/contract-guide.md) explains every field; [morning_attention](../../examples/contracts/morning_attention.json) is a complete example.

## 1. Ask, in one round

- The occasion and its id (`morning_attention`, lowercase, hyphens or underscores).
- The funnels (coverage threads) and, per funnel, its lists: accounts to read in full, searches, a mailbox query, feeds. `PYTHON SCRIPTS/contract.py list` shows the source adapters available (`x-treg`, `gmail`, `parallel-web`, `feed` and any of the user's own).
- What deserves attention per kind of list: interests and exclusions, which become classifiers. Default model `typesafe/jev-1.13`.
- How much to keep per list: every post, a threshold, a top share, or a fixed top.

Fill sensible defaults from the example; do not ask what the user already said.

## 2. Write the contract through a proposal

```sh
PYTHON SCRIPTS/contract.py prepare --id ID --new --input - <<'JSON'
{"reason": "First contract", "patch": [{"op": "replace", "path": "/note", "value": "..."},
  {"op": "replace", "path": "/classifiers", "value": {...}},
  {"op": "replace", "path": "/coverage_threads", "value": {...}}]}
JSON
```

Show the user the changes in plain words, then `contract.py apply --proposal P` after they agree. A Gmail thread needs `account`; a `following_of` list needs `import_following.py --handle H` once.

## 3. View and run

Write a view (`template` needs-you or front-page, one section per list as `contract.thread.list`) and a run (`contracts`, `view`, `budget` in dollars and minutes, `out` as an absolute `.html` path), validate each with `contract.py validate --kind view|run --file F`, and install with `contract.py install --kind view|run --file F`.

## 4. Check what is needed

- `OPENROUTER_API_KEY` in `~/.config/attention-diet/.env` or the environment. Never ask the user to paste a key into the chat; tell them where it goes.
- The connectors the adapters name are added in Claude; `treg` is signed in for X.
- Offer a test run: `pipeline.py start --contract ID --test`.

Setup never runs a check by itself and never schedules one; offer to schedule the run skill with the run id if the user wants it daily.
