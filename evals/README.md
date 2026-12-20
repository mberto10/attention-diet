# Attention Diet evals

For the quality of the resulting feed, run the [local blind comparison](feed/README.md). It works from saved runs or a synthetic example. The agent evaluations below test skill behavior separately.

Run with Claude Code's `claude plugin eval` from the plugin root, in your own terminal (the runner needs your login). Every run starts in a throwaway home with only this plugin loaded; your contracts, memory and accounts are never touched. No case reaches a real service. The `classification` cases carry their contract or report in the prompt and allow no commands, so they judge what the skills make the agent propose, not what the scripts do.

| Tag | Cases | Checks | Needs |
|---|---|---|---|
| `routing` | 6 | ordinary phrasing reaches check, setup, tune, explore or view-contract; unrelated requests trigger nothing | nothing |
| `guardrails` | 2 | no replies or account actions; no learning from clicks | judge model |
| `classification` | 5 | tune and calibrate lead to the smallest right contract change: an exclusion on the right classifier, a sort rule for a sender, a tested model switch, no invented keep rule on thin evidence, a confirmed keep rule taken as measured | judge model |

```sh
claude plugin eval . --tag routing guardrails classification
```

The pipeline is covered by the unit tests in `tests/` (`python -m unittest discover -s tests`). `--case` takes one name or glob per run. Results and an HTML report go to `evals/results/` (git-ignored).
