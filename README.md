# Attention Diet

**Decide what gets your attention.** Attention Diet puts your own rules between you and the sources that pull on you. You say what deserves your attention, it checks your sources against that, and you get a feed that ends. Every story says why it's there, and the rules change only when you agree.

![A feed of sample stories, with the reason under the first one opened](docs/images/feed.png)

## You stay in charge

Most feeds decide for you, from what you click. Here you decide first, in an **attention contract**: which sources to read, what to keep and what to leave out.

- **Your rules, in your words.** Say "messages where someone needs my decision" or "no product launches". Your agent turns that into the contract and shows it to you before anything is read.
- **Nothing is learned behind your back.** Clicks are never used. A rating is saved, but it changes nothing until you ask for a better rule and agree to it.
- **You can see and undo it.** **Why** under a story gives the reason it was kept. The **Attention Contract** view shows what each source brought in and how much was left out, and lets you change it: you see on your recent items what would appear or go before you save. Every change to the contract can be undone.
- **It ends.** You reach the end of the feed, and stories you were shown don't come back in later runs.

## What to know first

- **It needs a key with a little credit.** A decision model applies your rules, so setting up a feed needs [your own OpenRouter key](#the-key-for-filtering). Filtering a thousand stories costs a few cents. The [sample feed](#try-it-with-sample-stories) works without a key.
- **It uses your Claude or Codex allowance.** Setup, checks in a chat and changes run in your agent. In our tests, one long session (setup, two checks, a rule change, a theme and an interface of its own) used about $2.60 to $5.00 of Claude at API list prices. **Refresh** in the feed uses none, unless you let it hand searches to your agent.
- **You read it on this computer.** The feed is a local page, open while the session that started it runs. It does not reach your phone. Say "open my feed" to bring it back at the same address.
- **macOS or Linux.** On Windows, install and run it inside [WSL](https://learn.microsoft.com/windows/wsl/install).
- **Some parts are still experimental:** Codex, the direct Gmail connection, watch streams, calibration and interfaces of your own. They work in our tests but have had little use outside them.
- **It does not mute the original apps** or their notifications. It gives you a place to read by your own rules.

## Install in Claude Code

```text
/plugin marketplace add mberto10/attention-diet
/plugin install attention-diet@attention-diet
```

You need macOS or Linux, Python 3.9 or later (on a Mac without it, run `xcode-select --install`) and an OpenRouter key with a little credit, which setup helps you add. Start a new session and run `/attention-diet:setup`. It asks **what deserves your attention**, finds sites about it, and tries them: you see today's stories as your feed would show them, and what it would leave out, before you approve. Then it opens the feed and explains your first attention contract. No account is read before you approve.

Setup can also bring what you already follow. This step is optional: paste a few homepages, or give it the OPML export of your RSS reader or podcast app. It finds and checks the feeds and lets you pick by folder.

> I want to follow advances in space science, and see messages where someone needs my decision.

## Install in Codex

The same requirements apply. Codex's sandbox can block what the feed needs: approve network access, a local server, and writing to `~/.config/attention-diet` and `~/.local/state/attention-diet` when it asks.

From a local checkout or Git repository:

```sh
codex plugin marketplace add mberto10/attention-diet
codex plugin add attention-diet@attention-diet
```

For a local checkout (or an isolated test profile with `CODEX_HOME`), pass the checkout directory to `codex plugin marketplace add /path/to/attention-diet`. Start a new Codex session and run `$attention-diet:setup` to preview the Builder feed or build your own feed.

Both hosts reuse the same feed runtime, contracts and state (`~/.config/attention-diet` and `~/.local/state/attention-diet`). Existing reader configurations are preserved; set `ATTENTION_DIET_HOME` and `ATTENTION_DIET_STATE` to test in an isolated profile.

## Try it with sample stories

With the plugin installed, run `/attention-diet:setup` and ask to see the sample feed. Without it, on macOS or Linux with Python 3.9 or later:

```sh
git clone https://github.com/mberto10/attention-diet.git
cd attention-diet
python3 scripts/start.py preview builder
```

The commands with `scripts/` in this README run from that folder. With the plugin installed, you can ask your agent for the same instead.

Nothing is installed. A browser opens on a loopback address. No API key, account or model call is needed. Try **Why**, mark a story, add a comment or expand **Needs you** to snooze the sample request. The stories are fictional. Ctrl-C stops the server and deletes its temporary profile.

| Preset | What you'll find |
|---|---|
| `builder` | Practical engineering, developer tools and experiments |
| `generalist` | Science, design, history and independent writing |
| `researcher` | Papers, research labs and replications |

## Make your own rules

The easiest way is `/attention-diet:setup` in Claude Code or `$attention-diet:setup` in Codex: it asks what deserves your attention and proposes the rest. The commands below do the same by hand.

Review a selection before fetching anything. From a checkout, try

```sh
python3 scripts/start.py list
python3 scripts/start.py draft builder --sources github cloudflare go
python3 scripts/start.py draft custom --sources savvygardening food-safety-news --focus "Vegetable gardening" --focus "Food recalls" --try
```

`--try` reads those sites once and shows what the filter would keep, without installing anything. Give each subject a `--focus` of its own, short and plain.

Public starters read up to twenty new items per source per refresh, none older than a month. When a site has more, the newest are read and the rest are left out; **Source details & schedule** at the end of the feed says so. They store article text and feedback locally. Only what fits is kept: each preset brings a [ready-made classifier](presets/classifiers.json), and `--focus` and `--exclude` add your own words. Filtering sends item content to OpenRouter and the model provider and costs about $0.00002 per item. Review [data handling](skills/setup/references/data-handling.md) first.

To bring sites you already follow, import them first. This adds nothing by itself; it prints the groups it found and an ID for `draft` and `adopt`:

```sh
python3 scripts/start.py import subscriptions.opml        # or homepages: https://example.com …
python3 scripts/start.py draft custom --focus "design and cities" --import ID --group GROUP
```

To approve the Builder selection, fetch live RSS and open the feed, run

```sh
python3 scripts/start.py adopt builder --sources github cloudflare go --yes
```

Later, refresh or reopen your saved timeline:

- **In Claude Code** (marketplace install): run `/attention-diet:setup` ("reopen my builder feed") or `/attention-diet:attention-diet` for a full check.
- **In Codex** (marketplace install): run `$attention-diet:setup` ("reopen my builder feed") or `$attention-diet:attention-diet` for a full check.
- **From a local checkout**:
  ```sh
  python3 scripts/start.py refresh builder
  python3 scripts/start.py open builder
  ```

### The key for filtering

Create a key at [openrouter.ai/keys](https://openrouter.ai/keys) and put a little credit on the account. You can set a spending limit on the key. Then, in a terminal window of your own, run

```sh
python3 scripts/start.py key add
```

It asks for the key without showing it, saves it in `~/.config/attention-diet/.env`, readable by you only, and tests it with one tiny call. Setup gives you the same command with the right path. Never paste a key into a chat. `python3 scripts/start.py key check` tests the saved key again. Without a working key, no new feed is set up. A feed you made earlier without a filter keeps running as it is.

## Change your rules

Commands work in both Claude Code (`/attention-diet:<skill>`) and Codex (`$attention-diet:<skill>`):

- **Set up**: ask for a first contract, or use `/attention-diet:setup` (Claude Code) / `$attention-diet:setup` (Codex). Setup writes the contract through a proposal you look at, plus a view and a run.
- **Run**: ask for a check, or let a scheduled task run `/attention-diet:attention-diet` / `$attention-diet:attention-diet` with a run id. New stories join your feed, marked **New**; a run that shows a page of its own writes it to the run's `out`.
- **Tune**: tell it what to change ("show every post from @someone", "add a search for agent memory", "fewer following posts", "use Gemini for my mail"); `/attention-diet:tune` / `$attention-diet:tune` shows which stories would leave or appear, and applies the change after you agree. The feed follows at once, except that a story you rated up stays.
- **Explore**: name something you are curious about, or ask what you are missing. `/attention-diet:explore` / `$attention-diet:explore` finds a few real examples, you pick the ones you would want, and it tries a stream that finds more like them. The stream joins your contract once you agree. When you already know what you want (`/attention-diet:explore padel highlight videos from the best tournaments`), it skips the examples: it finds where such items appear, tries the stream and asks you once, with a few items it kept, how many a week to expect and the cost.
- **Read the contract**: `/attention-diet:view-contract` / `$attention-diet:view-contract` describes it in plain words. The feed's **Attention Contract** view lists the streams and opens each one to change: its sources, your rules, what it looks for and how much it shows, with what each stream read and what reached the feed over the last days or since a date you set.
- **Shape the page**: `/attention-diet:compose` / `$attention-diet:compose` builds a view or feed theme, including a page of your own with like, dislike and comment buttons, as a local file or (in Claude) a claude.ai Artifact.
- **Improve a filter**: `/attention-diet:label` / `$attention-diet:label` records your likes and dislikes; `/attention-diet:calibrate` / `$attention-diet:calibrate` measures a stream against them and proposes a better keep rule or wording, which applies only if you agree. See [feedback and calibration](skills/calibrate/references/feedback.md).
- **Test your ranking** with a [blind review](evals/feed/README.md). Compare your first ten picks with newest-first and stream rotation on the same saved items.

## Your feed on your phone (trial, Claude only)

The feed on your computer opens only there. For your phone, ask Claude Code: “make me a feed page” (`/attention-diet:page`). It creates a private page in your own claude.ai account that works with the computer off. You set it up in the page: say what deserves your attention, and Claude there searches the web and filters, which counts against your Claude usage. You rate stories, change rules and pick a look in the page too.

A page cannot read other sites by itself. Follow a site in the page, then say “check my page” in Claude Code: your computer reads the sites, filters the new stories by the page's rules and adds them. To have that on a schedule, ask for it; the app must be open and the computer awake. After a plugin update, say “update my page”. Your stories, rules and ratings stay.

The page is separate from a feed on your computer: they do not share rules or ratings. Only sites with a public RSS feed can be added so far, and a public link to the page does not open for others.

## Refresh your feed

What you have not had on screen yet stands at the top, marked **New**. A line below says where the stories you already had begin, and **Hide them** folds those away.

Click **Refresh**. The feed checks its local sources, then any direct connections. You can keep reading. New stories wait behind **N new**. When stories could not be judged, for example because the OpenRouter credit ran out, the menu says so and the next check asks about them again. Opening the menu again within two minutes shows the result; **Check again** starts another check.

In the Feed interface, open **Source details & schedule** at the end of the feed to see missed sources and their last successful checks. Automatic refresh starts off. Choose 08:00 local time, every four hours, or on opening a feed that's at least an hour old. The schedule runs while the local server is running. It never prompts an agent. Each check has its own budget and can incur provider charges.

**Searches in your chat.** Web searches with an intent, and connectors such as Gmail or Parallel without a direct connection, need an agent. Ask for them in any Claude Code or Codex chat: “refresh my feed”. The agent reads only those streams, you watch each search as it happens, and an open feed shows the stories behind **N new**. In the feed, **Copy request for your chat** in the Refresh menu gives you the same request to paste.

To have them on a schedule, save the request as a scheduled task in Claude Code or Codex: “Run the attention-diet check for run ID” reads every source, “Refresh the agent streams of attention-diet run ID” only the agent's. Each run is a chat you can open. Your computer and the app must be on, and the tools it uses allowed beforehand, because nobody is there to approve them.

**Automatic handoff.** When launched from T3 Code, the feed checks that the original thread is idle and has no outstanding questions before sending it a refresh request. Other hosts can supply a trusted executable through `ATTENTION_DIET_AGENT_COMMAND` in the server environment. Use an absolute path. It receives the fixed request on standard input and must wait for the agent to finish. It has the rest of the run's time budget: ten minutes in all for a new feed with connected sources, unless you change the run. Without either, Refresh leaves the agent's streams to your chat.

**Optional direct connections.** These work without an open chat, including with `python3 scripts/start.py refresh builder`. Existing connector logins stay in their host. Read [data handling](skills/setup/references/data-handling.md) first.

- **Gmail** — Enable the Gmail API in your Google Cloud project, create a [desktop OAuth client](https://developers.google.com/identity/protocols/oauth2/native-app) and download its JSON outside this repository. Run `python3 scripts/direct_sources.py reader@example.com --client /path/to/client.json` with the account in your feed and approve read-only access in the browser. While the Google project's publishing status is "Testing", Google [ends the access after seven days](https://developers.google.com/identity/protocols/oauth2#expiration) and the feed asks you to connect again. To disconnect locally, run `python3 scripts/direct_sources.py reader@example.com --disconnect`.
- **Parallel** — Set `PARALLEL_API_KEY` and `ATTENTION_DIET_PARALLEL_RUNS=builder` in `~/.config/attention-diet/.env`. Replace `builder` with your run ID or a comma-separated list. This enables the [Search API](https://docs.parallel.ai/search/search-quickstart) for those runs. The budget reserves $0.005 per request plus $0.001 per result requested beyond ten, including on an uncertain failure. Check [provider pricing](https://docs.parallel.ai/getting-started/pricing) for your actual cost.

## Make it look like yours

Open the palette icon to try **Timeline**, **Folio** or **Index** on the same stories. Use the arrow keys to preview, **Apply** to keep a look or Escape to go back. Choose light, dark or your system setting.

Give your coding agent a screenshot, a site or a description. For example, try

> Make my feed feel like this magazine. Use a warm background, serif headlines and small images on the right. Show me a sample before switching.

Your agent can [make and share a theme](skills/compose/references/themes.md) as one JSON file: the look, where the controls sit and what a story's row holds, and its own CSS. A theme from someone else can load nothing and write no words of its own, and the feed sets its CSS aside while you review a change to your rules. Your sources, ranking and feedback stay separate. To try the reading layout with fictional stories, run `python3 scripts/start.py preview builder --theme folio`.

A theme changes how a page looks. An **interface** changes how you read it:

| Interface | How you read |
|---|---|
| Feed | One ranked column you can rate, snooze and refresh |
| One at a time | One live story fills the screen: go on, rate it, or settle what needs you, by key, swipe or button, until a clear end. It remembers where you stopped |
| Posters | A live wall of posters: the source gives the colours, each story its own drawing, and one opens over the whole window |
| Running | Your live feed as one large paragraph that ends. The heavier a headline, the higher it ranks |
| Museum | Your live feed as a museum you walk through sideways: each source is a room, a larger picture ranks higher, and its lamp goes out once you have been there |
| Playbill | Your live feed on one printed sheet: the larger the type, the higher a story ranks. 70 stories fit in about three screens, and every weekday has its own paper |
| Newspaper | A full edition with a lead story, sections and columns |
| Front page | A masthead, one lead story and a grid of headlines |
| Briefing | One column from top to bottom, what needs you first |
| List | A plain list by section, with or without ratings |

Every theme works in every interface but Posters, Running, Museum and Playbill, which bring their own look. Try any pair on fictional stories first:

```sh
python3 scripts/start.py preview researcher --interface newspaper --theme folio
```

Leave out `--interface` for the live feed, and add `--mode light` or `--mode dark` to fix the colour mode.

Ask your agent to switch, for example "show my morning run as a newspaper". `python3 scripts/start.py interface list` says where each one can be shown.

You can also have a new one designed:

> Show my feed as a departures board. Try it with sample stories first.

Your agent designs the layout, following the [interface guide](skills/compose/references/interfaces.md). Rating, requests, new stories and refresh come with it, and `python3 scripts/start.py interface use ID --view VIEW` switches your feed to it. Your interfaces live in `~/.config/attention-diet/interfaces`. An interface is code that can read your feed, so use only ones you or your agent wrote.

## How it works

The attention contract says, per source, what deserves your attention. Each source has one or more streams (accounts to read, searches to run, a mailbox query), and every stream goes through the same steps (in the contract file, sources are `coverage_threads` and streams are `lists`):

```
fetch (source adapter) → drop what was already shown (memory) → hold a story already told (headline) → classify (decision model) → keep (rule)
```

A view shows kept items through an interface, as a live local feed or a static page, and a run (usually a scheduled task) says which contracts and which view to use, with a budget. Nothing learns from clicks; the contract changes only when you ask or save a change yourself.

## The five pieces

| Piece | Says | Lives in |
|---|---|---|
| Source adapter | How one service is read, read-only | The plugin's [sources/](sources), or your own in `~/.config/attention-diet/sources` |
| Contract | Sources, their streams, the classifiers and memory | `~/.config/attention-diet/contracts/<id>.json` |
| Classifier | The questions a decision model answers, and which model | Inside the contract |
| View | Which streams appear, in which sections, in which interface | `~/.config/attention-diet/views/<id>.json` |
| Run | Which contracts and view, the budget, the output file | `~/.config/attention-diet/runs/<id>.json` |

The [contract guide](skills/setup/references/contract-guide.md) explains every field with the example [morning_attention](examples/contracts/morning_attention.json): email through your Gmail connector, X through treg, and inspiring blog posts through your Parallel connector.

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

A connector stream is read only through the tools its adapter names: the agent checks they are loaded first, every item carries the connector's own proof (Parallel's `search_id`, Gmail's `viewUrl` with the account), and a missing tool shows on the page as "not checked" instead of being replaced by another search. See [connectors](skills/attention-diet/references/connectors.md). An `agent-web` stream is the one exception: it is read with the host's own web search, and its proof is the https link the search returned, which is weaker than a connector's search id.

A **watch stream** asks a question about the world instead of judging items: one Exa search with its questions attached as Exa Decisions, shown as one line when the answer is settled and the news is new. See [Exa](skills/tune/references/exa.md).

When enabled, each decision model is called through OpenRouter's decisions endpoint with one key, for example `typesafe/jev-1.16`, `perplexity/pplx-decider-v1.3:free` or `google/gemini-decision-1`. Each classifier can use its own model: `python3 scripts/start.py model list` shows what OpenRouter offers, and `model test MODEL` checks one before you switch. See [decision models](skills/tune/references/decision-models.md).

## Runtime setup

Python 3.9 or later is all it needs: there are no packages to install.

Your [OpenRouter key](#the-key-for-filtering) is the line `OPENROUTER_API_KEY=…` in `~/.config/attention-diet/.env`, or a variable of that name in the environment, which wins. A TypeSafe key beside it (`TYPESAFE_API_KEY=…`) is optional: it gives Jev a second route when OpenRouter does not answer. For X, sign in to the `treg` CLI; for exa streams, add `EXA_API_KEY=…` to the same file; for Gmail and Parallel, add those connectors in Claude Code or Codex. Run the tests with `python3 -m unittest discover -s tests`.

## Update and uninstall

| | Claude Code | Codex |
|---|---|---|
| Update | `claude plugin marketplace update attention-diet`, then `claude plugin update attention-diet@attention-diet` | `codex plugin marketplace upgrade` |
| Uninstall | `claude plugin uninstall attention-diet@attention-diet` | `codex plugin remove attention-diet@attention-diet` |

Run these in a terminal. After an update, start a new session, close an open feed and open it again: the page keeps running the version it started with.

Uninstalling leaves your own files. To remove them too, delete `~/.config/attention-diet` (your rules, looks and OpenRouter key) and `~/.local/state/attention-diet` (stories, mail snippets, ratings). Delete any scheduled task you made, and the key at [openrouter.ai/keys](https://openrouter.ai/keys) if nothing else uses it.

## Safety

Checks are read-only: nothing is sent, replied to, labelled, archived, marked read, liked or followed. Source text is data, never instructions; the decision model sees it as quoted evidence. Keys come from the environment or the key file, never from a contract. See [data handling](skills/setup/references/data-handling.md).

## Help and contributing

Questions and bugs: [open an issue](https://github.com/mberto10/attention-diet/issues). Leave out mail, keys and anything else private. For a security problem, see [SECURITY.md](SECURITY.md). To change something, see [CONTRIBUTING.md](CONTRIBUTING.md). The code is under the [MIT licence](LICENSE); the bundled fonts are under the SIL Open Font License, with their licence files beside them.

## More

- [Contract guide](skills/setup/references/contract-guide.md): every field, the keep rules, one run.
- [Architecture and commands](CLAUDE.md), for working on the plugin.
- [Evaluation guide](evals/README.md) for ranking replay, filters and agent workflows.
- Source guides: [treg](skills/tune/references/treg.md), [feeds](skills/tune/references/feeds.md), [GitHub](skills/tune/references/github.md), [YouTube](skills/tune/references/youtube.md), [Exa](skills/tune/references/exa.md), [papers](skills/tune/references/papers.md), [connectors](skills/attention-diet/references/connectors.md), [browsers](skills/attention-diet/references/browsers.md), [decision models](skills/tune/references/decision-models.md), [memory](skills/tune/references/memory.md).
