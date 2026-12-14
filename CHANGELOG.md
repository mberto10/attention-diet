# Changelog

## 2.23.0 · Unreleased

- A run can name the feed view as its own view. It then writes no page: the feed shows what the run kept, and `feed_server.py serve` and `ranking.py top` take the run's view when `--view` is left out. A run's `out` is optional.

## 2.22.0 · Unreleased

- Preview Timeline, Folio and Index on the same stories. [Make a theme with your coding agent](docs/themes.md) and share it as one JSON file. Your choice of design and color mode persists across local feed sessions.
- Requests start collapsed in a single **Needs you** row. The row disappears when empty.

## 2.21.0 · Unreleased

- Compare the feed's first ten stories with newest-first and list rotation in a [blind review](evals/feed/README.md). Replay saved runs locally and reserve separate days for later evaluation.
- The list rotation baseline now includes every matching list in wildcard sections. The live ranking formula stays the same.

## 2.20.0 · Unreleased

- Preview and adopt The Builder, The Curious Generalist or The Researcher. Build a custom feed from 22 public sources. The setup skill checks connector tool names before proposing private sources.
- The local feed shows coverage and last successful checks per list. The advanced morning example now enables traces for feedback, including local storage of mail snippets.
- Refresh history is scoped to the run. On upgrade, retained run folders supply each feed’s prior keys.

## 2.19.1 · Unreleased

- The plugin lives in its own repository, `mberto10/attention-diet`, with its history. The repository is also a marketplace of one (`/plugin marketplace add mberto10/attention-diet`), and the feed spec lies in `docs/feed-spec/`.

## 2.19.0 · Unreleased

- **The feed as an Artifact**: a view with `plugin:feed` and `"target": "artifact"` is rendered by the run and published through the existing path. Its `feed` holds that run's kept items in the feed's order; + and − and comments save to the Artifact's database like `plugin:feedback-artifact`, and no state or Refresh control is shown. `examples/views/feed-artifact.json` is one to start from.
- A feed section may name a whole thread (`contract.thread.*`).

## 2.18.0 · Unreleased

- **Refresh**: the feed's closing row starts one Refresh run at a time (`POST /refresh`, or `pipeline.py refresh --run <run id>`). It reads only the lists Python reads, not mail, connector, browser, pooled or watch lists, and stays inside the run's budget. Its items are judged and traced, so they can be labelled; it writes no page and remembers nothing as shown, so the next scheduled run judges the same items with everything else and the newspaper stays as it was. Keys an earlier Refresh judged are skipped at the source (`feed/refreshed.json`): a Refresh with nothing new makes no decision call. A post from a Refresh has no line written for it and shows the source's title and the start of its text.
- **New items at the top**: the page asks for the feed again once a minute and holds what it does not have yet behind "N new", so the items of a scheduled run or a Refresh arrive without a reload.

## 2.17.0 · Unreleased

- **"Needs you" cards keep their state**: on the feed, the items of a `box` section carry Open, Snooze, Done and Dismiss. Done and Dismiss remove the item, Snooze removes it until 07:00 the next morning; `POST /state` writes this to `feed/state.json` in the state home, so it survives a restart. An item that is neither done nor dismissed stays pinned after its run has left the window, for at most 14 days. Ordinary posts take no state.

## 2.16.0 · Unreleased

- **The feed is a template** (`plugin:feed`): a view with `"target": "server"` names the feed's lists and its template, and `feed_server.py serve --view` serves whichever template that view names. The data block gains `feed` (the ranked items) and `host` (what the page's host can do) beside `sections`; a feed template must read `data.feed`. No run renders a feed view, and the server serves feed views only. `examples/views/feed.json` is one to start from; the compose skill documents the keys and calls.
- The Timeline look in full: pictures, stars and upvotes, the reason behind Why, a comment on a marked post, a mark withdrawn by the same click, views for what needs you and for the latest run, and a closing row that says when the sources were last checked. A mark that could not be saved is taken back and the post is flagged.

## 2.15.0 · Unreleased

- **The feed's weights live in the contract**: an optional `feed` block (`weights`, `freshness_hours`, `repeat_decay`, `days`) sets how the feed orders a contract's kept items and how many days it shows. It is changed through a proposal like every other field; a contract without it ranks with the defaults. Items of different contracts are scored with their own contract's block. `contract_view` says the block in plain words.

## 2.14.0 · Unreleased

