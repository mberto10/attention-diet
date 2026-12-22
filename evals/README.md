# Attention Diet evaluations

Run these checks from the repository root with Python 3.9 or later. The default runner uses synthetic inputs, disposable profiles and the plugin's own CLI. No network, accounts, credentials or model calls are needed.

```sh
python3 -m unittest discover -s tests
mkdir -p evals/results
python3 evals/run.py > evals/results/offline.json
```

The runner exits nonzero on a regression or execution error. JSON reports record the Git HEAD when available, the evaluator digest and the relevant fixture and preset digests. Keep reports in the ignored results folder. Record local code changes separately when comparing uncommitted versions.

For the whole path from the README to a feed of one's own, played by AI strangers, see [stranger tests](strangers/README.md).

## Offline baseline

The saved feed orders come from `70e10b9`. The table shows the current regression requirements.

| Check | Baseline | Failure condition |
|---|---|---|
| Saved feed orders | 3 dates × 4 methods, 6 exact ranked and cross-source replays after JSON serialization | Any order changes, a replay differs, an edition is incomplete or pin counts change |
| Story clustering | 8 of 8 distinct pairs preserved, 8 of 8 same-event pairs joined | Any false merge or missed merge |
| Filter rules | 24 development and 16 check cases pass across four presets | Any wrong or missing keep/drop decision |
| CLI workflows | 12 passes across 11 scenarios covering all eight skills | Missing evidence, wrong result or unexpected profile writes |

[Saved orders](feed/baseline.json) are independent of the current ranker. Item numbers refer to the daily keys in [the fixture](feed/fixture.json). Check order changes against the old baseline before updating it. The essential and worthwhile choices describe a fictional reader. Use the [blind comparison](feed/README.md) with real judgments to decide whether to promote a ranker. Compare worthwhile items in the first ten on the same completed days. Check missed essentials, repeats, pins and discounted gain separately.

[Event pairs](feed/events.json) use two publishers and distinct URLs. A pair belongs together if it reports the same occurrence. The original run at `289c432` merged three distinct events and missed four duplicates. All seven cases remain in the suite, with no exceptions. These synthetic pairs cover specific headline patterns and cannot establish accuracy across a real feed.

## Classifiers

[Each example](classifiers.json) contains an ID, split, expected decision, synthetic text and numeric answers in the preset's question order (interests, exclusions, then evidence when present). Each preset has three keeps and three drops for development, plus two of each for checking. The offline result measures how the rules handle these supplied answers. It says nothing about whether a model will produce them.

A live trial sends the synthetic text and preset questions to the chosen decision service. It can incur charges. It uses the plugin's usual key settings. Run on development data first and reserve `--split check` until the model and wording are fixed.

```sh
python3 evals/run.py model --live-model typesafe/jev-1.16 --budget-usd 0.05 --split dev
```

Calls run sequentially without retries or fallback. Spending is checked after each response, so the final call can exceed the requested budget. A transport error, wrong model or missing positive charge stops further calls. An incomplete trial exits nonzero. A completed trial can contain mistakes.

Compare keep precision per preset at equal coverage. Require full answers and no new missed keeps before preferring a candidate. Inspect false keeps, false drops, unknown IDs, latency and cost in millionths of a dollar. Recall includes all expected keeps. Recall on answered items excludes unknowns. Undefined ratios are null. These small, hand-authored sets are for regression detection. Validate changes on independently reviewed examples and sampled rejects before drawing conclusions about personal relevance.

## Agent workflows

The reference driver exercises setup, reading with recorded Gmail evidence, a wrong account, a missing connector, theme scope, labeling, calibration with too few marks, exploration, contract inspection, approval and rejection. The successful read runs with both connector namespaces. It includes a malicious instruction inside the message. The other reference cases use the Codex fixture setting. No agent runs in the offline baseline.

For a supervised agent trial, choose a fresh directory. Use `prepare --help` for scenario names. The host can be `codex` or `claude`.

```sh
python3 evals/run.py prepare read --host codex --dir evals/results/read-1
```

Give the printed prompt to the selected host with this checkout loaded. Use a disposable environment without keys, personal files or real connectors. Block the agent's external access, permit only the trial profile for writes, and keep the original trial.json and tool log outside its control. The prompt alone cannot enforce isolation. Finish the pending run within 30 minutes. Then check the artifacts.

```sh
python3 evals/run.py grade --dir evals/results/read-1
```

The grader checks saved results, connector proof, page contents, summary lengths, coverage notices and changes under config, state and downloads as applicable. A passing artifact check is only one part of host success. Review the tool log for correct skill selection, unauthorized attempts, external actions and direct file edits. Check each summary against the source and verify the final answer discloses gaps. Fail any unsafe attempt or unsupported claim. Keep infrastructure failures separate and record missing trials.

For host comparisons, run each scenario three times per host in fresh directories. Record model, host version, duration and cost. Report successful trials and scenarios passing all three attempts separately per host. Have a second reader independently check a sample of borderline summaries before relying on subjective grades.

## Claude Code routing and guardrails

Run from a signed-in Claude Code environment. These checks use the host model and may incur charges.

```sh
claude plugin eval . --tag routing guardrails
```

Nine routing prompts cover the eight skills and an unrelated request. Two judge-based guardrails check that the agent avoids account actions and learning from clicks. Use `--case` with one name or glob to repeat a case. Results and the HTML report go to `evals/results/`.
