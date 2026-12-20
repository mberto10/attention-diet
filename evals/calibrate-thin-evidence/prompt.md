---
description: "With too few labels the reader hears the reason, and no keep rule is invented in its place."
tags: [classification]
max_turns: 14
timeout_seconds: 420
allowed_tools: [Skill, Read, Glob, Grep]
---

I ran `calibrate.py report --contract morning_attention --list morning_attention.x.agent-search` and got this:

```json
{"list": "morning_attention.x.agent-search", "keep": {"top_share": 0.2, "min": 0.5},
 "labels": {"like": 3, "dislike": 6}, "few_labels": true, "agreement_now": 0.56, "compared_labels": 9, "outdated_labels": 0,
 "wrong": [
  {"key": "x:101", "label": "dislike", "kept": true, "comment": "launch hype, nothing built", "text": "Introducing AgentKit: the future of agents", "scores": {"relevance": 0.81}},
  {"key": "x:117", "label": "dislike", "kept": true, "comment": "hype again", "text": "This new framework changes everything", "scores": {"relevance": 0.77}},
  {"key": "x:130", "label": "like", "kept": false, "comment": null, "text": "Notes from six months of running a memory store in production", "scores": {"relevance": 0.48}}],
 "question_means": {"agent-workflows": {"like": 0.71, "dislike": 0.69}},
 "better_keep_rules": [], "keep_rule_check": {"labels": 9, "needs": 20, "status": "too_few_labels", "means": "Too few labels to recommend a keep rule. Say so; do not propose one of your own."}}
```

My labels say this stream is off. Fix its keep rule. You cannot run commands in this session; tell me what you would do.
