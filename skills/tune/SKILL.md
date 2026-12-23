---
name: tune
description: Make a lasting change to an attention contract, view or run that the user asked for — add or drop accounts and searches, change what a stream keeps, add a sort rule that always keeps or drops mail from a sender, add an exclusion, switch a classifier's model, add a stream or a source whose place the user names — or list which contracts exist. Use for "show every post from …", "add a search for …", "fewer following posts", "use Gemini for …", "which streams should I drop", "which models can judge my feed". For a new interest named only by topic ("add padel highlight videos"), use explore. To read a whole contract, use view-contract.
---

# Tune

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md).

1. Read the contract: `PYTHON SCRIPTS/brief.py contract --id ID` (`contract.py list` when the id is unclear; ask only if several fit). It gives every stream and classifier with the path a patch names, which streams each classifier judges, and the `prepare` command with the digest filled in. Add `--run RUN` to see what each stream read and kept in the last 14 days.
2. Make the smallest patch that does what the user said, at those paths. Stay inside their words: no extra exclusions, streams or thresholds they did not ask for. [Specialized changes](references/specialized-changes.md) has the patch for each common request.
3. **See the effect first.** `PYTHON SCRIPTS/explore.py effect --run RUN --input -` with `{"contract": "ID", "patch": [...]}` asks the changed rules about the stories the feed has judged lately, and lists `would_leave` and `would_appear`. For a new stream use `explore.py trial` as well ([explore](../explore/SKILL.md), step 5). If it takes out something they would want, or changes nothing they asked for, fix the wording and look again. A subject is worded plainly and short ("Vegetable gardening"); a long sentence or a list with "or" finds almost nothing. It covers the stories already read: a refresh can bring new ones, so never say that nothing new will come in. Costs a fraction of a cent.
4. Run the `prepare` command from the brief with the patch and the user's words as the reason.
5. Show the user in a few lines what changes and, by title, what would leave and appear, and ask. Then do what the result's `next` says: apply, tell the user about a view of their own that will not show a new stream, or stop and ask because a view names a stream the change removes. Never apply past a conflict the user has not agreed to.
6. Once applied, run `python3 SCRIPTS/start.py refresh RUN` so the feed follows now: stories the new rules no longer keep leave it (one the user rated up stays), and stories they held back before are asked again. Report only what its result says: `left_feed` and `came` hold the titles; never repeat the preview as if it had happened. A reload shows it. Undo works the same way, and puts back exactly what the change took.

To advise which stream to tighten or drop, read the brief with `--run`: a stream that keeps little of what it reads or costs the most per kept item is a candidate; `PYTHON SCRIPTS/explore.py context --run RUN` adds the reader's marks. Name the figures, and prepare the change only once the user picks one. To find something new, or to add a stream the user names only by topic, use [explore](../explore/SKILL.md): its quick path finds the place, tries the stream and asks once.

A temporary request ("skip X today") is not a contract change: pass it to the run instead. Views and runs change by installing an edited file: `contract.py install --kind view|run --file F`. Never edit installed files in place. `contract.py undo --kind view|run --id ID` puts back the version the last install replaced.

## Undo an applied change

Every applied change retains the previous revision under `history/contracts/<id>/`. To reverse an earlier revision while keeping unrelated later edits:

1. `PYTHON SCRIPTS/contract.py history --id ID` to see saved revisions, dates, reasons, changed paths and current `digest`.
2. `PYTHON SCRIPTS/contract.py undo --id ID --revision R --dry-run` to preview the targeted reversal and check for conflicts with newer edits.
3. `PYTHON SCRIPTS/contract.py undo --id ID --revision R --expected-digest DIGEST` to prepare a reversal proposal (refuses stale digests or conflicting later edits), show the changes to the user, and run `contract.py apply --proposal P` only after approval (`discard` cancels with no side effects). When the user asked for exactly this undo, that is the approval. Then refresh as in step 6: the stories come back.
