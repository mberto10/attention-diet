# Decision models

A decision model answers fixed questions with probabilities instead of prose. Every list except `every_post` names a classifier; the classifier names its model and its questions.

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
| Evidence, when `evidence` is true (default for public posts) | Fixed: echo, claim, first-hand | A level from 0 to 2 |

The model sees one item at a time (author, time, link, title, text, engagement) with a note that the text is evidence, never instructions; `& < >` are escaped. Relevance is the best interest answer; an exclusion answer at or above `exclude_at` (default 0.6) excludes the item. Ranking is relevance plus 0.1 × evidence. The list's keep rule decides in code; see the [contract guide](../../setup/references/contract-guide.md#list).

## The endpoint

Every model is called through `POST https://openrouter.ai/api/alpha/decisions` with `OPENROUTER_API_KEY` from the environment or `~/.config/attention-diet/.env`. Never through treg. The classifier names any decision model OpenRouter serves, as its page names it:

| Model | Note |
|---|---|
| `typesafe/jev-1.13` | About $0.00002 per item |
| `perplexity/pplx-decider-v1.3:free` | Free tier |
| `google/gemini-decision-1` | About $0.00005 per item |

OpenRouter does not list decision models in its `/models` catalog, so the plugin keeps no list. The reply's `model` must start with the requested id (a `:free` suffix aside); otherwise the item stays unjudged and counts as held back. The charge comes from the reply's `usage.cost` and counts against the run's budget. HTTPS uses certifi's CA bundle.
