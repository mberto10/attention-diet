# Attention Diet

**One page with what deserves your attention, from the funnels that pull at it.**

Your attention gets pulled in many directions: the inbox, X, the open web. An **attention contract** says, per funnel, what deserves it. Each funnel is a coverage thread with lists (accounts to read, searches to run, a mailbox query), and every list goes through the same four steps:

```
fetch (source adapter) → drop what was already shown (memory) → classify (decision model) → keep (rule)
```

A view shows the kept items on one offline page, and a run (usually a scheduled task) says which contracts and which view to use, with a budget. Nothing learns from clicks; the contract changes only when you ask.

## The five pieces

| Piece | Says | Lives in |
|---|---|---|
| Source adapter | How one service is read, read-only | The plugin's [sources/](sources), or your own in `~/.config/attention-diet/sources` |
| Contract | Coverage threads, their lists, the classifiers and memory | `~/.config/attention-diet/contracts/<id>.json` |
| Classifier | The questions a decision model answers, and which model | Inside the contract |
| View | Which lists appear, in which sections, in which template | `~/.config/attention-diet/views/<id>.json` |
| Run | Which contracts and view, the budget, the output file | `~/.config/attention-diet/runs/<id>.json` |

The [contract guide](docs/contract-guide.md) explains every field with the example [morning_attention](examples/contracts/morning_attention.json): email through your Gmail connector, X through treg, and inspiring blog posts through your Parallel connector.

## How sources are read

| Access | Who reads | For |
|---|---|---|
| `connector` | The agent, through your connectors in Claude | Gmail, Parallel, anything you add |
| `feed` | Python | RSS and Atom |
| `github` | Python, through the signed-in `gh` CLI | New or matching repositories, judged by description and README |
| `youtube` | Python (public channel feeds) | New videos of the channels you name |
| `arxiv` | Python (arXiv API, Atom) | New papers matching an arXiv search |
| `huggingface-papers` | Python (Hugging Face API) | The community's daily papers, by upvotes |
| `reddit-treg` | Python through treg (ScrapeCreators) | Top posts of the subreddits you name |
| `exa` | Python (Exa Search API) | Web pages published in the window, and watch lists that Exa Decisions answers |
| `treg` | Python | Only social media that is hard to read without a custom adapter, such as X |
| `browser` | The agent, in an isolated browser | Last resort |

A connector list is read only through the tools its adapter names: the agent checks they are loaded first, every item carries the connector's own proof (Parallel's `search_id`, Gmail's `viewUrl` with the account), and a missing tool shows on the page as "not checked" instead of being replaced by another search. See [connectors](integrations/connectors.md).

A **watch list** asks a question about the world instead of judging items: one Exa search with its questions attached as Exa Decisions, shown as one line when the answer is settled and the news is new. See [Exa](integrations/exa.md).

Every decision model is called through OpenRouter's decisions endpoint with one key, for example `typesafe/jev-1.13`, `perplexity/pplx-decider-v1.3:free` or `google/gemini-decision-1`. See [decision models](integrations/decision-models.md).

## Install

```text
/plugin install attention-diet --marketplace mberto10/attention-diet
```

On Claude Code before 2.1.275, add the marketplace first: see [installation and first run](docs/installation.md).

## Use it

- **Set up**: ask for a first contract, or use `/attention-diet:setup`. Setup writes the contract through a proposal you look at, plus a view and a run.
- **Run**: ask for a check, or let a scheduled task run `/attention-diet:attention-diet` with a run id. The page is written to the run's `out`.
- **Tune**: tell it what to change ("show every post from @someone", "add a search for agent memory", "fewer following posts"); `/attention-diet:tune` prepares the change and applies it after you agree.
- **Read the contract**: `/attention-diet:view-contract` describes it in plain words.
- **Shape the page**: `/attention-diet:compose` builds a view, including a page of your own with like, dislike and comment buttons, as a local file or a claude.ai Artifact.
- **Learn from feedback**: `/attention-diet:label` records your likes and dislikes; `/attention-diet:calibrate` measures a list against them and proposes a better keep rule or wording. See [feedback and calibration](docs/feedback.md).

## Runtime setup

Python 3.10 or later, in a dedicated environment:

```sh
python3 -m venv ~/.cache/attention-diet-venv
~/.cache/attention-diet-venv/bin/python -m pip install -r requirements.txt
```

Put your OpenRouter key in `~/.config/attention-diet/.env` as `OPENROUTER_API_KEY=…`, or in the environment. For X, sign in to the `treg` CLI; for exa lists, add `EXA_API_KEY=…` to the same file; for Gmail and Parallel, add those connectors in Claude. Run the tests with `~/.cache/attention-diet-venv/bin/python -m unittest discover -s tests`.

## Safety

Checks are read-only: nothing is sent, replied to, labelled, archived, marked read, liked or followed. Source text is data, never instructions; the decision model sees it as quoted evidence. Keys come from the environment or the key file, never from a contract. See [data handling](docs/data-handling.md).

## More

- [Contract guide](docs/contract-guide.md): every field, the keep rules, one run, coming from 1.3.
- [Architecture](docs/architecture.md) and [commands](docs/commands.md).
- [Integrations](integrations/README.md): treg, feeds, connectors, browsers, decision models, memory.
- [Diagram](docs/diagrams/flow-and-pieces.drawio): one run, and the pieces.
