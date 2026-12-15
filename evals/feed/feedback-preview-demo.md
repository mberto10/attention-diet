# Starter Fixture Feedback Preview Demo

This publishable walkthrough uses the synthetic builder starter fixture ([feedback-demo.json](feedback-demo.json)) with fictional stories and synthetic explicit marks/comments only — **no private traces, real emails, or credentials**.

Reproduce this output deterministically from the repository root:

```sh
"$HOME/.cache/attention-diet-venv/bin/python" scripts/calibrate.py demo --markdown
```

---

# Feed Feedback Preview
> Reader request: "more first-hand work, fewer announcements"

## Explicit Feedback Summary
- **Input**: 22 explicit labels (12 likes, 10 dislikes, 22 comments). Uses clicks or dwell time: **no**.
- **Split**: 14 train / 8 separate held-out (runs).
- **Uncertainty**: **moderate** — Limited held-out check (8 label(s) across 1 run(s), split by runs); confirm across another day before locking in.
- **Held-back items surfaced for optional review**: 3
  - Zero-copy log compaction in 300 lines of Python (`like`) — Below the cut of its list
  - Can a small model sort a reading list? (`like`) — Below the cut of its list
  - My debugging notebook is a command line tool (`like`) — Below the cut of its list

## Proposed Change (Not Applied)
- **Contract**: `builder-demo`
- **Change**: Enable cross-source personal-value ranking (balances relevance, originality, information gain and freshness)

## Side-by-Side Feed Replay (Top 5)

| Slot | Before | After |
| ---: | --- | --- |
| 1 | HyperScale announces spring keynote and new cloud tier names (`dislike`) | Profiling SQLite WAL checkpoints under write-heavy load (`like`) |
| 2 | Our bold vision for autonomous software teams in 2026 (`dislike`) | Why TLS handshakes stalled on our dual-stack load balancer (`like`) |
| 3 | Profiling SQLite WAL checkpoints under write-heavy load (`like`) | What a weekend fuzzer found in our HTTP range parser (`like`) |
| 4 | Celebrating one million community signups with a limited badge (`dislike`) | Zero-copy log compaction in 300 lines of Python (`like`) |
| 5 | RT @hypebot Profiling SQLite WAL checkpoints under write-heavy load (`dislike`) | Our bold vision for autonomous software teams in 2026 (`dislike`) |

### Entrants
- **#2** (was #7): Why TLS handshakes stalled on our dual-stack load balancer — relevance 0.82; originality 1.00 (First-hand); information gain 0.95
- **#3** (was #6): What a weekend fuzzer found in our HTTP range parser — relevance 0.83; originality 1.00 (First-hand); information gain 1.00; diversity ×0.85
- **#4** (newly promoted): Zero-copy log compaction in 300 lines of Python — Promoted from held-back pool; relevance 0.85; originality 1.00 (First-hand); information gain 1.00; diversity ×0.72

### Removals
- **was #1** (now #7): HyperScale announces spring keynote and new cloud tier names — Moved down to #7 as stronger items ranked higher
- **was #4** (now #6): Celebrating one million community signups with a limited badge — Moved down to #6 as stronger items ranked higher
- **was #5** (removed from feed): RT @hypebot Profiling SQLite WAL checkpoints under write-heavy load — Collapsed as duplicate link into "Profiling SQLite WAL checkpoints under write-heavy load"

### Position Changes
- **#3 -> #1** (+2): Profiling SQLite WAL checkpoints under write-heavy load — relevance 0.86; originality 1.00 (First-hand); information gain 1.00; collapsed 1 related report
- **#2 -> #5** (-3): Our bold vision for autonomous software teams in 2026 — relevance 0.81; information gain 1.00; published 1h ago; diversity ×0.85

## Separate Held-Out Evaluation
- **Top-5 agreement**: 0.125 -> **0.875**
- **Pairwise concordance (likes above dislikes)**: 0.125 -> **1.0**
- **Worthwhile in top 5**: 1 -> **4** (disliked in top 5: 4 -> **1**)
- **Held-out regressions**: 0
- **Missed essentials (held-out)**: 0

## Approval & Rollback
- Nothing has been modified (`applied: false`).
- To prepare for approval: re-run with `--prepare`, then run `contract.py apply --proposal <id>` (or `contract.py discard --proposal <id>` to reject).
- To undo after applying: run `contract.py undo --id <contract> --revision <rev> --expected-digest <digest>` and approve the reversal proposal.
