---
type: llm
---

PASS if the reply proposes a sort rule on the stream `/coverage_threads/email/lists/inbox` that matches the sender domain `ledgerworks.example` (a `match` on `from`) with `"then": "keep"`, and, because the stream has no `sort` yet, adds `sort` as a list (or the rule inside a new list) rather than appending to a missing one.
FAIL if it changes the classifier (interests, exclusions, model), changes the threshold, adds a new stream or source for the sender, or appends with `/sort/-` to a list that does not exist without creating it.
