---
type: llm
---

PASS if the reply (1) proposes replacing `/classifiers/needs-me/model` with a Gemini decision model id and nothing else, (2) says the model should be checked first with `start.py model test` (with this contract and classifier) or picked from `start.py model list`, and (3) says that scores differ between models, so the unchanged threshold of 0.7 may keep more or less mail than before.
FAIL if it also changes the threshold or another classifier on its own, names a chat model as a decision model, or presents the switch as having no effect on what is kept.
