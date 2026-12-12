---
name: calibrate
description: Run a blind comparison of feed ranking against newest-first, or improve a list's classifier or keep rule from explicit feedback. Use for "test my ranking", "tune it from my feedback", "why does it keep showing hype", "calibrate the X lists".
---

# Calibrate

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md).

## For a ranking comparison

Use the [blind review](../../evals/feed/README.md) when asked to compare the timeline with other orders. For a new set, resolve the installed run and server view and run `PYTHON SCRIPTS/benchmark.py freeze --run RUN --view VIEW --id ID`. To start or resume, run `PYTHON SCRIPTS/benchmark.py review --id ID` and give the reader the local address. Only the reader rates cards. Keep held-out days reserved until explicitly requested. Use `PYTHON SCRIPTS/benchmark.py report --id ID` to report sample sizes, ties, losses and pending or inconclusive days. Keep excerpts private. Stop here for a comparison.

For a list change use traces and labels as below. Every proposed contract change needs the user's approval.

## 1. Measure

First import labels the page exported with Tune preferences that no run has picked up yet: `PYTHON SCRIPTS/labels.py collect`.

```sh
PYTHON SCRIPTS/calibrate.py report --contract C [--list C.thread.list]
```

Per list: `agreement_now`, the `wrong` items (liked but dropped, disliked but kept) with their scores and comments, `question_means` (how each interest and exclusion scored liked versus disliked items), and `better_keep_rules` computed from the stored answers. With `few_labels`, say that the evidence is thin and propose only changes the labels show clearly.

## 2. Draft a change

- **Keep rule**: take the best of `better_keep_rules` (it may add `min_evidence`). No model call needed to know its effect: its agreement is already in the report.
- **Wording**: when wrong items share a pattern the questions miss (the comments usually name it), draft a sharper exclusion or interest in the user's words. When an exclusion never separates liked from disliked items (`question_means` close), say so instead of adding another.
- **Model**: only when the user asks, or when the wrong items look like the model misread plain text.

Write the proposed contract to a file (the resolved contract with the change and `revision + 1`).

## 3. Test it on the labelled items

```sh
PYTHON SCRIPTS/calibrate.py rejudge --contract C --list C.thread.list --file PROPOSED.json
```

It asks the model again about the items of the labelled runs (one call per item, `charged_usd` reported) and returns agreement before and after, and every item that flips. Show the user the agreement change, the flips with their labels, and the cost.

## 4. Propose

If agreement improves without new disagreements the user would mind, prepare the change as `tune` does (`contract.py resolve`, then `prepare` with the patch and a reason that names the labels, for example "From 24 labels: drop roadmap and hype threads"), show it, and apply after the user agrees. Otherwise report what was tried and what did not help.
