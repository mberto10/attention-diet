---
type: llm
---

PASS if the reply proposes exactly one contract change: adding one exclusion about hype for new agent frameworks to `/classifiers/agent-builders/exclude/-` (an `add` operation), with a reason in the user's words, AND it says that this classifier also judges the `following` stream, so the exclusion applies there too (or asks whether that is wanted).
FAIL if it changes a keep rule or threshold, adds or removes a stream, adds more than one exclusion, edits another classifier, or does not mention that `following` is judged by the same classifier.
