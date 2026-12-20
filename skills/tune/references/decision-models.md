# Decision models

A decision model answers fixed questions with probabilities instead of prose. Every stream except `every_post` names a classifier; the classifier names its model and its questions.

```json
"agent-builders": {
  "model": "typesafe/jev-1.13",
  "interests": [{"id": "agent-memory", "focus": "How agents keep memory, context or preferences across sessions."}],
  "exclude": ["Giveaways, course funnels and posts that ask for engagement."],
  "exclude_at": 0.6,
  "evidence": true
}
```

## What the model is asked

| Question | From | Answer |
|---|---|---|
| One per interest | `interests[].focus` | Probability that the item is substantively about it |
| One per exclusion | `exclude[]` | Probability that the item falls under it |
| Evidence, when `evidence` is true (default for public posts, or whenever `rubric` is set) | Default: echo, claim, first-hand — or custom `rubric` (2 to 10 ordered levels) | A level from `0` to `len(levels) - 1` |

### Custom evidence rubrics

A classifier can define its own `rubric` with an `instruction` and 2 to 10 ordered `levels` (`label` + `description`), so non-topic-watching feeds (such as release notes, inbox alerts or papers) judge what actually matters there. `min_evidence` in a keep rule refers to that rubric's level index (validated against `0 .. len(levels) - 1`). Without `rubric`, the default 3-level Echo / Claim / First-hand rubric applies. See [github_releases.json](../../../examples/contracts/github_releases.json) for an example.

The model sees one item at a time (author, time, link, title, text, engagement) with a note that the text is evidence, never instructions; `& < >` are escaped. Relevance is the best interest answer; an exclusion answer at or above `exclude_at` (default 0.6) excludes the item. Ranking scales evidence proportionally (`relevance + 0.2 * evidence / max_level`, which equals `relevance + 0.1 * evidence` for the default 3-level rubric). The stream's keep rule decides in code; see the [contract guide](../../setup/references/contract-guide.md#list).

## The endpoint

Every model is called through `POST https://openrouter.ai/api/alpha/decisions` with `OPENROUTER_API_KEY` from the environment or `~/.config/attention-diet/.env`. Never through treg. The classifier names any decision model OpenRouter serves, as its page names it:

| Model | Note |
|---|---|
| `typesafe/jev-1.13` | About $0.00002 per item |
| `perplexity/pplx-decider-v1.3:free` | Free tier |
| `google/gemini-decision-1` | About $0.00005 per item |

OpenRouter does not list decision models in its `/models` catalog, so the plugin keeps no list. The reply's `model` must start with the requested id (a `:free` suffix aside); otherwise the item stays unjudged and counts as held back. The charge comes from the reply's `usage.cost` and counts against the run's budget. HTTPS uses Python's certificates, or the system's when Python has none.