- **Feed** (`feed_server.py serve --run <run id> --view <view id>`): the kept items of a run's last three days as one ranked column on `http://127.0.0.1:<port>/`, with the items of a `box` section pinned on top. A click on + or − is a row in `labels.jsonl` at once, and the same click again withdraws it: no export. The server binds 127.0.0.1, answers 403 to another host, takes a new token at each start for every write, and runs in the foreground until it is stopped; it installs nothing.
- `ranking.py` orders the feed: relevance, freshness since a run first found the item, and the item's place in its own list by upvotes or stars, with a decay for further items of the same list found the same day. It counts finished runs of the definition that are not test runs, and reads no labels or clicks. `ranking.py top` prints the order beside "newest run first, lists taking turns".
- Labels accept `clear`, which withdraws an earlier label.

## 2.13.2 · Unreleased

- Parallel lists: the agent hands over one result per story (the outlet that reported it first or most fully), since three outlets' pages about one funding round otherwise fill a list. The adapter and guide say Parallel takes at most 5 queries per call.

## 2.13.1 · Unreleased

- A publish date without a time of day (Parallel's `publish_date`, such as `2026-11-30`) is now read as that day instead of as no date, so a Parallel list's window drops older pages; the whole day counts as inside the window. Before, every such page was kept as undated.

## 2.13.0 · Unreleased

- **Tune preferences**: the newspaper's export button moves to the top of the page and is named for what it is for. It saves the page's likes, dislikes and comments as `labels-<run>.json`.
- `labels.py collect` imports every exported `labels-*.json` from `~/Downloads` (or `--folder`) and moves it to the state home; `pipeline.py start` runs it for real runs and returns `labels` when it found any, and calibrate runs it first. No background process: the label server of 2.12.0 is withdrawn.

## 2.11.0 · Unreleased

- Newspaper: pictures and a white page. Videos become a full-width band of stills below the front page; the first paper of a section shows its first page, the others a crop; repositories show their owner's avatar; Reddit image posts their picture. A white light theme and a dark theme, with a Dark/Light button that the browser remembers. A half section without a partner spans the page in two columns.

## 2.10.0 · Unreleased

- **Newspaper** (`plugin:newspaper`): a digital newspaper edition. Masthead, section index, a front page with the lead story and "For your attention" beside it, sections in pairs with column rules, briefs in columns, kickers, bylines with source, author, age and stars or upvotes, the reason behind a Why toggle, and like and dislike on hover. Rendered in Python (`$edition`), so it reads without scripts; Newsreader and IBM Plex Sans are embedded (`$fonts`, `font-src data:`). Only video frames are shown as pictures.
- Page items carry the source's own title (`original`) for templates that show it.

## 2.9.0 · Unreleased

- **Exa** (`sources/exa.json`, `exa_source.py`): web pages through Exa's Search API, read by Python with `EXA_API_KEY`. The window is Exa's published-date floor; lists take `domains`, `exclude_domains` and `search_type`. Search costs count against the run budget.
- **Watch lists**: an exa list with `fetch.watch` and `watch` asks questions about the world through Exa Decisions (noul, choice, score). It shows one line, the newest unseen page with every answer in its reason, when `show_when` reaches `show_at`; otherwise it is held back as not settled, no answer, or nothing new. The pages a shown watch found are remembered, so the same news shows once.
- A list needs `keep` unless it is a watch list; `contract_view` describes watch lists.

## 2.8.1 · Unreleased

- Items offered below the cut for labelling are remembered as shown, so they do not come back in the next run. Test runs still neither read nor save memory: an item first seen in a test preview can show again in the first real run.

## 2.8.0 · Unreleased

- **Pictures in the morning paper**: GitHub's preview card per repository, the Hugging Face preview image per paper, the YouTube thumbnail per video (full width) and the picture of Reddit image posts. Adapters attach `image`; the page loads only from those hosts. Every section gets a line icon for its kind of source, drawn into the page.
- Records keep the source's `service`, so a view can tell where an item came from.

## 2.7.2 · Unreleased

- Morning paper: links open in a new tab, so Gmail and GitHub, which refuse to be shown inside another page, open from previews too. Every item of a `lead` section shows its teaser, the first one in full.

## 2.7.1 · Unreleased

- The morning paper is rendered in Python (`$paper`, `$dateline`, `$items`, `$held`), so it reads in viewers that run no scripts, such as the Claude app's file preview. The script only adds the reason toggle, like, dislike, comment and export.

## 2.7.0 · Unreleased

- **Morning paper** (`plugin:morning-paper`): a salmon, phone-first page with a box for what needs you, a lead story, half-width sections side by side, stars, upvotes or score per item with the reason on click, and like, dislike and comment.
- View sections take `layout` (`list`, `box`, `lead`, `half`) for templates that use it.
- The page data gives each item its text (cut at a whole word), score, tag (the sort rule or best interest), likes, stars and comments; held-back items carry the same. A mail item links to its thread.

## 2.6.0 · Unreleased

- Keep rules `top` and `top_share` take `"rank_by": "upvotes"`: among the items that pass the classifier and `min`, the most upvoted come first (Reddit score, Hugging Face upvotes, X likes, GitHub stars). Traces keep each item's engagement, so calibrate can replay such rules.

## 2.5.0 · Unreleased

- **YouTube** (`sources/youtube.json`): new videos of named channels from their public feeds. Handles and channel URLs are looked up once and remembered (`youtube_channels.py`).
- **arXiv** (`sources/arxiv.json`): arXiv API searches, newest first, three seconds apart.
- **Hugging Face daily papers** (`sources/huggingface-papers.json`, `hf_papers.py`): the community's papers per day of the window, with a minimum of upvotes, most upvoted first.
- **Reddit** (`sources/reddit-treg.json`): top posts of named subreddits through treg's ScrapeCreators endpoint; the text is the title, then the post. treg calls take a `{timeframe}` placeholder (day, week, month, year) that covers the list's window.
- Feed sources take a `url_template` per fetch kind and an optional pause between calls. A list of several feeds reads the rest when one fails and shows the failure as an alert; only when all fail is the list not read.

## 2.4.1 · Unreleased

- GitHub calls that fail for a transient reason (dropped connection, timeout, 5xx) are tried again after a pause, `access.retry` times (default 1); 4xx answers are not. A gh call that times out now marks the list as not read instead of stopping the run.

## 2.4.0 · Unreleased

- **GitHub source adapter** (`sources/github.json`, `github_source.py`): repository search through the signed-in `gh` CLI, read by Python. `new_repos` finds repositories created inside the window (plus your qualifiers, such as `stars:>50`), `query` runs a search as written; both sort by stars. Each unseen candidate's README opening joins its description as the text the classifier judges; stars, language and topics travel as engagement. Read-only, no cost.

## 2.3.1 · Unreleased

- Feeds are downloaded with certifi's CA bundle, like decision calls; on python.org builds of Python for macOS every feed failed certificate verification.

## 2.3.0 · Unreleased

- **Pools of sorted-out items**: `pool: "sorted_out"` builds a list from what the `from` lists' sort rules dropped, optionally only the rules named in `by`. A mailbox read once can feed an inbox list and a newsletters list with its own rules and classifier.

## 2.2.0 · Unreleased

- **Sort rules**: a list's `sort` keeps or drops items by sender, subject, text or link before any model is asked. The first matching rule decides; the rest go on to `classify` and `keep`. Dropped items stay out of pooled lists, traces record the rule, and calibrate leaves sorted items out.
- The Gmail adapter asks for the sender's name and address, so rules can match the address.

## 2.1.0 · Unreleased

- **Traces**: with `memory.traces: true`, every run saves one trace per judged item (item, classifier version, answers, decision) under `<memory dir>/traces`.
- **Feedback pages**: views take `template: "custom"` with `template_path`, `target` (`html` or `artifact`) and `feedback`. Every page gets a data block with numbered items; with feedback, the best held-back items of each list are shown for labelling. Two templates ship: `plugin:feedback-html` (export button) and `plugin:feedback-artifact` (claude.ai database). Templates are checked for the feedback hooks.
- **Labels** (`labels.py`): from the conversation by page number, from an exported file, or from an Artifact's database.
- **Calibrate** (`calibrate.py report | rejudge`): agreement with labels, wrong items, question means, better keep rules from stored answers; re-judging labelled runs with a proposed contract.
- Keep rules take `min_evidence`.
- New skills `compose`, `label` and `calibrate`; the run skill publishes Artifact views; `pipeline.py published` and `start --test --view-file`.

## 2.0.0 · Unreleased

A rebuild around a leaner, modular contract. 1.x contracts are not migrated; the [contract guide](docs/contract-guide.md#coming-from-a-13-contract) maps every 1.3 field.

- **Contract 2.0**: coverage threads (one source each) with named lists; classifiers and memory per contract. Views and runs are their own files; execution, budgets and composition left the contract.
- **Source adapters** (`sources/`): `x-treg`, `gmail`, `parallel-web`, `feed`, behind one interface. treg only for social media such as X; Gmail and Parallel through your connectors, read by the agent with pre-flight, exact tools and a proof field per item.
- **One pipeline** (`pipeline.py start | ingest | kept | render`) replaces the twelve runtime commands and the separate test run. Every list: fetch, drop shown, classify, keep. Pooled lists (`from` + `pool: not_kept`) replace the old serendipity block.
- **Keep rules**: `every_post`, `threshold`, `top_share` (with `min`), `top`.
- **One view renderer** for the needs-you and front-page templates; alerts stay visible, nothing else is reported on the page.
- **Memory**: a local store of shown items per contract; Supermemory as an optional mirror the agent saves to.
- **Removed**: Codex support, the 1.3 runtime (`runtime.py`, `run_plan.py`, `run_budget.py`, `surface_coverage.py`, `briefing.py`, `briefing_memory.py`, `test_run.py`, `benchmark_run.py`, `decide.py`), the selection and memory-record schemas, the briefing, discovery and agent-summary interfaces, and the functional evals that tested them.

## 0.11.0 · Unreleased

- Every decision model goes through OpenRouter's decisions endpoint with one key. New provider `openrouter` takes any decision model id (`perplexity/pplx-decider-v1.3:free`, `google/gemini-decision-1`, …); `jev` stays as its shortcut. The direct `perplexity` and `openai` providers are removed: a contract that names them no longer validates. The `& < >` escaping now applies to every model.
- Jev is called through OpenRouter directly (`POST https://openrouter.ai/api/alpha/decisions` with `OPENROUTER_API_KEY`) instead of through treg. treg is only for reading sources. The charge comes from the reply's `usage.cost`.
- A decision provider's key can also sit in `~/.config/attention-diet/.env`, so scheduled runs find it without a shell profile.
- HTTPS calls to decision providers use certifi's CA bundle; python.org builds on macOS have no system roots. `certifi` joins `requirements.txt`.

## 0.10.0 · Unreleased

- treg lists can set `select`: `every_post` shows every new post with no decision-model call, `top_share` shows the best-ranked share of what the decision model scored. `decide.py score` takes the `surface` and applies its rule; test runs score per list.
- A treg call that fails or returns no identifiable post is retried once; `retried_calls` counts the retries.
- `top_share` takes an optional `min_relevance`: entries below it never count, so a quiet day shows fewer than the share.

## 0.9.0 · Unreleased

- treg surfaces can watch accounts: `handles` with `{handle}` makes one call per account, and with `{from_handles}` one X search per group of accounts. `skip_replies` drops replies; entries are interleaved across calls and a failed call no longer stops the others.
- `scripts/import_following.py` prepares a contract revision that sets a surface's handles to the accounts you follow on X.
- A thread may set its own `interests`, which replace the contract's in the decision model's questions. The evidence rubric is asked only of `public_posts` threads.
- The short list and the front page show only the run's date and time above the title. Coverage, costs and helper remarks fold behind one Details control; unavailable sources and memory warnings stay visible. An empty list shows no overview and no Reasons toggle.
- New example, `examples/gmail-contract.json`: Gmail through the connector, keeping what needs a reply, someone waiting or a deadline, curated by Jev. The connector guide gains a Gmail section.

## 0.8.0 · Unreleased

**Views and test runs**
- Two new interfaces: `needs_you_html`, a short list of what passed with filters by section and source that work without scripts, and `front_page_html`, an edition with a lead story, second stories and rows for videos, posts and articles. Both are offline pages under the same Content-Security-Policy as the other HTML views; `scripts/views.py` builds their bodies from the selection data.
- `scripts/test_run.py` tries a contract while it is being written: it reads its feed and treg surfaces, scores them with the contract's decision model and writes `test-run.json` and an HTML preview in the contract's view. Nothing is remembered; browser and connector sources are listed as skipped.

Collection and curation become separate steps: a helper collects entries in one shape, a decision model scores them against the contract, and code decides.

**treg**
- New `treg` access type: each surface names one [treg](https://treg.to) catalog call in `treg_calls` (exact catalog id, query, `window_hours`), for public posts on X, Reddit, TikTok, YouTube, Hacker News and more, without a browser or platform sign-in.
- `scripts/treg_source.py fetch` runs only the contract's catalog ids through the signed-in `treg` CLI, finds the rows in any vendor's answer, drops rows outside the window, already seen or listed twice, and returns entries with a fixed-length basis. Engagement counts stay outside the basis, so a changed like count is not a new post. Each call's charge is returned.
- treg threads must be `public_posts`; a search reads one page, so a treg surface is a sample.
- New example, `examples/treg-contract.json`: X posts about building with agents, curated by Jev.

**Decision models**
- New optional `curation` section. `scripts/decide.py score` asks one question per interest, one per exclusion and one evidence rubric (echo, claim, first-hand) about each entry, and decides include, drop or undecided in code from `include_at`, `exclude_at` and `min_evidence`.
- Providers: `jev` (TypeSafe AI through treg), `perplexity` and `openai` (native Decisions APIs), and `claude` (the local CLI, prompted estimates). Keys come from the environment, never the contract.
- `decide.py questions` shows what the contract asks. Nothing learns from reading or clicks; thresholds change only through tune.

## 0.7.0 · Unreleased

**Feeds**
- New `feed` access type: a surface reads an RSS 2.0, RSS 1.0 or Atom feed named in `feed_urls`, with no browser, sign-in or host tool. Writers, newsletters, video channels, podcasts, preprint servers and many public institutions publish feeds.
- `scripts/feed.py fetch` takes the URL from the contract, reads at most 5 MB over plain https, refuses redirects away from https and documents that declare entities, and returns at most the window's number of unseen entries with a fixed-length plain-text basis, so an unchanged entry compares equal across runs.
- Feed threads must be marked `public_posts`; the run plan routes them to [integrations/feeds.md](integrations/feeds.md) with the account key `feed:public`.
- New example, `examples/feeds-contract.json`: writers, channels and podcasts you follow.

**Viewing a contract**
- New `view-contract` skill and `scripts/contract_view.py render`: one offline page showing what counts, what is left out, where the agent looks, when a check stops, surprises, what is remembered, what never happens, and the revision history from the changelog, with the exact contract folded at the end. Read-only.

**Earlier documentation changes**

- README leads with the attention contract, the finite check and your own view; examples are inbox newsletters and alerts, GitHub releases and selected accounts on an open network.
- The terms caution moves up: most platforms built around a feed prohibit automated access, so connectors, APIs and email alerts come first.
- New connector example, `examples/inbox-contract.json`, next to the browser sample.

## 0.6.0 · 2026-09-23

First public release.

**Runs**
- Every source is reached and its account verified before the clock starts, so waiting for a sign-in never uses reading time.
- When asked for an account action, the agent states that checks are read-only by design and offers to list what needs a response.
- `intent.excluded` applies to every source during selection, on top of each source's own exclusions.
- The run skill keeps the main flow; evidence rules for stopping, overruns and changed items, and the surprise slot, load only when needed.
- Bundled views end with one line explaining how to change what reaches you.

**Setup and tune**
- Setup checks that the chosen browser's tools exist in the session and asks instead of installing an unusable route.
- Tune also lists your diets and shows what a contract contains, changing nothing.
- The template sets one contract-wide inspection limit; a surface's own limit can only lower it.
- A hand-edited contract installed with `contract.py install` gets a changelog line.

**Browsers and views**
- Codex and Claude browser guides match the current Codex Browser plugin and Claude Browser pane tools; long lists are read with the bounded extraction helper.
- Every HTML view, not only scripted ones, must carry the offline Content-Security-Policy.

**Other**
- One shared contract fingerprint for planning, runs and contract edits.
- Behaviour evals for `claude plugin eval` (`evals/`), MIT licence, sample contract.

## 0.5.0 · 2026-09-21

- One run script: `runtime.py plan`, `start`, `capture`, `finalize`, `finish`. A source's clock starts with its first window or capture; `finalize` closes collection and saves local memory.
- Bounded capture windows: every inspected identifier is counted, only eligible candidates send comparison text, and the next allowance can come back with the capture.
- Explicit overrun recovery; briefings distinguish samples, reached limits, retrieval stalls and verified list endings. End claims need structured evidence. New selections use schema 1.2; 1.1 selections remain readable.
- Parallel collection: collectors capture into the same run with the same commands; no worker dispatch, checkpoints or candidate handoff.
- Setup and tune prepare small JSON patches; the helper handles validation, revisions, backups, changelog and proposal cleanup.
- Removed: `memory_context.also_consult`, `contract.py compose` and `migrate`, `briefing_memory.py import-legacy`, and rendering of selection 1.0 or contract 1.2 archives. A 1.2 contract must be migrated with plugin 0.3 first.

## 0.3 and earlier

Private development versions.
