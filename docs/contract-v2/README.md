# Attention contract 2.0 (draft)

A draft of a leaner contract. Nothing here is implemented, and the installed contracts stay on 1.3. The files in this folder show exactly what 2.0 would look like for the inbox and X. The diagram is [contract-v2.drawio](../diagrams/contract-v2.drawio).

## The model

Your attention is pulled by funnels: X, the inbox. For each funnel the contract says what deserves attention. A funnel has lists. Every list does the same four steps:

```
fetch (source adapter) → drop what was already shown (memory) → classify (decision model) → keep (rule)
```

Access is not a judgement. It decides which candidates exist, so it lives in a source adapter written once per service. Curation and serendipity are judgements: the same candidates asked different questions. Both are classifiers.

## Five pieces

| Piece | File | Says | Changes |
|---|---|---|---|
| Source adapter | [sources/x-treg.json](sources/x-treg.json), [sources/gmail.json](sources/gmail.json) | How a service is read, read-only: access, account check, fetch kinds, item identity | Rarely, with the plugin |
| Contract | [contracts/x.json](contracts/x.json), [contracts/inbox.json](contracts/inbox.json) | One funnel: its lists, classifiers and memory | Often; this is what you tune |
| Classifier | Inside the contract | The questions, the model and when an exclusion counts | Often |
| View | [views/daily.json](views/daily.json) | Which lists appear, in which sections, in which template | Sometimes |
| Run | [runs/daily.json](runs/daily.json) | Which contracts, which view, the budget, the output file | Rarely; the scheduled task points at it |

A contract references its source by id. A view references lists as `contract.list`. A run references contracts and a view. Nothing points back.

## Contract

```
id, revision, note        what this funnel is for, in one line
source                    the adapter id
account                   only where the adapter checks one (Gmail)
memory                    where already shown items are kept
classifiers.{name}        model, interests[], exclude[], exclude_at, evidence
lists.{name}              fetch | from + pool, classify, keep
```

### Classifier

A classifier turns its fields into questions for the decision model, one call per item:

- one question per interest: does the item match it (0 to 1)
- one question per exclusion: does the item hit it (0 to 1)
- with `evidence: true`, one more: echo, claim or first-hand

Relevance is the best interest answer. An item is excluded when any exclusion answer reaches `exclude_at`. Private mail sets `evidence: false`.

### List

`fetch` names one fetch kind of the source adapter with its values and a `max`. For X: `accounts`, `following_of` or `query`. For Gmail: `query`.

`from` + `pool: not_kept` builds a list from the candidates other lists fetched but did not keep. That is serendipity: `off-map` asks the items the agent lists turned down a different question.

`keep` is one of four rules. Each is applied after exclusions:

| Rule | Keeps | Model call |
|---|---|---|
| `"every_post"` | Every new item | None |
| `{"threshold": t}` | Items with relevance ≥ t | One per item |
| `{"top_share": s, "min": m}` | The best ceil(s × judged) items with relevance ≥ m, at least one | One per item |
| `{"top": n, "min": m}` | The best n items with relevance ≥ m | One per item |

Ranking is relevance plus 0.1 × evidence.

## One run

1. The scheduled task reads `runs/daily.json`: contracts inbox and x, view daily, $0.10 and 6 minutes.
2. Per contract: load the source adapter, check access and the account.
3. Per list: fetch, drop already shown items, classify, keep. `off-map` runs last, on what `following` and `agent-search` did not keep.
4. Each contract writes one decision record per item:

   ```json
   { "contract": "x", "list": "agent-search", "id": "https://x.com/…/status/…", "author": "…",
     "classifier": "agent-builders",
     "scores": { "agent-workflows": 0.93, "agent-memory": 0.20, "exclude": 0.0, "evidence": 1.0 },
     "kept": true, "reason": "In the top 20% of this list: agent-workflows 0.93" }
   ```

5. The view collects the kept records into its sections. The agent writes one line per kept item, and the page is rendered to `latest/daily.html`.
6. Memory saves the items that were shown.

The budget is checked after every call. When it runs out, the run stops collecting and renders what it has.

## Where the 1.3 fields go

| 1.3 | 2.0 |
|---|---|
| `coverage_threads[].access`, `procedure`, `on_access_failure`, `account_actions`, `treg_calls` (catalog ids, bodies, placeholders, `group_size`, `skip_replies`) | Source adapter |
| `expected_account` | Contract `account` |
| `surfaces`, `targets`, `collection`, `handles`, query text | Contract `lists.{name}.fetch` |
| `intent.interests`, `intent.excluded`, thread `interests`, `selection.exclude` | Classifier `interests`, `exclude` |
| `curation` (`decision_model`, `exclude_at`, `include_at`, `min_evidence`) | Classifier `model`, `exclude_at`, `evidence`; list `keep` |
| `treg_calls.{surface}.select` | List `keep` |
| `serendipity` | A list with `from` + `pool` and its own classifier |
| `memory_context` | Contract `memory` |
| `composition` | View |
| `execution`, `run_limits` | Run |
| `intent.purpose`, `intent.success` | Contract `note` |
| `selection.include`, `uncertain_relevance`, `evidence` prose | Dropped: the classifier's questions decide |

## Open before implementing

- `off-map`'s questions are a first guess to tune.
- `following_of` resolves the following list on import and stores it. 1.3 copies the 294 handles into the contract instead.
- The pane's Test run would take a contract and a list, then show the view for that list only.
