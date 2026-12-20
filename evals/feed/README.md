# Does the ranking earn its first ten spots?

Review shuffled stories from completed runs without seeing which method selected them. The benchmark reads no live sources, calls no model and changes no contract, labels or card state. Only the reader can judge personal value.

## Try it with fictional stories

From the repository root, run

```sh
python3 scripts/benchmark.py freeze --fixture --id example
python3 scripts/benchmark.py review --id example
```

The example contains three dates, two for review and one held out. The local server opens a browser and prints its address. Use `--no-browser` to print the address only. Ctrl-C stops the server. Repeat the review command to resume.

## Compare a real feed

Use an installed run and a timeline view. Choose a new ID for every freeze. The following example uses a starter after it has accumulated eight days of history.

```sh
python3 scripts/benchmark.py freeze --run builder --view builder-feed --days 8 --holdout 2 --id first-week
python3 scripts/benchmark.py review --id first-week
python3 scripts/benchmark.py report --id first-week
```

To compare the opt-in cross-source personal-value ranker (`feed.mode: "cross_source"`) head-to-head against the current baseline in the same blind review, add `--candidate cross_source` to `freeze`:

```sh
python3 scripts/benchmark.py freeze --run builder --view builder-feed --days 8 --holdout 2 --candidate cross_source --id cross-source-check
```

Note: when `--candidate cross_source` clusters a developing story with a newer update, the shared card text appends a compact `[Updates: ...]` note so reviewers can judge the surfaced update alongside the primary story.

## Preview explicit feedback on the starter fixture

To reproduce the publishable before-and-after whole-feed feedback preview (with synthetic builder stories and explicit labels only — no private traces or credentials):

```sh
python3 scripts/feed_preview.py demo --markdown
```

See [feedback-preview-demo.md](feedback-preview-demo.md) for the rendered walkthrough.

Use `--through YYYY-MM-DD` on freeze for a fixed cutoff. The snapshot takes the last finished run per UTC day, including completed refreshes. Each day replays the timeline at that run's start using its saved contract settings, the chosen view, and only the history available then. Older records can still appear inside a rolling window. Pins are counted separately before card-state changes. Only the reading feed enters the comparison.

The most recent two days are reserved by default. Earlier editions that share any eligible item keys with reserved items are left out. A sampled reject shared with the reserved set is removed. If all earlier days overlap, include more history. Distinct links about the same event can still cross the split. Only run `review --id first-week --holdout` after choosing the change to test. Ratings and reports for this split are separate.

## Rating

The three methods consider exactly the same eligible items on each date.

- **Ranked** uses the deployed relevance, freshness, engagement and stream repetition rules.
- **Newest** uses publication time descending, with undated items last and stable key ties.
- **Rotation** takes the newest run first and rotates through streams in view order, keeping the ranked order within each stream. A wildcard expands to matching stream names in alphabetical order.

Judge the union of the three top tens, shuffled deterministically. Each story appears once per day even if all three selected it. It may reappear on a different day. Each day also samples up to two high-scoring public items from that run that missed a relevance threshold or stream cutoff. Explicit exclusions, private rejects and pinned requests are ineligible for this sample.

Mark a useful discovery or match the story to a previous one **before** choosing a rating. Use 1 for Essential, 2 for Worth it, 3 for Pass or 4 for Unsure. You can step back to correct a vote. Each click on a rating saves locally. Wait until the end to reveal the results.

## Reading the report

- Essential and Worth it both count toward the worthwhile total. Pairwise wins, losses and ties compare that count per day. No claim of statistical significance is implied.
- A day stays pending until all its review cards have answers. A short stream or an Unsure in any top ten makes the day inconclusive. The comparison totals only include complete days. A pending day with zero votes has no measured quality.
- `dcg_at_10` measures placement. An Essential earns 2 points, Worth it earns 1 and Pass earns 0, divided by log₂(position + 1). Only the first appearance of a story group earns credit. Higher is better. Totals sum complete days. The win counts still compare worthwhile items.
- Missed essentials count reviewed essential items outside each method's first ten. The sample of held-back items tests filtering. It cannot establish recall over the entire source universe.
- Repeats count extra items from a linked story group inside that method's ten. A discovery counts when the reader explicitly flags a worthwhile item.
- `charged_micro` is the recorded cost of the selected source run in millionths of a US dollar, shared by every ordering. `replay_ms` measures local ordering and selection, excluding disk reads, the original retrieval and human review. The replay makes no paid calls.
- `overlap_with_ranked` counts shared keys, regardless of position. It measures how different the selections are. Use the actual votes to assess quality.

Version 2 snapshots keep full headlines for cross-source ranking and verify that replay reproduces each original ranked order before saving. Review cards still show short excerpts. Earlier snapshots remain readable, but freeze a new set for comparisons if the original headlines were truncated.

The private folder `~/.local/state/attention-diet/benchmarks/<id>/` contains the frozen snapshot, vote files and JSON reports. It follows the same state-home overrides as the feed. Keep all personal snapshots local. Use the [synthetic fixture](fixture.json) for bug reports. The separate agent eval loop can consume reviewed aggregate counts and sample sizes without uploading story text.
