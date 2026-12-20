# Exa: web search and watch streams

The [exa adapter](../../../sources/exa.json) is read by Python through Exa's Search API, with `EXA_API_KEY` from the environment or `~/.config/attention-diet/.env`. A search costs what Exa charges for its search type (`costDollars.total` in the reply), and that counts against the run's budget. Calls go to Exa's default endpoint, because Exa Decisions is not served on its EU endpoint.

Every exa stream takes three extra fetch fields: `domains` (only these sites), `exclude_domains` and `search_type` (`lite`, `auto` by default, or `deep`). The window becomes Exa's published-date floor, so older pages are not returned at all.

## Search streams

`query` runs one search per query and hands every page on as an item, with its highlights as text. The classifier judges them like any other item.

```json
"agent-memory-web": {
  "fetch": { "query": ["agent memory across sessions", "long-term memory for coding agents"], "max": 20,
             "exclude_domains": ["medium.com"] },
  "classify": "agent-builders",
  "keep": { "top": 3, "min": 0.6 }
}
```

## Watch streams

A watch stream asks a question about the world, not about one item. It runs one search and attaches its questions as [Exa Decisions](https://exa.ai/docs/search/decisions). Exa answers each question once, from the top results of that search, with a probability, and adds nothing to the search's price.

```json
"model-releases": {
  "fetch": { "watch": "frontier model release announcement", "window_days": 7,
             "domains": ["anthropic.com", "openai.com", "deepmind.google"] },
  "watch": {
    "questions": {
      "shipped": { "type": "noul", "instructions": "Did a lab release a new frontier model in the window?" },
      "access": { "type": "choice", "instructions": "How can people use it?",
                  "criteria": { "preview": "A preview or waitlist.", "general": "Generally available." } }
    },
    "show_when": "shipped",
    "show_at": 0.8,
    "decision_prompt": "Treat announcements older than the window as old."
  }
}
```

| Field | Says |
|---|---|
| `questions` | Up to 100 named questions: `noul` (yes or no, with optional `criteria` for true and false), `choice` (2 to 255 named options) or `score` (2 to 10 levels, lowest first) |
| `show_when` | The question that decides: a `noul` question, or a `choice` question together with `show_on` |
| `show_on` | With a choice in `show_when`: the options that show the watch |
| `show_at` | The probability that answer must reach |
| `decision_prompt` | How Exa judges every question |

The stream shows **one line**: the newest page the search found that you were not shown before, with every answer in its reason (`shipped: 0.93; access: general 0.80; 2 new of 4 pages`). A watch stream has no `classify`, `keep` or `sort`. It is held back as:

- **Watch not settled** when `show_when` stays below `show_at`, or a choice lands on an option not in `show_on`
- **No answer** when Exa refuses the question because its results don't cover it
- **Nothing new** when the answer is settled but every page was shown in an earlier run

The pages a shown watch found are remembered like shown items, so the same news shows once. Watch lines are not traced, so label and calibrate leave them out.
