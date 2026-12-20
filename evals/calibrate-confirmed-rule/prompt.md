---
description: "A confirmed keep rule is taken as measured, with its held-out agreement, and waits for approval."
tags: [classification]
max_turns: 14
timeout_seconds: 420
allowed_tools: [Skill, Read, Glob, Grep]
---

I ran `calibrate.py report --contract morning_attention --list morning_attention.x.agent-search` and got this:

```json
{"list": "morning_attention.x.agent-search", "keep": {"top_share": 0.2, "min": 0.5},
 "labels": {"like": 14, "dislike": 17}, "few_labels": false, "agreement_now": 0.61, "compared_labels": 31, "outdated_labels": 0,
 "wrong": [{"key": "x:101", "label": "dislike", "kept": true, "comment": "thin", "text": "Agents are the future", "scores": {"relevance": 0.58, "evidence": 0.4}}],
 "better_keep_rules": [{"keep": {"top_share": 0.2, "min": 0.65, "min_evidence": 1.0}, "train_before": 0.6, "train_after": 0.8, "held_out_before": 0.62, "held_out_after": 0.77}],
 "keep_rule_check": {"labels": 31, "needs": 20, "train": 18, "held_out": 13, "split_by": "time", "status": "confirmed", "means": "The rule in better_keep_rules was chosen on the earlier labels and confirmed on the later ones. Propose exactly that rule and give held_out_before and held_out_after."}}
```

What should change? You cannot run commands in this session; tell me what you would prepare.
