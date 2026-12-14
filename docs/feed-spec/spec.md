# Spec: a local feed for Attention Diet

Planned on 2026-12-10 against v2.13.2, when the plugin lived in `plugins/claude/attention-diet/` of the mberto-compound repository. All six units are built (2.14.0 to 2.19.0). All paths below are relative to this repository's root unless they start with `~`.

Background: [Goal State v3.0](https://linear.app/ecosystem901209/document/goal-state-local-proactive-attention-stream-v30-c5664a4454d5) and [Feed view first](https://linear.app/ecosystem901209/document/feed-view-first-confirmed-intent-and-what-we-take-from-xs-algorithm-3e5d35b01aca) in Linear. This spec covers only the feed view. Hooks, modes and packaging from the goal state come later and are not specified here.

## Purpose

Max works in a coding agent most of the day and today gets one static page per morning run. He wants one local feed that he scrolls like a timeline: every kept item from every list in one ranked column, with + / − / comment on each post, so that he sees what deserves attention in one place and his explicit judgments sharpen what is kept. The feed is a template that other people can replace with their own, and the same template can also be published as a claude.ai Artifact.

## Approach

![The chosen approach, with the unit that builds each part](spec.drawio.svg)

The feed is a view of the run records that already exist. It adds a ranking step and a small local server, and it reuses the page contract that custom templates already follow.

### Parts

| Part | Status | Responsible for |
|---|---|---|
| `scripts/ranking.py` | new | Turning the kept records of the last days into one ordered list. No model call, no network. |
| Contract `feed` block | new field | The ranking's weights. Changed only through a contract proposal, like every other contract change. |
| `scripts/views.py` (page contract) | changes | Offering the ranked list and the host's abilities to templates; accepting a third target, `server`. |
| `interfaces/feed/template.html` | new | The Timeline look, shipped as `plugin:feed`. A template like the existing ones, replaceable by a custom one. |
| `scripts/feed_server.py` | new | Serving the feed on `127.0.0.1` while it runs; writing labels and card states; starting a Refresh. |
| `~/.local/state/attention-diet/feed/state.json` | new | Card states of "Needs you" items. |
| `~/.local/state/attention-diet/feed/refreshed/<run-id>.json` | new | The keys Refresh runs have already judged, so a Refresh judges an item once. |
| `scripts/pipeline.py` | changes | A Refresh run: restricted to the lists Python reads, traced, not remembered as shown. |
| `scripts/traces.py` | changes | Accepting the label `clear`, which withdraws an earlier label (as in commit `a0f0cbcb`). |
| `skills/compose/SKILL.md` | changes | Telling people how to write a feed template of their own. |

### How they talk

1. **Runs to ranking.** The server is started with an installed run definition (`runs/<id>.json`) and a feed view: `serve --run <run id> --view <view id>`. The run definition gives the contracts, the budget and whose run folders count; it keeps its own view, so the scheduled run still writes the newspaper. The feed view is a second installed view with `target: "server"`; the pipeline never renders it, the server does. `ranking.py` reads `~/.local/state/attention-diet/runs/*/state.json` for the run folders of that definition inside the feed window. It counts only folders that are finished (rendered, or a completed Refresh) and not test runs. Sections and weights come from the installed view and contracts, not from the copies inside each run folder. It takes the kept records whose list belongs to a section of the feed view, drops duplicates by `key` (the newest run wins) and scores each one. The view's `max_items` does not apply to the feed; the window is its only limit. `ranking.order(...)` takes the current time as an argument, so a test can fix it.
2. **The score.** A weighted sum of three inputs per record, each between 0 and 1, then a decay for repetition:
   - relevance: `scores.relevance` from the classifier; 1 for a record kept by a sort rule or an `every_post` list, which has no scores;
   - freshness: 1 when the item was first found (the start time of the first run folder in which it is kept), falling linearly to 0 at `freshness_hours`;
   - engagement: the record's position among the kept records of its own list in the window, by the figure `classify.upvotes` reads for it, as the keep rules do: the best gets 1, the worst 1/n; 0.5 when the record has no figure or is alone in its list;
   - the result is multiplied by `repeat_decay` once for every higher-scored item of the same list that was first found on the same day.
   - Ties are broken by `published` (newer first, missing last), then by `key`.
   - A watch record is ranked like any other but is never traced, so the template shows it without + and −.
3. **Weights.** The contract carries them: `"feed": {"weights": {"relevance": 0.5, "freshness": 0.3, "engagement": 0.2}, "freshness_hours": 72, "repeat_decay": 0.85, "days": 3}`. All fields are optional and these are the defaults. Records of different contracts are scored with their own contract's weights.
4. **Needs you.** The feed groups records from sections with `layout: "box"` in one collapsed row above the ranked posts. The row shows the number of requests and disappears when empty. Expand it to read the requests newest first, or use the bell on desktop to see them on their own. Each request stays pinned for up to 14 days unless you mark it done or dismiss it.
5. **Ranking to template.** The data block gains two keys beside the ones templates read today:
   - `feed`: the ordered items, each with the existing item keys plus `section`, `needs_you` and `state`;
   - `host`: what this host can do: `labels` (`server`, `db` or `export`), `states` (true or false), `refresh` (true or false), `last_checked`, and for the server a `token`.
   - The existing keys stay, so existing templates keep working. On the server `sections` holds the same window grouped by section, and every item carries the `run` it came from.
   - A view with `target: "server"` always has labels; it does not need `feedback.enabled`. Labels need traces, so the server refuses to start, with a message that says why, when a contract of the run has `memory.traces` off.
   - A comment belongs to a label: the comment field appears once a post is marked + or −, as in the existing templates.
6. **Template to server.** The page is served by the server, so it calls it on the same origin and sends the token with every write:

   | Call | Does |
   |---|---|
   | `GET /` | The view's template with the data block filled in. |
   | `GET /feed` | The current data block as JSON. The page polls it to learn about new items. |
   | `POST /labels` | One label `{key, list, run, label, comment}`; `label` is `like`, `dislike` or `clear`. Appended to `<memory dir>/traces/labels.jsonl` through `labels.add`. |
   | `POST /state` | One card state `{key, state, until}`; `state` is `new`, `snoozed`, `done` or `dismissed`. Written to `feed/state.json`. |
   | `POST /refresh` | Starts one Refresh run if none is running. `GET /refresh` says whether one is running. |

7. **Refresh.** The server starts a run of its run definition, restricted to lists whose source Python reads (`adapters.reads_by(source) == 'python'`); agent-read and pooled lists are left out. Each Refresh gets the definition's budget. The run is traced, so its items can be labelled. It writes no page, so the newspaper in `latest/` stays as the scheduled run left it; its folder is marked as a completed Refresh, which is how the feed counts it. It is not remembered as shown: the next scheduled run judges the same items together with everything else, gives them their line and puts them on the newspaper. A Refresh does skip every key that an earlier Refresh inside the window already judged (kept in `feed/refreshed/<run-id>.json`), so a click judges only what is new at the source, costs nothing when nothing is new, and cannot change what an earlier click kept. The feed shows each key once.
8. **Targets.** A view names the template and the target. `server` is new. `artifact` publishes the same template through the existing publish path, which renders one run: on an Artifact `feed` holds that run's kept items in ranked order, not the window. The template then finds `host.labels == "db"`, `host.states == false` and `host.refresh == false`, and shows no state or Refresh controls.

### What the server is not

It binds `127.0.0.1` only, on a free port unless `--port` names one, answers 403 to requests whose `Host` is not `127.0.0.1` or `localhost`, and makes a new token at each start. It runs in the foreground until it is stopped. It installs no login item and no background service. `scripts/label_server.py` from v2.12.0 (commit `a0f0cbcb`, reverted in #437) is the starting point for the request handling and its tests; its `install`, `uninstall` and launchd parts are not brought back.

### The look

`spec.timeline.html` beside this file is the confirmed look, as a working mockup filled with real items. It is a reference for the template, not the template: it does not follow the page contract.

## Rejected

- **A persistent feed store that the pipeline writes into, with SSE (the goal state's plan).** It needs a store schema, a mapping and a backfill before the feed shows anything, and SSE buys nothing while runs are daily. It comes back when hooks need a fast store.
- **Only a published Artifact, no server.** Not local, no Refresh, nothing arrives at the top.
- **A static feed page per run with exported labels.** The export step is why there are 1,783 traces and no labels today.
- **Learning the order from clicks, dwell or opens, as X does.** It breaks the rule that contracts change only through explicit labels and approved proposals.
- **An endless timeline.** Every run is finite, and so is the feed.
- **Relevance alone as the score.** Every kept item scores 0.83 to 0.97, so it cannot order a timeline; one list takes 4 of the top 10 places.

## Behaviour

- **S1.** `feed_server.py serve --run <run id> --view <view id>` prints one `http://127.0.0.1:<port>/` address, and opening it shows the feed. A request with another `Host` header gets 403.
- **S2.** The feed shows the kept items of all the view's lists from the finished, non-test runs of the last `days` days as one column, ordered by the score in Approach 2, with no section headings. A fixture of runs gives the same order on every call with the same clock.
- **S3.** The order depends only on the records and the contract's `feed` block. Labels, card states and opened links do not change it.
- **S4.** A contract without a `feed` block validates and ranks with the defaults. A `feed` block is changed through a contract proposal.
- **S5.** Items of sections with `layout: "box"` sit above the ranked posts and carry Open, Snooze, Done and Dismiss. Done and Dismiss remove the item. Snooze removes it until its time. All three survive a restart of the server. An item that is neither done nor dismissed stays pinned after its run has left the window, for at most 14 days.
- **S6.** Clicking + or −, or saving a comment on a marked post, appends a row to `traces/labels.jsonl` at once, and the count in `labels.py show --contract <id>` goes up by one. Clicking the same mark again withdraws it. No file is exported.
- **S7.** The feed ends. After the last item of the window it shows that it is caught up and when the sources were last checked, with the Refresh control.
- **S8.** Refresh reads only the lists Python reads and stays inside the run's budget. Kept items that were not in the feed before appear behind an "N new" control at the top and are inserted when it is clicked. The next scheduled run judges them again with everything else, and the feed still shows each of them once. A second Refresh with no new source items adds nothing and makes no decision call. A Refresh leaves the newspaper file untouched.
- **S9.** When a scheduled run finishes while the page is open, its new items appear behind the same control without a reload.
- **S10.** A view with `target: "server"` and a template of the person's own passes `contract.py validate --kind view` when it reads `data.feed`, and the server serves it. The compose skill describes the `feed` and `host` keys and the calls of Approach 6.
- **S11.** A view with `template_path: "plugin:feed"` and `target: "artifact"` publishes through the existing path. On that page + and − save to the Artifact's database, and no state or Refresh control is shown.
- **S12.** The server reads sources only through Refresh and writes nowhere outside the state home and the memory directory. Source text is set as text, never as markup, and only `https://` links are linked.
- **S13.** Every existing view and template renders as before: the existing 90 tests pass unchanged, apart from the label tests that gain `clear`.
- **S14.** Stopping the server leaves no process, login item or service behind.

## Out

- Hooks, `normal` and `focus` modes, the interrupt budget and chat commands such as "what's waiting".
- A feed store, SSE, and other adapters (charter, life_os) feeding in.
- Refreshing mail, Parallel or browser lists from the feed.
- Card states on ordinary posts. They carry labels only.
- A starter contract, setup for new users and cross-host guides.
- Write actions such as reply drafts.
- DSPy or GEPA optimisation, and a "ready to calibrate" signal.
- Changes to the newspaper, the morning paper or the other templates.
- Collapsing several items about one story into one post.

## Decisions

Max's:

- **What comes first?** "Lets first start with the feed view. This has to look different than a static page and it has to look like a modern feed like X."
- **What sets the order?** A weighted sum with weights in the contract, changed only through labels and approved proposals. Nothing is learned from clicks. (Confirmed.)
- **Does the feed end?** Yes: caught up, last checked, and it refills only from a run or Refresh. (Confirmed.)
- **One timeline or sections?** One ranked timeline with "Needs you" on top. The newspaper stays as a second view. (Confirmed.)
- **A local server?** Yes, started on demand, no login item. (Confirmed.)
- **Which look?** "Lets start with Timeline."
- **What does Refresh do?** "Python lists only."
- **Which architecture?** The server, with the feed as a template people can customise, and the Artifact feed as a second host of the same template. ("Yes" to page D.)
- **The fresh readers' objections?** Agreed on 2026-12-10: freshness counts from when a run first found the item; repeat decay counts only items found the same day; a Refresh is not remembered as shown and judges each item once per window; "Needs you" items stay pinned until done or dismissed, for at most 14 days.

Mine, easy to change later:

- The default weights (0.5, 0.3, 0.2), `freshness_hours` 72, `repeat_decay` 0.85 and `days` 3.
- Engagement is ranked within its own list, so that 5,000 GitHub stars and 70 paper upvotes can be compared.
- "Needs you" is recognised by the section's `box` layout, not by a new field.
- The server is started with a run definition and a feed view: the run names the contracts and the budget and keeps its newspaper view.
- Records without a relevance score count as 1, because an explicit rule kept them.
- An Artifact feed holds one run, not the window.
- The page learns about new items by polling `GET /feed` once a minute.
- The server stays in the foreground and gets a new token at each start.
- Clicking − marks the post and does not hide it.

Max overruled no recommendation.

## Open

- **Posts from a Refresh have no agent-written line.** In a scheduled run the agent writes one line per kept item; Refresh has no agent. Meanwhile the builder shows the source's own title and the start of its text for those posts.
- **Whether the draft weights give an order Max agrees with** is not known. Unit 1 ends with Max reading the top 20 of his real runs. If the order is wrong the weights change, through a proposal; the builder does not tune them alone.
- **Held-back items for labelling** ("you missed this") exist on the newspaper and not in the feed. Meanwhile calibration gets its "should not be kept" labels from − on kept posts only.
- **The weighted score may not be worth having.** Items of one run share one freshness value, relevance moves the sum by about 0.07 and one decay step by about 0.13, so the order may come out as "newest run first, lists taking turns". Unit 1's first step prints both orders. Max agreed on 2026-12-10: if he cannot tell them apart, the simpler order is used and Unit 2 is dropped.
- **A custom template that ignores `host`** would show a Refresh control on an Artifact. Meanwhile validation checks only that the template contains `data.feed`; it does not check behaviour.

## Units

Each unit is one pull request and follows the plugin's habits: tests in `tests/`, an entry in `CHANGELOG.md`, a version bump in `.claude-plugin/plugin.json` and the marketplace file. Run the tests from the plugin folder with `~/.cache/attention-diet-venv/bin/python -m unittest discover -s tests`.

### Unit 1: a ranked feed on a local address, with labels that save

- **Serves:** S1, S2, S3, S6, S12, S14.
- **First step:** `ranking.py top --run <run id> --view <view id>` prints the top 20 of the real runs as text, once by the score and once by the plain order "newest run first, lists taking turns". Max reads both before the server and the template are written; see Open for what follows from it.
- **Gap:** there is no cross-list order, no server and no label path without an export. This unit tests the riskiest assumption: that one score gives an order worth scrolling.
- **Work, by its result:** `feed_server.py serve --run <run id> --view <view id>` shows the last three days of kept items from the real run folders as one ranked column in a first version of the Timeline template (post text, source, age, +, −), with the `box` items pinned on top without state controls. A click on + or − is a row in `labels.jsonl`, and a second click withdraws it: `traces.py` accepts `clear` again. Weights are the defaults, held in `ranking.py`.
- **Check:** `python -m unittest discover -s tests -p 'test_ranking.py'` and the same with `-p 'test_feed_server.py'` find no tests today ("Ran 0 tests"). After the unit both pass and covers: the same order on every call, order unchanged by labels, 403 on a foreign `Host`, 403 without the token, a label row written and withdrawn, test and unrendered run folders ignored. Then, by looking: start the server on the real runs, click +, and see the count in `labels.py show --contract standard_updates` go up.
- **Needs:** nothing.

### Unit 2: the weights live in the contract

- **Serves:** S3, S4.
- **Gap:** the weights sit in code, so they cannot be changed through a proposal.
- **Work, by its result:** `schemas/contract.schema.json` and `contract.py` accept the optional `feed` block; `ranking.py` reads it per contract; `contract_view.py` says it in plain words; the contract guide documents it.
- **Check:** a new test in `tests/test_contract.py` validates a contract with a `feed` block and one without, and a test in `tests/test_ranking.py` shows that two different weight sets order one fixture differently. Both fail today: the schema rejects the unknown `feed` key.
- **Needs:** Unit 1.

### Unit 3: the feed is a template on the page contract

- **Serves:** S7, S10, S13.
- **Gap:** the first template is wired to the server directly, so nobody can replace it, and it lacks most of the Timeline look.
- **Work, by its result:** `views.py` fills `feed` and `host` into the data block and accepts `target: "server"`; a feed view is installed beside the newspaper view; `interfaces/feed/template.html` is the full Timeline of `spec.timeline.html` (media, why, comment, withdraw, the closing row), installed as `plugin:feed`; an example view lies in `examples/views/`; the compose skill documents the keys and calls. The server serves whichever template the view names.
- **Check:** new tests in `tests/test_views.py`: a view with `target: "server"` validates, its data block holds `feed` in ranked order and `host`, and a custom template without `data.feed` is reported as missing it. They fail today: `server` is not in the schema's `target` enum. The existing tests pass unchanged.
- **Needs:** Unit 1.

### Unit 4: "Needs you" cards keep their state

- **Serves:** S5.
- **Gap:** nothing records that a card was snoozed, done or dismissed.
- **Work, by its result:** `POST /state` writes `feed/state.json`; the data block carries each item's state; the template shows Open, Snooze, Done and Dismiss on pinned items and hides the ones that are done, dismissed or still snoozed.
- **Check:** a new test posts `done` for one key, restarts the server object and finds the item gone from `GET /feed`; a snoozed item is back once `until` has passed (the test fixes the clock). It fails today: there is no `/state`.
- **Needs:** Unit 3.

### Unit 5: Refresh and new items at the top

- **Serves:** S8, S9.
- **Gap:** the feed changes only when a scheduled run has finished and the page is reloaded.
- **Work, by its result:** `pipeline.py` can start a Refresh run: restricted to Python-read lists, traced, rendered, not remembered; `POST /refresh` starts it, one at a time; the page polls `GET /feed` and shows "N new" for items it does not have yet.
- **Check:** a new test in `tests/test_pipeline.py` starts a restricted run on a fixture contract with one feed list and one mail list and finds only the feed list read, its items traced, the shown store unchanged and no page written; a second Refresh run on the same fixture makes no decision call. A server test finds a second `POST /refresh` refused while one runs. Both fail today: no start option restricts a real run to the Python-read lists, and there is no `/refresh`.
- **Needs:** Unit 3.

### Unit 6: the same template as an Artifact

- **Serves:** S11.
- **Gap:** `plugin:feed` has only been tried on the server.
- **Work, by its result:** a view with `plugin:feed` and `target: "artifact"` validates and publishes; the template saves labels to the Artifact's database as `feedback-artifact` does, and shows no state or Refresh control there.
- **Check:** a new test renders `plugin:feed` with `target: "artifact"` and finds `claude.use("db")` in the page, `host.refresh` false and `host.states` false in the data block. It fails today: there is no `plugin:feed`. Then, by looking: publish one run and click + on the phone.
- **Needs:** Unit 3.
