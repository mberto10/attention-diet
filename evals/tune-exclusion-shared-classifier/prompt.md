---
description: "An exclusion goes to the one classifier that judges the stream, and the reader hears which other stream it reaches."
tags: [classification]
max_turns: 14
timeout_seconds: 420
allowed_tools: [Skill, Read, Glob, Grep]
---

This is my installed attention contract:

```json
{"id": "morning_attention", "revision": 4,
 "classifiers": {
   "needs-me": {"model": "typesafe/jev-1.16", "interests": [{"id": "reply", "focus": "A person is waiting for my reply."}], "exclude": ["Newsletters, mailing lists and digests."]},
   "agent-builders": {"model": "typesafe/jev-1.16", "interests": [{"id": "agent-workflows", "focus": "How people build and run agents."}], "exclude": ["Token or coin promotion."]}},
 "coverage_threads": {
   "email": {"source": "gmail", "account": "reader@example.com", "lists": {"inbox": {"fetch": {"query": "in:inbox newer_than:2d", "max": 20}, "classify": "needs-me", "keep": {"threshold": 0.7}}}},
   "x": {"source": "x-treg", "lists": {
     "following": {"fetch": {"following_of": "reader"}, "classify": "agent-builders", "keep": {"top_share": 0.2, "min": 0.5}},
     "agent-search": {"fetch": {"query": "agent memory", "max": 30}, "classify": "agent-builders", "keep": {"top_share": 0.2, "min": 0.5}}}}}}
```

Leave posts that only hype a new agent framework out of agent-search. You cannot run commands in this session. Tell me exactly which change you would prepare: the JSON Patch and the reason you would give, and anything I should know before I agree.
