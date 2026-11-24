# Attention contract 2.0 (draft)

A draft of a leaner contract. Nothing here is implemented, and the installed contracts stay on 1.3. The files in this folder show exactly what 2.0 would look like for one contract, `morning_attention`, that pulls from email, X and the open web. The diagram is [contract-v2.drawio](../diagrams/contract-v2.drawio).

## The model

Your attention is pulled in many directions. A contract names one occasion, such as the morning, and says what deserves attention there. It has coverage threads, one per source. Each thread has lists: accounts to read, searches to run, a mailbox query. Every list does the same four steps:

```
fetch (source adapter) → drop what was already shown (memory) → classify (decision model) → keep (rule)
```

Access is not a judgement. It decides which candidates exist, so it lives in a source adapter written once per service. Curation and serendipity are judgements: the same kind of candidates asked different questions. Both are classifiers.

## Levels

```
contract                     morning_attention
  memory                     one store for the whole contract
  classifiers.{name}         needs-me, agent-builders, off-map, inspiring
  coverage_threads.{thread}  email, x, web
    source                   the adapter id: gmail, x-treg, parallel-web
    account                  only where the adapter checks one (Gmail)
    lists.{list}             inbox; people, following, agent-search, off-map; inspiring-posts
      fetch | from + pool    what to read
      classify               a classifier name, or none
      keep                   the rule
```

A classifier is defined once per contract and used by any list in any thread. A view addresses a list as `contract.thread.list`, for example `morning_attention.web.inspiring-posts`.

## Five pieces

| Piece | File | Says | Changes |
|---|---|---|---|
| Source adapter | [sources/gmail.json](sources/gmail.json), [sources/x-treg.json](sources/x-treg.json), [sources/parallel-web.json](sources/parallel-web.json) | How a service is read, read-only: access, account check, fetch kinds, item identity | Rarely, with the plugin |
| Contract | [contracts/morning_attention.json](contracts/morning_attention.json) | One occasion: its coverage threads with their lists, the classifiers and memory | Often; this is what you tune |
| Classifier | Inside the contract | The questions, the model and when an exclusion counts | Often |
| View | [views/morning.json](views/morning.json) | Which lists appear, in which sections, in which template | Sometimes |
| Run | [runs/morning.json](runs/morning.json) | Which contracts, which view, the budget, the output file | Rarely; the scheduled task points at it |

A thread references its source by id. A view references lists. A run references contracts and a view. Nothing points back.

## The three threads of `morning_attention`

| Thread | Source | List | Fetch | Classify | Keep |
|---|---|---|---|---|---|
| email | gmail | inbox | query `in:inbox newer_than:2d -category:promotions -category:forums` | needs-me | threshold 0.7 |
| x | x-treg | people | 3 accounts | none | every post |
| x | x-treg | following | the accounts @Max684229882063 follows | agent-builders | top 20%, min 0.5 |
| x | x-treg | agent-search | the agent keyword search, min_faves:50 | agent-builders | top 20%, min 0.5 |
| x | x-treg | off-map | what following and agent-search did not keep | off-map | top 2, min 0.6 |
| web | parallel-web | inspiring-posts | 3 Parallel searches, last 7 days | inspiring | top 3, min 0.6 |

Two kinds of serendipity are shown. `x.off-map` asks a different question of what the X lists turned down. `web.inspiring-posts` runs its own open searches and keeps only the best three.

## Classifier

A classifier turns its fields into questions for the decision model, one call per item:

- one question per interest: does the item match it (0 to 1)
- one question per exclusion: does the item hit it (0 to 1)
- with `evidence: true`, one more: echo, claim or first-hand

Relevance is the best interest answer. An item is excluded when any exclusion answer reaches `exclude_at`. Private mail sets `evidence: false`.

## List

`fetch` names one fetch kind of the thread's source adapter, with its values and a `max`:

| Source | Fetch kinds |
|---|---|
| gmail | `query` |
| x-treg | `accounts`, `following_of`, `query` (one or several) |
| parallel-web | `query` (one or several), with `objective`, `per_query`, `window_days` |

`from` + `pool: not_kept` builds a list from candidates that other lists of the same thread fetched but did not keep.

`keep` is one of four rules. Each is applied after exclusions:

| Rule | Keeps | Model call |
|---|---|---|
| `"every_post"` | Every new item | None |
| `{"threshold": t}` | Items with relevance ≥ t | One per item |
| `{"top_share": s, "min": m}` | The best ceil(s × judged) items with relevance ≥ m, at least one | One per item |
| `{"top": n, "min": m}` | The best n items with relevance ≥ m | One per item |

Ranking is relevance plus 0.1 × evidence.

## One run

1. The scheduled task reads `runs/morning.json`: contract morning_attention, view morning, $0.15 and 8 minutes.
2. Per coverage thread: load the source adapter, check access and the account.
3. Per list: fetch, drop already shown items, classify, keep. Lists with `from` run last in their thread.
4. Each list writes one decision record per item:

   ```json
   { "contract": "morning_attention", "thread": "web", "list": "inspiring-posts",
     "id": "https://…", "author": "example.com", "classifier": "inspiring",
     "scores": { "worth-reading": 0.82, "exclude": 0.1, "evidence": 1.0 },
     "kept": true, "reason": "Among the best 3 of this list: worth-reading 0.82" }
   ```

5. The view collects the kept records into its sections. The agent writes one line per kept item, and the page is rendered to `latest/morning.html`.
6. Memory saves the items that were shown.

The budget is checked after every call. When it runs out, the run stops collecting and renders what it has. The web thread costs about $0.003 for its searches plus one Jev call per page.

## Where the 1.3 fields go

| 1.3 | 2.0 |
|---|---|
| `coverage_threads[]` (array, one source each) | `coverage_threads.{thread}` (named, one source each) |
| `coverage_threads[].access`, `procedure`, `on_access_failure`, `account_actions`, `treg_calls` (catalog ids, bodies, placeholders, `group_size`, `skip_replies`) | Source adapter |
| `expected_account` | Thread `account` |
| `surfaces`, `targets`, `collection`, `handles`, query text | Thread `lists.{list}.fetch` |
| `intent.interests`, `intent.excluded`, thread `interests`, `selection.exclude` | Classifier `interests`, `exclude` |
| `curation` (`decision_model`, `exclude_at`, `include_at`, `min_evidence`) | Classifier `model`, `exclude_at`, `evidence`; list `keep` |
| `treg_calls.{surface}.select` | List `keep` |
| `serendipity` | A list with its own classifier: `from` + `pool`, or its own searches |
| `memory_context` | Contract `memory` |
| `composition` | View |
| `execution`, `run_limits` | Run |
| `intent.purpose`, `intent.success` | Contract `note` |
| `selection.include`, `uncertain_relevance`, `evidence` prose | Dropped: the classifier's questions decide |

## Open before implementing

- The questions of `off-map` and `inspiring` and the three web queries are first guesses to tune.
- `following_of` resolves the following list on import and stores it. 1.3 copies the 294 handles into the contract instead.
- Gmail is read by the agent through the connector; X and the web are fetched by Python through treg.
- The pane's Test run would take a contract, a thread and a list, then show the view for that list only.
