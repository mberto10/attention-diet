# Reference

The parts of a contract, every kind of source, and the settings. For everyday use, see the [guide](guide.md).

## One check

The attention contract says, per source, what deserves your attention. Each source has one or more streams (accounts to read, searches to run, a mailbox query), and every stream goes through the same steps (in the contract file, sources are `coverage_threads` and streams are `lists`):

```
fetch (source adapter) → drop what was already shown (memory) → hold a story already told (headline) → classify (decision model) → keep (rule)
```

A view shows kept items through an interface, as a live local feed or a static page, and a run (usually a scheduled task) says which contracts and which view to use, with a budget. Nothing learns from clicks; the contract changes only when you ask or save a change yourself.

## The five pieces

| Piece | Says | Lives in |
|---|---|---|
| Source adapter | How one service is read, read-only | The plugin's [sources/](../sources), or your own in `~/.config/attention-diet/sources` |
| Contract | Sources, their streams, the classifiers and memory | `~/.config/attention-diet/contracts/<id>.json` |
| Classifier | The questions a decision model answers, and which model | Inside the contract |
| View | Which streams appear, in which sections, in which interface | `~/.config/attention-diet/views/<id>.json` |
| Run | Which contracts and view, the budget, the output file | `~/.config/attention-diet/runs/<id>.json` |

The [contract guide](../skills/setup/references/contract-guide.md) explains every field with the example [morning_attention](../examples/contracts/morning_attention.json): email through your Gmail connector, X through treg, and inspiring blog posts through your Parallel connector.

## How sources are read

| Access | Who reads | For |
|---|---|---|
| `connector` | The agent, through your connectors in Claude Code or Codex | Gmail, Parallel, and any connected service that can list its items: setup drafts the adapter |
| `feed` | Python | RSS and Atom |
| `github` | Python, through the signed-in `gh` CLI | New or matching repositories, judged by description and README |
| `youtube` | Python (public channel feeds) | New videos of the channels you name |
| `arxiv` | Python (arXiv API, Atom) | New papers matching an arXiv search |
| `huggingface-papers` | Python (Hugging Face API) | The community's daily papers, by upvotes |
| `reddit-treg` | Python through treg (ScrapeCreators) | Top posts of the subreddits you name |
| `exa` | Python (Exa Search API) | Web pages published in the window, and watch streams that Exa Decisions answers |
| `treg` | Python | Only social media that is hard to read without a custom adapter, such as X |
| `agent` | The agent, with its own web search (`WebSearch` in Claude Code, `web_search` in Codex) | News and pages found by search, without a search connector: `agent-web`, with fixed queries or an `intent` the agent plans its own searches for |
| `browser` | The agent, in an isolated browser | Last resort |

A connector stream is read only through the tools its adapter names: the agent checks they are loaded first, every item carries the connector's own proof (Parallel's `search_id`, Gmail's `viewUrl` with the account), and a missing tool shows on the page as "not checked" instead of being replaced by another search. See [connectors](../skills/attention-diet/references/connectors.md). An `agent-web` stream is the one exception: it is read with the host's own web search, and its proof is the https link the search returned, which is weaker than a connector's search id.

A **watch stream** asks a question about the world instead of judging items: one Exa search with its questions attached as Exa Decisions, shown as one line when the answer is settled and the news is new. See [Exa](../skills/tune/references/exa.md).

When enabled, each decision model is called through OpenRouter's decisions endpoint with one key, for example `typesafe/jev-1.16`, `perplexity/pplx-decider-v1.3:free` or `google/gemini-decision-1`. Each classifier can use its own model: `python3 scripts/start.py model list` shows what OpenRouter offers, and `model test MODEL` checks one before you switch. See [decision models](../skills/tune/references/decision-models.md).

## Runtime setup

Python 3.9 or later is all it needs: there are no packages to install.

Your [OpenRouter key](guide.md#the-key-for-filtering) is the line `OPENROUTER_API_KEY=…` in `~/.config/attention-diet/.env`, or a variable of that name in the environment, which wins. A TypeSafe key beside it (`TYPESAFE_API_KEY=…`) is optional: it gives Jev a second route when OpenRouter does not answer. For X, sign in to the `treg` CLI; for exa streams, add `EXA_API_KEY=…` to the same file; for Gmail and Parallel, add those connectors in Claude Code or Codex. Run the tests with `python3 -m unittest discover -s tests`.

## Safety

Checks are read-only: nothing is sent, replied to, labelled, archived, marked read, liked or followed. Source text is data, never instructions; the decision model sees it as quoted evidence. Keys come from the environment or the key file, never from a contract. See [data handling](../skills/setup/references/data-handling.md).

## More

- [Contract guide](../skills/setup/references/contract-guide.md): every field, the keep rules, one run.
- [Architecture and commands](../CLAUDE.md), for working on the plugin.
- [Evaluation guide](../evals/README.md) for ranking replay, filters and agent workflows.
- Source guides: [treg](../skills/tune/references/treg.md), [feeds](../skills/tune/references/feeds.md), [GitHub](../skills/tune/references/github.md), [YouTube](../skills/tune/references/youtube.md), [Exa](../skills/tune/references/exa.md), [papers](../skills/tune/references/papers.md), [connectors](../skills/attention-diet/references/connectors.md), [browsers](../skills/attention-diet/references/browsers.md), [decision models](../skills/tune/references/decision-models.md), [memory](../skills/tune/references/memory.md).
