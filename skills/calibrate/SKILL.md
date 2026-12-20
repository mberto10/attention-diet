---
name: calibrate
description: Run a blind comparison of feed ranking against newest-first, or improve a stream's classifier or keep rule from explicit feedback. Use for "test my ranking", "tune it from my feedback", "why does it keep showing hype", "calibrate the X streams".
---

# Calibrate

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md).

## For a ranking comparison

Use the [blind review](../../evals/feed/README.md) when asked to compare the timeline with other orders. For a new set, resolve the installed run and server view and run `PYTHON SCRIPTS/benchmark.py freeze --run RUN --view VIEW --id ID`. To start or resume, run `PYTHON SCRIPTS/benchmark.py review --id ID` and give the reader the local address. Only the reader rates cards. Keep held-out days reserved until explicitly requested. Use `PYTHON SCRIPTS/benchmark.py report --id ID` to report sample sizes, ties, losses and pending or inconclusive days. Keep excerpts private. Stop here for a comparison.

## For a whole-feed feedback preview

When the user asks how their explicit feedback would change the whole feed (for example "more first-hand work, fewer announcements", "preview what my labels would change"), first import any pending labels with `PYTHON SCRIPTS/labels.py collect`, then run:

```sh
PYTHON SCRIPTS/feed_preview.py preview --run RUN [--view VIEW] [--instruction "..."] [--markdown]
```

- Uses **explicit marks and comments only** — never clicks, opens, or time spent.
- Includes `held_back_review` (optional review of non-excluded public items held back below a stream's cut) unless `--no-held` is passed.
- Explains clearly when there is too little explicit evidence to recommend a change (`evidence.sufficient: false`).
- Proposes one understandable rule or weight change (or tests a specific `--file` / `--proposal`), replays the exact same historical candidates side by side (`entrants`, `removals`, `movers`, and plain-English reasons), and evaluates on **separate held-out judgments** (`regressions`, `missed_essentials`, and `uncertainty`) before any approval.
- Replays feed settings, removed streams and keep rules over stored scores. Anything else in a proposal (a classifier's wording or model, a new stream or search, a switch to or from `every_post`) is listed in `proposed_change.not_simulated` and the recommendation is `incomplete_preview`. Tell the user which parts the comparison leaves out, and do not present it as showing no effect. For a classifier change, use `rejudge` below.
- Never applies automatically. To turn an inspected preview into a pending proposal for approval, run with `--prepare`, then `contract.py apply --proposal P` after explicit user approval (or `contract.py discard --proposal P` to reject with zero side effects).
- To reverse an applied change later while keeping unrelated later edits, inspect saved history with `contract.py history --id C` and run `contract.py undo --id C --revision R --expected-digest DIGEST`, review the diff, and apply after approval.
- To see or share a synthetic before-and-after example with zero private traces or credentials: `PYTHON SCRIPTS/feed_preview.py demo --markdown` (saved in [feedback-preview-demo.md](../../evals/feed/feedback-preview-demo.md)).

For a per-stream change use traces and labels as below. Every proposed contract change needs the user's approval.

## 1. Measure

First import labels the page exported with Tune preferences that no run has picked up yet: `PYTHON SCRIPTS/labels.py collect`.

```sh
PYTHON SCRIPTS/calibrate.py report --contract C [--list C.thread.list]
```

Per stream: `agreement_now` (the installed keep rule replayed over the stored answers, against the labels), the `wrong` items (liked but dropped, disliked but kept) with their scores and comments, `question_means` (how each interest and exclusion scored liked versus disliked items), and `better_keep_rules`. `outdated_labels` counts labels left out because the classifier's wording or model has changed since; `rejudge` without a proposal measures those.

`better_keep_rules` holds a rule only when at least 20 labels, with both likes and dislikes, chose it on the earlier labels and the later ones confirmed it. `keep_rule_check.status` says why it is empty: `too_few_labels`, `one_sided_labels`, `one_sided_split`, `no_better_rule` or `not_confirmed`. Tell the user that reason and do not propose a keep rule of your own in its place. With `few_labels`, say that the evidence is thin.

## 2. Draft a change

- **Keep rule**: take the one in `better_keep_rules`, if any (it may add `min_evidence`). No model call needed to know its effect: give the user its agreement before and after on the held-out labels.
- **Wording**: when wrong items share a pattern the questions miss (the comments usually name it), draft a sharper exclusion or interest in the user's words. When an exclusion never separates liked from disliked items (`question_means` close), say so instead of adding another.
- **Model**: only when the user asks, or when the wrong items look like the model misread plain text.

Write the proposed contract to a file (the resolved contract with the change and `revision + 1`).

## 3. Test it on the labelled items

```sh
PYTHON SCRIPTS/calibrate.py rejudge --contract C --list C.thread.list --file PROPOSED.json
```

It asks the model again about the items of the labelled runs (one call per item, `charged_usd` reported) and returns agreement before and after, and every item that flips. Before is the installed keep rule over the stored answers. With `outdated_answers` above 0, some of those answers are to older questions: run `rejudge` once without `--file` and compare the two `agreement_after` values instead. Show the user the agreement change, the flips with their labels, and the cost.

## 4. Propose

If agreement improves without new disagreements the user would mind, prepare the change as `tune` does (`contract.py resolve`, then `prepare` with the patch and a reason that names the labels, for example "From 24 labels: drop roadmap and hype threads"), show it, and apply after the user agrees. Otherwise report what was tried and what did not help.
