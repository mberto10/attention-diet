---
name: tune
description: Make a lasting change to an attention contract, view or run that the user asked for — add or drop accounts and searches, change what a list keeps, add a sort rule that always keeps or drops mail from a sender, add an exclusion, switch a classifier's model, add a list or a funnel — or list which contracts exist. Use for "show every post from …", "add a search for …", "fewer following posts", "use Gemini for …". To read a whole contract, use view-contract.
---

# Tune

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md). Recipes for common changes are in [specialized changes](references/specialized-changes.md).

1. `PYTHON SCRIPTS/contract.py list` when the contract is not clear; ask only if several fit.
2. `PYTHON SCRIPTS/contract.py resolve --id ID` returns the document and its `digest`.
3. Make the smallest patch that does what the user said. Stay inside their words: no extra exclusions, lists or thresholds they did not ask for.
4. Prepare:

```sh
PYTHON SCRIPTS/contract.py prepare --id ID --expected-digest DIGEST --input - <<'JSON'
{"reason": "<the user's correction, in their words>", "patch": [ ... ]}
JSON
```

5. Show the changes in plain words. Apply with `contract.py apply --proposal P` when the user asked for the change directly; when they asked for options, show the proposal and wait. `discard` drops it.

A temporary request ("skip X today") is not a contract change: pass it to the run instead. Views and runs change by installing an edited file: `contract.py install --kind view|run --file F`. Never edit installed files in place.
