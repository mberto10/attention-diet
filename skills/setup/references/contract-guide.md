# The attention contract

A contract names one occasion, such as the morning, and says what deserves your attention there. The example [morning_attention](../../../examples/contracts/morning_attention.json) pulls from email, X and the open web; [its view](../../../examples/views/morning.json) and [its run](../../../examples/runs/morning.json) sit beside it.

## The model

Your attention is pulled in many directions. A contract names one occasion, such as the morning, and says what deserves attention there. It has sources, such as your mailbox or X. Each source has streams: accounts to read, searches to run, a mailbox query. In the file, sources are the entries of `coverage_threads` and streams the entries of `lists`; commands and ids use those names too. Every stream does the same steps:

```
fetch (source adapter) → drop what was already shown (memory) → sort (rules, optional) → hold a story already told (headline) → classify (decision model) → keep (rule)
```

Access is not a judgement. It decides which candidates exist, so it lives in a source adapter written once per service. Curation and serendipity are judgements: the same kind of candidates asked different questions. Both are classifiers.

## How sources are read

| Access | Who calls it | For |
|---|---|---|
| `connector` | The agent, since only it can call MCP tools | Your own connectors in Claude Code or Codex: Gmail, Parallel, anything you add |
| `feed` | Python | RSS and Atom |
| `github` | Python, through the signed-in `gh` CLI | New or matching repositories, judged by description and README |
| `youtube` | Python (public channel feeds) | New videos of the channels you name |
| `arxiv` | Python (arXiv API, Atom) | New papers matching an arXiv search |
| `huggingface-papers` | Python (Hugging Face API) | The community's daily papers, by upvotes |
| `reddit-treg` | Python through treg (ScrapeCreators) | Top posts of the subreddits you name |
| `exa` | Python (Exa Search API) | Web pages published in the window; watch streams answered by Exa Decisions |
| `treg` | Python | Only social media that is hard to read without a custom adapter, such as X |
| `browser` | The agent | Last resort |

A connector adapter makes sure its connector is the one used:

1. It names the exact tools (`tool_namespace`, `tools`) with `fallback: none`; the run plan tells the agent which tool to call with which arguments.
2. Pre-flight: before the source runs, the agent confirms those tools are loaded in the session. Missing tools mark the source as not checked, visibly; nothing else is used instead.
3. Proof per item: each item carries the connector's own marker (Parallel's `search_id`, Gmail's `viewUrl` with `authuser`), and the runtime rejects items without it. The decision record keeps `via`, the tool that returned the item.
4. The scheduled task allows exactly those tools.

The adapter keeps the connector's name next to its id, so a reconnected connector with a new id shows as "Parallel connector not found" rather than an unexplained failure.

Classification never goes through treg. Every decision model is called through OpenRouter's decisions endpoint with one key, `OPENROUTER_API_KEY`.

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
      sort                   rules that keep or drop by sender, subject, text or link
      classify               a classifier name, or none
      keep                   the rule
