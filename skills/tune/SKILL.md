---
name: tune
description: Make a lasting change to an attention contract, view or run that the user asked for — add or drop accounts and searches, change what a stream keeps, add a sort rule that always keeps or drops mail from a sender, add an exclusion, switch a classifier's model, add a stream or a source — or list which contracts exist. Use for "show every post from …", "add a search for …", "fewer following posts", "use Gemini for …", "which streams should I drop", "which models can judge my feed". To read a whole contract, use view-contract.
---

# Tune

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md). Recipes for common changes are in [specialized changes](references/specialized-changes.md).

1. `PYTHON SCRIPTS/contract.py list` when the contract is not clear; ask only if several fit.
2. `PYTHON SCRIPTS/contract.py resolve --id ID` returns the document and its `digest`.
3. In the file, a source is an entry of `coverage_threads` and a stream an entry of its `lists`. Make the smallest patch that does what the user said. Stay inside their words: no extra exclusions, streams or thresholds they did not ask for.
4. Prepare:

```sh
PYTHON SCRIPTS/contract.py prepare --id ID --expected-digest DIGEST --input - <<'JSON'
{"reason": "<the user's correction, in their words>", "patch": [ ... ]}
JSON
```

5. Show the changes in plain words, including any `view_sync` updates, selective-view omissions or conflicts returned by `prepare`.
   - Adding, renaming or removing streams automatically keeps full/starter views (both the edition and `-feed` timeline) in sync when `apply` runs, and preserves custom labels/layouts on renames.
   - Deliberately selective custom views do not auto-add new streams; tell the user about `view_sync.omissions`.
   - If `view_sync.conflicts` is non-empty (for example removing a stream referenced by a selective custom view, or emptying a view), stop and ask the user before applying. If they decline, run `contract.py discard --proposal P` so the contract and all views stay untouched. If they approve updating the affected selective view, apply with `contract.py apply --proposal P --approve-conflicts` (an emptying conflict cannot be applied until the view is edited or removed).
   - Otherwise apply with `contract.py apply --proposal P` when the user asked for the change directly; when they asked for options, show the proposal and wait. `discard` drops it.

To advise which stream to tighten or drop, read `PYTHON SCRIPTS/explore.py context --run RUN`: a stream that keeps little of what it reads, costs the most per kept item or is mostly marked down is a candidate. Name the figures, and prepare the change only once the user picks one. To find something new, use [explore](../explore/SKILL.md).

A temporary request ("skip X today") is not a contract change: pass it to the run instead. Views and runs change by installing an edited file: `contract.py install --kind view|run --file F`. Never edit installed files in place. `contract.py undo --kind view|run --id ID` puts back the version the last install replaced.

## Undo an applied change

Every applied change retains the previous revision under `history/contracts/<id>/`. To reverse an earlier revision while keeping unrelated later edits:

1. `PYTHON SCRIPTS/contract.py history --id ID` to see saved revisions, dates, reasons, changed paths and current `digest`.
2. `PYTHON SCRIPTS/contract.py undo --id ID --revision R --dry-run` to preview the targeted reversal and check for conflicts with newer edits.
3. `PYTHON SCRIPTS/contract.py undo --id ID --revision R --expected-digest DIGEST` to prepare a reversal proposal (refuses stale digests or conflicting later edits), show the changes to the user, and run `contract.py apply --proposal P` only after approval (`discard` cancels with no side effects).
