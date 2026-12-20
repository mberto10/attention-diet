---
name: explore
description: Find new angles for an Attention Diet feed and try them before anything changes — a search or source worth adding, a stream to tighten, a stream to drop. Use for "explore new angles for my feed", "what am I missing", "find new searches for my feed", "I'm curious about … lately", "which streams should I drop". For a change the user already decided, use tune.
---

# Explore

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md). Patches are written as in [tune's recipes](../tune/references/specialized-changes.md); the source guides next to them say what each source can fetch.

An angle is one change to one stream: **add** a stream, **change** one, or **drop** one. You try it, store it, and the reader decides. Nothing reaches the contract before the reader says so.

## 1. Read what there is

`PYTHON SCRIPTS/contract.py list` when the run is not named; ask only if several fit.

```sh
PYTHON SCRIPTS/explore.py context --run RUN
```

It returns the run's `lists` (what each fetches and keeps), the `classifiers`' interests and exclusions, `usage` per stream for the last 14 days (judged, kept, calls, cost), the reader's newest `marks` with their comments, and the `angles` already open or turned down.

## 2. Think of three to five angles

Work from what the reader said in this conversation first, then from the marks and comments. Never from clicks, opens or reading time: they are not recorded and not evidence.

- **Add**: a topic the reader liked several times that no stream searches for; a kind of source that is missing (the people who build a thing, when the feed only has the vendors); what the reader names as a current curiosity.
- **Change**: a stream whose kept items are often marked as not wanted, or that keeps almost everything or almost nothing.
- **Drop**: a stream that keeps little of what it reads, costs the most per kept item, or whose kept items are mostly marked down. Look for one whenever you propose to add: the feed is finite.

Leave out an angle that is already open, and one the reader turned down unless they ask for it again. Each angle needs a reason you can put in one or two sentences that the reader can check: "You marked 6 posts about X as good, all from Reddit. No stream searches for X."

Prefer a source Python reads (RSS, GitHub, YouTube, arXiv, Hugging Face papers, Reddit, Exa) and give a new stream a small `fetch.max` and a strict `keep`. A stream read through a connector also needs that connector at every run: say so in the reason.

## 3. Try each one

```sh
PYTHON SCRIPTS/explore.py trial --run RUN --input - <<'JSON'
{"contract": "C", "list": "C.thread.new-list",
 "patch": [{"op": "add", "path": "/coverage_threads/thread/lists/new-list", "value": {"fetch": {...}, "classify": "...", "keep": {...}}}]}
JSON
```

The trial reads that one stream as the patch would leave it, as a test run inside the run's budget: nothing is installed, remembered or shown in the feed. It returns `lists` (looked at, kept), `kept` (title, text, url, reason) and `charged_usd`. With `agent_tasks`, read the stream as the run skill's step 2 says, hand the items to `pipeline.py ingest --dir DIR --list LIST`, and read `pipeline.py kept --dir DIR`.

Read what it kept. Is this what the reader would want more of? When it kept noise or nothing, adjust the query or the keep rule and try again, twice at most, then let the angle go. A drop needs no trial: its evidence is in `usage` and the marks.

## 4. Store the angles that held up

```sh
PYTHON SCRIPTS/explore.py propose --run RUN --input - <<'JSON'
{"kind": "add", "title": "Agent evals in practice", "why": "You marked 6 posts about eval tooling as good, all from Reddit. No list searches for it.",
 "contract": "C", "list": "C.thread.new-list", "section": "Evals", "patch": [ ... ],
 "facts": {"source": "Exa search", "per_week": 3, "cost_week_usd": 0.02, "trial_kept": 4, "trial_judged": 22},
 "samples": [{"title": "…", "url": "https://…"}]}
JSON
```

- `title`: what the reader gets, up to 80 characters. `why`: the reason from step 2, up to 300.
- `section`: for `add`, the label of the new stream in the feed. Leave it out for `change` and `drop`.
- `facts`: only what you measured or can work out from the trial and the stream's window. `per_week` and `cost_week_usd` are estimates: round them, and leave out what you cannot support. `trial_kept` and `trial_judged` come from the trial.
- `samples`: up to five items the trial kept, with their own titles.

`propose` checks that the patch does what `kind` says and that the contract stays valid. It stores the patch, not a prepared contract, so several angles can wait side by side.

## 5. Hand over

Tell the reader the angles in plain words, each with its reason and what the trial kept, and what the trials cost together. They decide in the feed's **Explore** view, or here:

```sh
PYTHON SCRIPTS/explore.py add --run RUN --angle ID [--view FEED_VIEW]
PYTHON SCRIPTS/explore.py dismiss --run RUN --angle ID
PYTHON SCRIPTS/explore.py list --run RUN
```

`add` applies the patch through a contract proposal, as every contract change does, and gives the run's view (and each `--view`) a section for an added stream or removes the section of a dropped one. Run it only for an angle the reader chose. A new stream is read from the next run on.
