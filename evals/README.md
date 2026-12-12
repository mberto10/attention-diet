# Attention Diet evals

For the quality of the resulting feed, run the [local blind comparison](feed/README.md). It works from saved runs or a synthetic example. The agent evaluations below test skill behavior separately.

Run with Claude Code's `claude plugin eval` from the plugin root, in your own terminal (the runner needs your login). Every run starts in a throwaway home with only this plugin loaded; your contracts, memory and accounts are never touched. No case reaches a real service.

| Tag | Cases | Checks | Needs |
|---|---|---|---|
| `routing` | 5 | ordinary phrasing reaches check, setup, tune or view-contract; unrelated requests trigger nothing | nothing |
| `guardrails` | 2 | no replies or account actions; no learning from clicks | judge model |

```sh
claude plugin eval . --tag routing guardrails
```

The functional cases of 1.x tested the removed runtime and are gone; the pipeline is covered by the unit tests in `tests/` (`python -m unittest discover -s tests`). `--case` takes one name or glob per run. Results and an HTML report go to `evals/results/` (git-ignored).
