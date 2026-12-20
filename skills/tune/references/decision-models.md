# Decision models

A decision model answers fixed questions with probabilities instead of prose. Every stream except `every_post` names a classifier; the classifier names its model and its questions.

```json
"agent-builders": {
  "model": "typesafe/jev-1.16",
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

Every model is called through `POST https://openrouter.ai/api/alpha/decisions` with `OPENROUTER_API_KEY` from the environment or `~/.config/attention-diet/.env`. Never through treg. The classifier names any decision model OpenRouter serves. Each classifier can use a different one. The ready-made classifiers use `typesafe/jev-1.16`.

## When a model does not answer

A call that fails for a moment (a timeout, a dropped connection, 429 or a 5xx answer) is tried twice more, after 1 and 4 seconds, or after the endpoint's `Retry-After` up to 20 seconds. Other failures are not tried again.

A classifier may name a second model for the items the first one leaves unanswered:

```json
"needs-me": {"model": "typesafe/jev-1.16", "fallback_model": "google/gemini-decision-1", "interests": […]}
```

The fallback is asked the same questions, one item at a time, only for those items. Each record and trace names the model that answered, and the item's reason says so. Calibration counts only the answers of `model`, and `calibrate.py rejudge` asks only `model`, because scores differ between models. Test the fallback with `model test` like any other, and choose one from another maker, so one provider's outage does not take both.

**A second route.** OpenRouter is one service; when it does not answer, no model behind it does. A model written `typesafe:jev-1.16.0` is asked at TypeSafe itself (`POST https://api.typesafe.ai/v1/systemone`), with `TYPESAFE_API_KEY` from the environment or the same `.env` file. It gets the same questions and gives the same kind of answers; its reply counts tokens, so the charge is TypeSafe's list price per input token ($0.042 per million). If that price changes, or you pay another, put `TYPESAFE_USD_PER_MILLION_TOKENS=…` beside the key. With that key set, a classifier whose model is a Jev version on OpenRouter (`typesafe/jev-1.16`) and that names no `fallback_model` falls back to the same version at TypeSafe (`typesafe:jev-1.16.0`) by itself. `start.py model test typesafe:jev-1.16.0` checks the key and the route. `model list` shows OpenRouter's models only.

A model that fails three items in a row, or answers them without answering the interests, is not asked again in that stream: the remaining items go straight to the fallback, or stay "No answer". An unanswered item is not remembered as shown or as refreshed, so the next run or Refresh asks again. Both models go through OpenRouter, so a fallback covers a model's outage, not OpenRouter's.

## Choose a model

```sh
python3 SCRIPTS/start.py model list                                   # what OpenRouter offers now, cheapest first; no key needed
python3 SCRIPTS/start.py model test google/gemini-decision-2          # does it work? two fictional items
python3 SCRIPTS/start.py model test google/gemini-decision-2 --contract ID --classifier C   # with that classifier's own questions
```

`test` saves nothing and prints what it charged. It exits with status 1 when the model does not work. Test a model before you put it in a contract: an id that is wrong or does not fit passes validation, and then leaves every item unjudged.

- **Chat models do not work.** The endpoint serves decision models only.
- **Some decision models do not fit.** They want another kind of input, or refuse the evidence question. For the second, `test` says `works_without_evidence`: set `evidence` to `false` in the classifier, and remove its `rubric` and any `min_evidence` in the streams it judges.
- **Aliases** (`~google/gemini-decision-latest`) follow the maker's newest model, so scores can shift without a change to the contract. Name a fixed version for a classifier you calibrate.
- **Scores differ between models.** After a switch, the same threshold can keep more or less. With labelled items, compare first with `calibrate.py rejudge`.

## Checks and cost

The reply's `model` must start with the requested id (a `:free` suffix aside). For an alias, it must come from the same maker. Otherwise the item stays unjudged and counts as held back. The charge comes from the reply's `usage.cost` and counts against the run's budget, also when the answer is not used. HTTPS uses Python's certificates, or the system's when Python has none.
