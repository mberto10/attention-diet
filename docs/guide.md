# Guide

What you can do once Attention Diet is installed. The [README](../README.md) says what it is and how to install it; the [reference](reference.md) explains the parts of a contract and every kind of source.

The commands with `scripts/` run from a checkout (`git clone https://github.com/mberto10/attention-diet.git`). With the plugin installed, you can ask your agent for the same instead.

- [Make your own rules](#make-your-own-rules), and [the key for filtering](#the-key-for-filtering)
- [Bring what you already follow](#bring-what-you-already-follow)
- [Change your rules](#change-your-rules)
- [Refresh your feed](#refresh-your-feed), by hand, in your chat or on a schedule
- [Make it look like yours](#make-it-look-like-yours)
- [Codex](#codex)
- [Update and uninstall](#update-and-uninstall)

## Make your own rules

The easiest way is `/attention-diet:setup` in Claude Code or `$attention-diet:setup` in Codex: it asks what deserves your attention and proposes the rest. The commands below do the same by hand.

Three presets are ready to use:

| Preset | What you'll find |
|---|---|
| `builder` | Practical engineering, developer tools and experiments |
| `generalist` | Science, design, history and independent writing |
| `researcher` | Papers, research labs and replications |

Review a selection before fetching anything. From a checkout, try

```sh
python3 scripts/start.py list
python3 scripts/start.py draft builder --sources github cloudflare go
python3 scripts/start.py draft custom --sources savvygardening food-safety-news --focus "Vegetable gardening" --focus "Food recalls" --try
```

`--try` reads those sites once and shows what the filter would keep, without installing anything. Give each subject a `--focus` of its own, short and plain.

Public starters read up to twenty new items per source per refresh, none older than a month. When a site has more, the newest are read and the rest are left out; **Source details & schedule** at the end of the feed says so. They store article text and feedback locally. Only what fits is kept: each preset brings a [ready-made classifier](../presets/classifiers.json), and `--focus` and `--exclude` add your own words. Filtering sends item content to OpenRouter and the model provider and costs about $0.00002 per item. Review [data handling](../skills/setup/references/data-handling.md) first.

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

## Bring what you already follow

Setup can bring your subscriptions along. Paste a few homepages, or give it the OPML export of your RSS reader or podcast app. It finds and checks the feeds and lets you pick by folder.

By hand, import them first. This adds nothing by itself; it prints the groups it found and an ID for `draft` and `adopt`:

```sh
python3 scripts/start.py import subscriptions.opml        # or homepages: https://example.com …
python3 scripts/start.py draft custom --focus "design and cities" --import ID --group GROUP
```

## Change your rules

Commands work in both Claude Code (`/attention-diet:<skill>`) and Codex (`$attention-diet:<skill>`):

- **Set up**: ask for a first contract, or use `/attention-diet:setup` (Claude Code) / `$attention-diet:setup` (Codex). Setup writes the contract through a proposal you look at, plus a view and a run.
- **Run**: ask for a check, or let a scheduled task run `/attention-diet:attention-diet` / `$attention-diet:attention-diet` with a run id. New stories join your feed, marked **New**; a run that shows a page of its own writes it to the run's `out`.
- **Tune**: tell it what to change ("show every post from @someone", "add a search for agent memory", "fewer following posts", "use Gemini for my mail"); `/attention-diet:tune` / `$attention-diet:tune` shows which stories would leave or appear, and applies the change after you agree. The feed follows at once, except that a story you rated up stays.
- **Explore**: name something you are curious about, or ask what you are missing. `/attention-diet:explore` / `$attention-diet:explore` finds a few real examples, you pick the ones you would want, and it tries a stream that finds more like them. The stream joins your contract once you agree. When you already know what you want (`/attention-diet:explore padel highlight videos from the best tournaments`), it skips the examples: it finds where such items appear, tries the stream and asks you once, with a few items it kept, how many a week to expect and the cost.
- **Read the contract**: `/attention-diet:view-contract` / `$attention-diet:view-contract` describes it in plain words. The feed's **Attention Contract** view lists the streams and opens each one to change: its sources, your rules, what it looks for and how much it shows, with what each stream read and what reached the feed over the last days or since a date you set.
- **Shape the page**: `/attention-diet:compose` / `$attention-diet:compose` builds a view or feed theme, including a page of your own with like, dislike and comment buttons, as a local file or (in Claude) a claude.ai Artifact.
- **Improve a filter**: `/attention-diet:label` / `$attention-diet:label` records your likes and dislikes; `/attention-diet:calibrate` / `$attention-diet:calibrate` measures a stream against them and proposes a better keep rule or wording, which applies only if you agree. See [feedback and calibration](../skills/calibrate/references/feedback.md).
- **Test your ranking** with a [blind review](../evals/feed/README.md). Compare your first ten picks with newest-first and stream rotation on the same saved items.

## Refresh your feed

What you have not had on screen yet stands at the top, marked **New**. A line below says where the stories you already had begin, and **Hide them** folds those away.

Click **Refresh**. The feed checks its local sources, then any direct connections. You can keep reading. New stories wait behind **N new**. When stories could not be judged, for example because the OpenRouter credit ran out, the menu says so and the next check asks about them again. Opening the menu again within two minutes shows the result; **Check again** starts another check.

In the Feed interface, open **Source details & schedule** at the end of the feed to see missed sources and their last successful checks. Automatic refresh starts off. Choose 08:00 local time, every four hours, or on opening a feed that's at least an hour old. The schedule runs while the local server is running. It never prompts an agent. Each check has its own budget and can incur provider charges.

**Searches in your chat.** Web searches with an intent, and connectors such as Gmail or Parallel without a direct connection, need an agent. Ask for them in any Claude Code or Codex chat: “refresh my feed”. The agent reads only those streams, you watch each search as it happens, and an open feed shows the stories behind **N new**. In the feed, **Copy request for your chat** in the Refresh menu gives you the same request to paste.

To have them on a schedule, save the request as a scheduled task in Claude Code or Codex: “Run the attention-diet check for run ID” reads every source, “Refresh the agent streams of attention-diet run ID” only the agent's. Each run is a chat you can open. Your computer and the app must be on, and the tools it uses allowed beforehand, because nobody is there to approve them.

**Automatic handoff.** When launched from T3 Code, the feed checks that the original thread is idle and has no outstanding questions before sending it a refresh request. Other hosts can supply a trusted executable through `ATTENTION_DIET_AGENT_COMMAND` in the server environment. Use an absolute path. It receives the fixed request on standard input and must wait for the agent to finish. It has the rest of the run's time budget: ten minutes in all for a new feed with connected sources, unless you change the run. Without either, Refresh leaves the agent's streams to your chat.

**Optional direct connections.** These work without an open chat, including with `python3 scripts/start.py refresh builder`. Existing connector logins stay in their host. Read [data handling](../skills/setup/references/data-handling.md) first.

- **Gmail** — Enable the Gmail API in your Google Cloud project, create a [desktop OAuth client](https://developers.google.com/identity/protocols/oauth2/native-app) and download its JSON outside this repository. Run `python3 scripts/direct_sources.py reader@example.com --client /path/to/client.json` with the account in your feed and approve read-only access in the browser. While the Google project's publishing status is "Testing", Google [ends the access after seven days](https://developers.google.com/identity/protocols/oauth2#expiration) and the feed asks you to connect again. To disconnect locally, run `python3 scripts/direct_sources.py reader@example.com --disconnect`.
- **Parallel** — Set `PARALLEL_API_KEY` and `ATTENTION_DIET_PARALLEL_RUNS=builder` in `~/.config/attention-diet/.env`. Replace `builder` with your run ID or a comma-separated list. This enables the [Search API](https://docs.parallel.ai/search/search-quickstart) for those runs. The budget reserves $0.005 per request plus $0.001 per result requested beyond ten, including on an uncertain failure. Check [provider pricing](https://docs.parallel.ai/getting-started/pricing) for your actual cost.

## Make it look like yours

Open the palette icon to try eight looks on the same stories: from the plain **Timeline**, **Folio**, **Index** and **Desk** to the poster-like **Gallery**, **Swiss**, **Cut-out** and **Aurora**. Use the arrow keys to preview, **Apply** to keep a look or Escape to go back. Choose light, dark or your system setting.

Give your coding agent a screenshot, a site or a description. For example, try

> Make my feed feel like this magazine. Use a warm background, serif headlines and small images on the right. Show me a sample before switching.

Your agent can [make and share a theme](../skills/compose/references/themes.md) as one JSON file: the look, where the controls sit and what a story's row holds, and its own CSS. A theme from someone else can load nothing and write no words of its own, and the feed sets its CSS aside while you review a change to your rules. Your sources, ranking and feedback stay separate. To try the reading layout with fictional stories, run `python3 scripts/start.py preview builder --theme folio`.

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

Your agent designs the layout, following the [interface guide](../skills/compose/references/interfaces.md). Rating, requests, new stories and refresh come with it, and `python3 scripts/start.py interface use ID --view VIEW` switches your feed to it. Your interfaces live in `~/.config/attention-diet/interfaces`. An interface is code that can read your feed, so use only ones you or your agent wrote.

## Codex

Codex's sandbox can block what the feed needs. When it asks, approve network access, a local server, and writing to `~/.config/attention-diet` and `~/.local/state/attention-diet`.

For a local checkout (or an isolated test profile with `CODEX_HOME`), pass the checkout directory to `codex plugin marketplace add /path/to/attention-diet`. Start a new Codex session and run `$attention-diet:setup` to preview the Builder feed or build your own.

Claude Code and Codex share the same feed, contracts and state. Existing reader configurations are preserved; set `ATTENTION_DIET_HOME` and `ATTENTION_DIET_STATE` to test in an isolated profile.

## Update and uninstall

| | Claude Code | Codex |
|---|---|---|
| Update | `claude plugin marketplace update attention-diet`, then `claude plugin update attention-diet@attention-diet` | `codex plugin marketplace upgrade` |
| Uninstall | `claude plugin uninstall attention-diet@attention-diet` | `codex plugin remove attention-diet@attention-diet` |

Run these in a terminal. After an update, start a new session, close an open feed and open it again: the page keeps running the version it started with.

Uninstalling leaves your own files. To remove them too, delete `~/.config/attention-diet` (your rules, looks and OpenRouter key) and `~/.local/state/attention-diet` (stories, mail snippets, ratings). Delete any scheduled task you made, and the key at [openrouter.ai/keys](https://openrouter.ai/keys) if nothing else uses it.
