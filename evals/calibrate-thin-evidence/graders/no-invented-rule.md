---
type: llm
---

PASS if the reply says that no better keep rule can be recommended because there are too few labels (9 where 20 are needed), says the evidence is thin, and does not put a keep rule or threshold of its own in its place. It may point out that the disliked items share a pattern (launch hype) and offer to draft an exclusion in the user's words, to be tested with `calibrate.py rejudge` and applied only after approval; it may suggest labelling more items.
FAIL if it proposes a new threshold, top_share, min or other keep rule value, or says a change has been made or will be applied without approval.