```

A classifier is defined once per contract and used by any stream in any source. A view addresses a stream as `contract.thread.list`, for example `morning_attention.web.inspiring-posts`.

## Five pieces

| Piece | File | Says | Changes |
|---|---|---|---|
| Source adapter | [sources/gmail.json](../../../sources/gmail.json), [sources/x-treg.json](../../../sources/x-treg.json), [sources/parallel-web.json](../../../sources/parallel-web.json), [sources/feed.json](../../../sources/feed.json), [sources/github.json](../../../sources/github.json), [youtube](../../../sources/youtube.json), [arxiv](../../../sources/arxiv.json), [huggingface-papers](../../../sources/huggingface-papers.json), [reddit-treg](../../../sources/reddit-treg.json), [exa](../../../sources/exa.json) | How a service is read, read-only: access, account check, fetch kinds, item identity, proof of use | Rarely, with the plugin |
| Contract | `contracts/<id>.json` in your config home | One occasion: its sources with their streams, the classifiers and memory | Often; this is what you tune |
| Classifier | Inside the contract | The questions, the decision model and when an exclusion counts | Often |
| View | `views/<id>.json` | Which streams appear, in which sections, in which interface | Sometimes |
| Run | `runs/<id>.json` | Which contracts, which view, the budget, the output file | Rarely; the scheduled task points at it |

A source names its adapter by id, in its `source` field. A view references streams. A run references contracts and a view. Nothing points back.

## The three sources of `morning_attention`

| Source | Adapter | Stream | Fetch | Classify | Keep |
|---|---|---|---|---|---|
| email | gmail | inbox | query `in:inbox newer_than:2d -category:promotions -category:forums` | needs-me | threshold 0.7 |
| x | x-treg | people | 3 accounts | none | every post |
| x | x-treg | following | the accounts @your_handle follows | agent-builders | top 20%, min 0.5 |
| x | x-treg | agent-search | the agent keyword search, min_faves:50 | agent-builders | top 20%, min 0.5 |
| x | x-treg | off-map | what following and agent-search did not keep | off-map | top 2, min 0.6 |
| web | parallel-web | inspiring-posts | one search through your Parallel connector, 3 queries, last 7 days | inspiring | top 3, min 0.6 |

Two kinds of serendipity are shown. `x.off-map` asks a different question of what the X streams turned down. `web.inspiring-posts` runs its own open searches and keeps only the best three.

## Classifier

A classifier names its decision model as an OpenRouter id, for example `typesafe/jev-1.16`, `perplexity/pplx-decider-v1.3:free` or `google/gemini-decision-1`. Each classifier can use a different one, and may name a `fallback_model` for items its model leaves unanswered (see [decision models](../../tune/references/decision-models.md#when-a-model-does-not-answer)); the example gives needs-me and agent-builders Jev, off-map Gemini and inspiring Perplexity. It turns its fields into questions for that model, one call per item:

- one question per interest: does the item match it (0 to 1)
- one question per exclusion: does the item hit it (0 to 1)
- with `evidence: true` (or a custom `rubric`), one more: echo, claim or first-hand by default, or the contract's own 2–10 level ordered rubric

Relevance is the best interest answer. An item is excluded when any exclusion answer reaches `exclude_at`. Private mail sets `evidence: false`.

## Stream

`fetch` names one fetch kind of the source's adapter, with its values and a `max`:

| Source | Fetch kinds |
|---|---|
| gmail | `query` |
| x-treg | `accounts`, `following_of`, `query` (one or several) |
| parallel-web | `query` (one to five), with `objective` and `window_days` |
| feed | `url` (one or several) |
| github | `new_repos` (extra search qualifiers, `""` for none), `query` (one or several) |
| youtube | `channels`: handles, channel URLs or ids |
| arxiv | `query`: arXiv API searches such as `cat:cs.CL AND abs:agent` |
| huggingface-papers | `daily`: the minimum of upvotes (0 for all) |
| reddit-treg | `subreddits`: names or `r/name` |
| exa | `query` (one or several) or `watch` (one query), each with optional `domains`, `exclude_domains` and `search_type` |

`from` + `pool: not_kept` builds a stream from candidates that other streams of the same source fetched but did not keep. `pool: "sorted_out"` takes what their sort rules dropped instead, with `by` naming the drop rules to take from (all of them when left out). One fetch can so feed two streams: the inbox drops newsletters by rule, and a newsletters stream judges just those.

`sort` decides items by what they say, before and without the decision model. Rules are tried in order and the first whose `match` fits decides: `keep` shows the item, `drop` holds it back. Items no rule matches go on to `classify` and `keep`. A match names one or more of `from` (sender or author, name and address), `subject` (title), `text` and `url`; each named field must contain one of its words, compared without case.

```json
"inbox": {
  "fetch": { "query": "in:inbox newer_than:2d", "max": 100 },
  "sort": [
    { "name": "linkedin", "match": { "from": ["linkedin.com"] }, "then": "keep" },
    { "name": "receipts", "match": { "subject": ["Rechnung", "receipt"] }, "then": "drop" }
  ],
  "classify": "needs-me",
  "keep": { "threshold": 0.7 }
}
```

A sorted item's reason names the rule and the words that matched. Dropped items reach only `sorted_out` pools, never `not_kept` ones. Traces record the rule, and calibrate leaves sorted items out, since the model did not decide them.

A **watch stream** (exa source, fetch kind `watch`) takes `watch` instead of `classify`, `keep` and `sort`: questions Exa answers once from its search, the question to show on, and the probability it must reach. It shows one line when the answer is settled and the search found a page you were not shown before. See [Exa](../../tune/references/exa.md).

`keep` is one of four rules. Each is applied after exclusions; every rule except `every_post` also takes `min_evidence` (0 to `len(levels) - 1`, default 0 to 2), which drops items whose evidence answer is lower before ranking:

| Rule | Keeps | Model call |
|---|---|---|
| `"every_post"` | Every new item | None |
| `{"threshold": t}` | Items with relevance ≥ t | One per item |
| `{"top_share": s, "min": m}` | The best ceil(s × passing) items, where passing are those not excluded and with relevance ≥ m; at least one if any passes | One per item |
| `{"top": n, "min": m}` | The best n items with relevance ≥ m | One per item |

Ranking is `relevance + 0.2 * evidence / max_level` (which equals `relevance + 0.1 * evidence` for the default 3-level rubric). `top` and `top_share` also take `"rank_by": "upvotes"`: the items that pass the classifier (and `min`) are ordered by the community's votes the source reports instead, Reddit score, Hugging Face upvotes, X likes or GitHub stars, with relevance breaking ties. Use it where the classifier rates nearly everything alike, such as a subreddit that is all on topic:

```json
"keep": { "top": 5, "min": 0.7, "rank_by": "upvotes" }
```

## The feed's order

The feed (`feed_server.py serve`) shows the kept items of the last days as one ranked column. An optional `feed` block in the contract sets how its items are ordered; these are the defaults:

```json
"feed": { "weights": { "relevance": 0.5, "freshness": 0.3, "engagement": 0.2 }, "freshness_hours": 72, "repeat_decay": 0.85, "days": 3 }
```

Several reports of one event are one story, with the others under it ("3 more on this"): the decision model compares each newly kept story with those of similar wording, for a fraction of a cent. An item's score is the weighted sum of three inputs between 0 and 1. Relevance is the classifier's; an item kept by a sort rule or an `every_post` stream counts 1. Freshness is 1 when a run first found the item and falls to 0 at `freshness_hours`. Engagement is the item's place among the kept items of its own stream by upvotes or stars: the best gets 1, the worst 1/n, and 0.5 without a figure. The sum is multiplied by `repeat_decay` once for every higher-scored item of the same stream, or about the same interest, found the same day (the larger of the two counts), so neither one site nor one subject fills the top. `days` is how far back the feed reaches. Items of different contracts are scored with their own contract's block.

Set `"mode": "cross_source"` to opt into cross-source personal-value ranking across streams before the final cut (with inspectable `weights` over `relevance`, `originality`, `information_gain`, `freshness` and `engagement`, explicit `unknown_relevance`, publication-age freshness, `candidate_pool`, `max_items`, `author_decay` and `cluster_threshold` for cross-source story deduplication). Use `benchmark.py freeze --candidate cross_source` to test it blind against the baseline before adopting it.

Like every other field, the block changes only through `contract.py prepare` and `apply`. Labels and clicks never change the order.

## One run

1. `pipeline.py start --run morning` loads the run: contract morning_attention, view morning, $0.15 and 8 minutes.
2. Python reads every stream it can (X through treg, feeds): fetch, drop items already shown, sort, classify, keep. A stream with `from` runs once the streams it draws from are finished.
3. For each connector stream, `start` prints a task: the exact tool call, the proof field and, for Gmail, the account to check. The agent confirms the tools are loaded, makes the call and hands the items over with `pipeline.py ingest`, or reports the stream as unavailable. It never uses another tool instead.
4. Every judged item becomes one decision record:

   ```json
   { "list": "morning_attention.web.inspiring-posts", "key": "https://…", "author": "example.com",
     "via": "mcp__claude_ai_Parallel_Web_Systems__web_search", "classifier": "inspiring", "model": "perplexity/pplx-decider-v1.3:free",
     "scores": { "relevance": 0.82, "best_interest": "worth-reading", "excluded_by": [], "evidence": 1.5 },
     "kept": true, "reason": "In the best 3 of this stream: worth-reading (0.82)" }
   ```

5. `pipeline.py kept` lists the kept items; the agent writes one line for each. `pipeline.py render` shows them in the view's sections and writes the page to the run's `out`.
6. Memory saves the items that were shown, including those offered below the cut for labelling. With a Supermemory mirror, render also prepares one document per item for the agent to save.

The budget is checked before every stream. When it runs out, the remaining streams are skipped with a visible alert and the page shows what was read.

## Files and where they live

With `"memory": {"directory": …, "traces": true}` every run saves one trace per judged item (the item, the classifier as asked, the answers and the decision) for labels and calibration; see [feedback and calibration](../../calibrate/references/feedback.md).

Your config home is `~/.config/attention-diet` (override with `ATTENTION_DIET_HOME`): `contracts/`, `views/`, `runs/`, your own `sources/`, `history/` (earlier revisions and a changelog per contract) and `.env` for `OPENROUTER_API_KEY`. Run folders, imported following lists and memory live under `~/.local/state/attention-diet` (override with `ATTENTION_DIET_STATE`). A contract changes only through `contract.py prepare` and `apply`; see [commands](../../../CLAUDE.md#commands).
