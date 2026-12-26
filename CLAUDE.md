# Attention Diet: working on the plugin

**Purpose.** More agency over your attention: the reader's own, deliberate rules stand between them and the sources that pull on them. Test a change against it: does the reader decide, can they see why something was shown or left out, does it end, and do the rules change only when they agree? Prefer less checking over more. Do not promise what the plugin does not do: it does not mute other apps, and without a filter a stream shows every new item.

Reference docs the skills read live next to them in `skills/*/references/`. The README is the user-facing doc. The scripts use only the standard library and run on Python 3.9 or later; keep it that way, because users install nothing. Run the tests with `python3 -m unittest discover -s tests`; CI (`.github/workflows/tests.yml`) runs them on every pull request and on main, the browser and schema tests included. Tests import `tests/helpers.py`, which keeps your own profile and keys away from them. `tests/test_validation.py` also compares the schema checks with `jsonschema`, and skips that part without it (`pip install -r requirements-dev.txt` in an environment of your own); run it for any change to `schemas/` or `scripts/validation.py`. `tests/test_browser.py` drives the feed page in Chromium and is skipped without Playwright (`pip install playwright && playwright install chromium` in that environment); run it for any change to `interfaces/feed/template.html` or its `parts/`, and keep the `data-part` and `data-control` names it checks stable, because shared themes rely on them. The same goes for `tests/test_runtime.py` and `tests/test_own_interfaces.py` and any change to `interfaces/runtime/`, Posters, Running, Museum or Playbill. `tests/test_page_browser.py` drives the claude.ai page and also needs `ATTENTION_PAGE_PYTHON`, a folder made by `python3 scripts/page_build.py python --out FOLDER`; run it for any change to `page/`. Bump the version in both `.claude-plugin/plugin.json` and `.codex-plugin/plugin.json` for each release.

## Architecture

Diagrams: [docs/architecture.drawio](docs/architecture.drawio), three pages (Architecture, How a run works, Attention contract). Open the file in draw.io or with the drawio tools' `load_diagram`, and save changes back to it.

One pipeline, small modules, each with one job. The agent does only what Python cannot: call connectors, read a browser, and, for a page a run writes, one line per kept item.

| Module | Job |
|---|---|
| `scripts/pipeline.py` | One run: `start`, `ingest`, `kept`, `render`. Holds the run state in one folder. |
| `scripts/refresh.py` | Feed refresh schedules and optional agent handoff for remaining streams. |
| `scripts/direct_sources.py` | Optional direct Gmail and Parallel readers and Gmail authorization. |
| `scripts/history.py` | The run folders: writes and reads a run's state, reads every finished run once per change, and moves old ones to an archive on request. |
| `scripts/ranking.py` | Ranks a rolling window from finished runs and separates pinned requests. |
| `scripts/cross_source.py` | The `cross_source` order: one story from several sources, primary pages first. Used when a contract's feed asks for it. |
| `scripts/same_event.py` | One story per event: which kept stories report the same one, asked of the decision model, and the fold the feed draws. |
| `scripts/feed_server.py` | Serves the local timeline, persists explicit feedback and card state, and runs refreshes. |
| `scripts/editor.py` | The feed's stream editor: one stream as a form, a change replayed over its recent traces, new wording scored on request, and save and undo through `proposals.py`. |
| `scripts/usage.py` | What a run's streams read, judged, kept and cost over its last days, from the finished run folders; which were never readable, and which were read and never found an item. |
| `scripts/explore.py` | For the explore skill: the reader's profile (streams, interests, usage, marks), a patched stream tried as a test run, and the effect of a patch on the feed's stories. Changes nothing. |
| `scripts/rules_changed.py` | What a changed rule means for stories already judged: asks it about the feed's window at the next check, takes out what it no longer keeps, brings back what an undo keeps again; `effect` shows that before the reader agrees. |
| `scripts/themes.py` | Validates [themes](skills/compose/references/themes.md) (look, arrangement of the modules, checked CSS), loads local designs and stores the theme and color mode chosen per view, and turns a theme into a page's style. |
| `scripts/benchmark.py` | Freezes historical candidates and compares three orders from blinded judgments. |
| `scripts/adapters.py` | One interface for every source: `fetch(list) → entries` for Python-read sources, through one table of readers by access type (`READERS`), `agent_task(list)` for the rest. |
| `scripts/treg_source.py` | treg calls built from an adapter and a stream's values; rows normalized into entries; one retry. |
| `scripts/exa_source.py` | Exa searches; Exa Decisions for watch streams, and the words of their answers. |
| `scripts/github_source.py` | GitHub repository searches through the signed-in `gh` CLI. |
| `scripts/youtube_channels.py` | YouTube channel handles resolved to their public feeds. |
| `scripts/hf_papers.py` | Hugging Face daily papers, by upvotes. |
| `scripts/feed.py` | RSS, RSS 1.0 and Atom, https only, bounded; and the feed behind a homepage. |
| `scripts/item_identity.py` | One stable identity per item; normalizes X links. |
| `scripts/sorting.py` | A stream's sort rules, applied before the decision model. |
| `scripts/classify.py` | Classifier questions, the decisions call (OpenRouter, or a maker asked directly as `typesafe:MODEL`), and the keep rules. |
| `scripts/keys.py` | The key filtering needs: checks it with one tiny call, and takes it in the reader's own terminal. `presets.py adopt` stops without a working one. |
| `scripts/models.py` | The decision models OpenRouter offers, and a test of one against a classifier's questions. |
| `scripts/memory.py` | The local store of shown items; documents for an optional Supermemory mirror. |
| `scripts/interfaces.py` | The interfaces from `interfaces/catalog.json` and the reader's own from the config home, the template each uses per target, the join of a template with its `parts/`, and of a layout with the runtime. |
| `scripts/interface_check.py` | Reads a layout, draws it with every sample feed where Playwright is installed, tries its controls, counts the screens a feed takes and takes pictures. |
| `scripts/interface_samples.py` | The fictional feeds it draws: six different contracts (one source, many, wide, mail, papers, posts), none, awkward and arriving stories. |
| `scripts/views.py` | One renderer for every view: an interface or a template of your own. |
| `scripts/newspaper.py` | The edition that the Newspaper interface shows, rendered in Python. |
| `scripts/contract.py` | The store: validate, install and list contracts, views, runs and sources; the versions an install replaced, and putting one back. |
| `scripts/proposals.py` | The only way a contract changes: prepare, apply, discard, history and undo. |
| `scripts/view_sync.py` | How a view follows a contract's streams when a proposal adds or removes one. |
| `scripts/import_feeds.py` | Setup's optional import: an OPML file or homepages, to checked feeds in groups that `draft` and `adopt` take with `--import`. Adds nothing itself. |
| `scripts/import_following.py` | Store the accounts an X user follows, for `following_of` streams. |
| `scripts/contract_view.py` | A contract in plain words, and the outline the feed's Attention Contract view lists. |
| `scripts/brief.py` | For the tune and calibrate skills: a contract with the path of everything a patch can name, and one stream against the reader's labels, as Markdown made for a model. Changes nothing. |
| `scripts/traces.py` | Traces of judged items and your labels, per contract. |
| `scripts/labels.py` | Add labels from the conversation, an exported file or an Artifact database. |
| `scripts/calibrate.py` | One stream against your labels: agreement, better keep rules, and re-judging with a proposed contract. |
| `scripts/feed_preview.py` | The whole feed replayed with your labels: one proposed change, before and after side by side, confirmed on held-out labels. |
| `page/host.py` | The plugin inside a claude.ai page: its modules in the browser's Python, with Claude's answers from the page. Also run by `page_check.py`. |
| `page/shelf.py` | How that page's files are saved and shared between devices: documents that are never overwritten, and one merge for the page and the computer. |
| `scripts/page_build.py` | The files of that page: the page, the plugin and Python for the browser, whose three files are checked against published hashes. |
| `scripts/page_check.py` | The computer's part of that page: reads its RSS streams, judges them by its rules, and packs the result for its inbox. |
| `scripts/start.py` | The launcher: checks the Python version, then runs a preset, key, import or theme command. |
| `scripts/presets.py` | Presets and starters: list, connectors, preview, draft (with `--try`, what it would show today), adopt, refresh, finish, open. |
| `scripts/validation.py` | Validates documents against `schemas/`, with the standard library. Refuses a schema keyword it does not implement. |
| `scripts/common.py` | Helpers the modules share, among them `again`: the one retry every source reads through. |
| `scripts/browser_extract.js` | Bounded DOM extraction for browser sources. |

### One stream

The docs and the feed say **source** for an entry under `coverage_threads` and **stream** for an entry under its `lists`. Field names, flags (`--list`) and ids (`contract.thread.list`) keep the older words; a source's `source` field names its adapter.

```
adapter.fetch or the agent's items ─► drop shown and already taken ─► hold repeats ─► classify.judge ─► classify.keep ─► records
```

- Sources that charge nothing (`pipeline.FREE_READS`) are read side by side as soon as a run starts, the streams of one source one after another; sources that charge wait for their turn and its budget check. Judging keeps the contract's order, so an item two streams find still belongs to the first: a stream whose early read holds a taken item is read again.
- **Shown** comes from the contract's memory store. **Taken** means an earlier stream of the same run already holds the item, so one post shows once even when two streams find it.
- A plain feed read before goes on from its newest seen entry, less a day (`feed.fetch_url`), or without dates, if a read left entries over, from its last seen one: what it passed over then does not come back as new. A stream not read before from that place (`pipeline.read_before`) starts at the top, also when another stream showed one of its stories.
- A **repeat** is the same story under another link: its headline matches (`cross_source.same_story`, amounts such as $400M and US$400 million read alike) one shown in the last 14 days or kept earlier in the run. It is held as “Shown before” without a model call. A page reported over http and https counts as one item (`item_identity.count_key`).
- A stream with `from` and `pool: not_kept` waits until its streams are finished, then judges what they did not keep.
- A **watch stream** skips judging: Exa answers its questions with the search, and `pipeline.watch_record` turns the answers into one record, kept when `show_when` reaches `show_at` and a page is new. Memory stores the pages it showed, not the watch.
- **One event, one story.** After judging, a run or Refresh whose view is the feed asks the decision model about each newly kept story and the stories closest in wording (`same_event.apply`, two questions, both at least 0.7). A match is recorded as `same_as`; `ranking.rank` shows the first report with the others as `alternatives` (“3 more on this”). Nothing is held back, `every_post` streams are never sent, and a layout that does not list the others gets every story by itself (`views.shows_others`). The `cross_source` order keeps its own rules.
- `classify.judge` tries a call again after a pause when the failure passes (timeout, 429, 5xx), asks the classifier's `fallback_model` about items its model left unanswered (without one, a Jev model falls back to the same model at TypeSafe when `TYPESAFE_API_KEY` is set: `classify.fallback_of`), and leaves a model alone for the rest of a stream after three failed items in a row. An unanswered item is held as "No answer" and is not remembered, by a run or by a Refresh, so it is asked again.
- **Changed rules** count for the feed as it is: a check or Refresh asks them about the stories the feed judged in its window (`rules_changed.apply`): those they no longer keep are recorded as `withdrawn`, which `ranking.kept` takes out, and held ones they keep now appear. A story rated up stays. A question already put to the same model about the same item is not put again (`rules_changed.remembering`, from the finished runs and `feed/answers.json`): only changed wording is asked, so the preview is what happens and an undo puts back exactly what was there. What a Refresh judged is not fetched again by the next, nor by a check whose view is the feed.
- A record keeps the item, the classifier, the model that answered, the scores, `kept` and the reason. The view reads kept records only. The live feed shows the source's own headline and the start of its own text, never the agent's line.

### What the agent does

`start` prints a task per connector or browser stream: the exact tool call with its arguments, the proof field, the account to check and the window. The agent confirms the tools exist, calls them, and hands the items to `ingest`; `ingest` rejects items without proof, with another account, or from another tool. A connector's tools carry another namespace in each host (a UUID where a scheduled task runs, `mcp__claude_ai_Gmail` in Claude Code, or `mcp__gmail` / `functions.mcp__gmail` in Codex), so beside the adapter's pinned names the same tool under a namespace that names the connector counts (`adapters.connector_tool`). A reader's own UUID namespace lives in `connectors.json` in the config home, never in a shipped adapter (`adapters.load`). An adapter with `account_check` names the parameter of its proof link that holds the account (`proof.account_param`), and may say how a view shows a stream of a given name (`sections`); and how the pages name and picture its items (`display`: a name, what an item is, what its count is called); generic code names no service. The one source without a connector, `agent-web` (`access.type: agent`), names the host's own read tools instead (`contract.BUILTIN_TOOLS`), and its proof is the https link the search returned. A stream it cannot read is reported with `--unavailable`, which shows as an alert on the page.

### Budget

A run checks its dollar and time budget before each stream, at agent handoff and before each model request, including retries and fallbacks. Each stream records source and model charges in `charged_micro`. Once the budget is spent, the run skips remaining streams, withdraws pending agent tasks and reports the gap. Requests already in flight can still incur charges.

### A feed on claude.ai (trial)

`page/` is the feed as a private claude.ai Artifact, so the same feed opens on a phone with the computer off. It runs the plugin's own modules in the browser (Pyodide); no rule, judgement or ranking is written twice. The [page skill](skills/page/SKILL.md) creates, checks and updates it.

- **The page owns the rules and the ratings.** They are the files of a config and state home, kept in the reader's private part of the page's database (`data/users/<id>/feed/files`, in parts of 60,000 characters). A reader sets the feed up, rates and changes rules in the page, with Claude; every change shows its effect first, and its card offers Undo while the page stays open.
- **No save overwrites another.** The database has no transactions, so a save (`page/shelf.py`) is a new document, written last, that names the parts of every file and the saves it was made after. One that is cut short changes nothing. Saves that did not know each other are merged on reading, the same way on every device: lines and keys of both. Two changes of the rules at once cannot be mixed: one of them stays, the same one on every device, and a page whose change was left out says so. `tests/test_shelf.py` runs random histories of three devices against this; keep it passing for any change to saving. What was replaced stays a day. Nothing is archived yet: a changed file is written whole, so a feed checked twice a day grows by some tens of MB a year, and the database holds 100 MB. "Start over" begins a new generation, and older ones no longer count.
- **A step runs again.** Python in a page cannot wait. `host.step` runs a step with what is known; if it needed Claude, the files are put back, `app.js` asks, and the step runs again with the answers.
- **A computer only adds.** A page cannot reach other sites. `page_check.py` reads the page's files, reads the RSS streams, judges them with `claude -p --model haiku`, and writes one package to `feed/inbox`. The page takes it in once and then deletes it. `host.pack` refuses a package that changes anything else.
- **claude.ai's limits.** Scripts may come from its CDN, data only from the page's own files, so Python's data files are shipped with the page. Visitors on a public link do not get `python_stdlib.zip`, so the page does not open for them.

An agent does this with the Artifact tools: `page_build.py build --out FOLDER` prints the files to publish and the capabilities to declare, and `created` keeps the page's link and the hash of each of its files in `page.json` in the config home, so the next build holds only what changed. For a check it lists `feed/files` to a file, runs `page_check.py`, and writes the printed documents. A schedule is a scheduled task on the reader's computer; only `feed` streams were tried. Never commit a page's saved files: they hold a reader's rules and ratings.

### What is not here

No background scheduler (automatic Refresh runs only while the feed server is up and never asks an agent; full checks need a scheduled task in Claude Code or Codex that calls the run skill), no learning from clicks (explore reads marks and comments only), no account actions, no source-specific code beyond the adapters and the X link normalization in `item_identity.py`.

## Commands

`PYTHON` is `python3` (3.9 or later); `SCRIPTS` is the plugin's `scripts` folder. Every command prints JSON (`contract_view.py` and `brief.py` print Markdown); errors go to stderr as `{"error": ...}` with exit status 1.

### A run

```sh
PYTHON SCRIPTS/pipeline.py start --run morning                          # an installed run
PYTHON SCRIPTS/pipeline.py start --run morning --agent                  # only the streams an agent reads, as a Refresh made from a chat
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --view morning
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --test   # preview every list, no memory
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --test --only morning_attention.x.off-map
```

`start --agent` reads nothing itself: it prints the agent's tasks, skips what an earlier Refresh judged, and its `render` finishes a Refresh (`refresh: done`, `agent_only`), so no page is written, nothing is remembered as shown, and the feed's automatic Refresh keeps its own clock.

`start` reads and judges every Python-read stream and prints `dir` (the run folder), `agent_tasks` and per-stream status.

```sh
PYTHON SCRIPTS/pipeline.py ingest --dir DIR --list morning_attention.web.inspiring-posts --input - <<'JSON'
{"via": "mcp__…__web_search", "items": [{"identifier": "https://…", "url": "https://…", "title": "…",
  "text": "…", "published": "2027-01-14T10:00:00Z", "search_id": "search_…"}]}
JSON
PYTHON SCRIPTS/pipeline.py ingest --dir DIR --list morning_attention.email.inbox --unavailable "Gmail connector not found"
PYTHON SCRIPTS/pipeline.py kept --dir DIR
PYTHON SCRIPTS/pipeline.py render --dir DIR --input - <<'JSON'
{"lines": {"<key>": "One line about the item"}}
JSON
```

`render` writes the page, saves shown items to memory, kept and below the cut (not in a test run) and, with a Supermemory mirror, writes `mirror-<contract>.json` in the run folder for the agent to save.

### A feed on claude.ai

```sh
PYTHON SCRIPTS/page_build.py build --out FOLDER                           # the files to publish; --python FOLDER skips the 12 MB download
PYTHON SCRIPTS/page_check.py --state DOCS.json --out FOLDER               # one check on this computer, for the page's inbox
```

### Feedback

```sh
PYTHON SCRIPTS/labels.py add --dir DIR --input - <<'JSON'
{"labels": [{"n": 2, "label": "dislike", "comment": "hype"}]}
JSON
PYTHON SCRIPTS/labels.py import --input ~/Downloads/labels-<run>.json
PYTHON SCRIPTS/labels.py show --contract morning_attention
PYTHON SCRIPTS/calibrate.py report --contract morning_attention --list morning_attention.x.agent-search
PYTHON SCRIPTS/calibrate.py rejudge --contract morning_attention --list morning_attention.x.agent-search --proposal ID   # or --file proposed.json
PYTHON SCRIPTS/feed_preview.py preview --run morning --instruction "more first-hand work"   # --markdown, --prepare; demo: a synthetic example
PYTHON SCRIPTS/pipeline.py published --dir DIR --url https://claude.ai/…   # after publishing an Artifact view
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --test --view-file view.json
```

### The feed

```sh
PYTHON SCRIPTS/contract.py install --kind view --file examples/views/feed.json   # a view with target "server"
PYTHON SCRIPTS/feed_server.py serve --run morning --view feed             # prints http://127.0.0.1:<port>/, the port it had last (feed/ports.json); Ctrl-C stops it
PYTHON SCRIPTS/ranking.py top --run morning --view feed                   # the first 20 items of the feed as text
PYTHON SCRIPTS/usage.py --run morning --days 14                           # per list: judged, kept, calls and cost
PYTHON SCRIPTS/history.py list --run morning                              # the run folders kept
PYTHON SCRIPTS/history.py archive --older-than 90 --run morning           # moved to runs-archive, never deleted; 30 days at least
PYTHON SCRIPTS/explore.py context --run morning                           # lists, usage and marks, for the explore skill
PYTHON SCRIPTS/explore.py effect --run morning --input -                  # {contract, patch}: stories that would leave or appear
PYTHON SCRIPTS/explore.py trial --run morning --input -                   # {contract, patch, list}: a test run of the patched list
```

`serve` shows the kept items of the run's last days as one ranked column and saves +, − and comments as they are made. Items that need you wait in a collapsed list at the top of the feed and carry Snooze, Done and Dismiss; their states are kept in `feed/state.json` in the state home. Nothing else sits above the stories: every control is in the sidebar, which the reader can hide (kept in `feed/prefs.json`). It has three groups: reading (Feed, with Hide), controls (Sources, Refresh) and the feed itself (Attention Contract, Usage), then Theme; from 1080 pixels on, a name stands beside each icon; below that a button names itself on hover or focus (`data-tip`). What was found since the reader's last look comes first (`feed/looks/<run>.json`, `/look`; a reload within two minutes is the same look, unless a check found something in between), above a line that can fold the rest away (the choice is kept in `feed/prefs.json`). Nothing ranks or learns from a look. **Sources** filters by the services of the items on the page, until the page reloads. The **Refresh** menu says when the sources were last read and which streams were not. Under each story one row holds the source's own figures (stars, upvotes, comments), then **Rate** (more or less like this, with a comment), **Why** (the reason and the decision model's score), **Open** and **Copy**, which puts the story's title, source, link and reason on the clipboard for an agent; a panel opens under the row. Clicking **Refresh** opens its menu and starts, unless this page saw a check finish within two minutes, a single budgeted pass through Python readers, optional direct APIs and any remaining agent tasks. Only an explicit manual click can send those tasks to the launching agent. Automatic refresh runs locally while the server is alive. Copy, a contract change and a new theme still use the clipboard. A Refresh skips what an earlier Refresh judged (`feed/refreshed/<run-id>.json`): for 90 days, longer than any stream's window, and for as long as its feed lists it. An item the model left unanswered is not remembered, and the next check's `waiting` keeps a feed from passing over it. The page then says how many stories were not judged and why (`host.unjudged`, `keys.why_unanswered`), and does not blame the site. An automatic check that reached no source does not count and is tried again (`refresh.Schedule.missed`). A page whose server is gone says so after two unanswered polls. **Usage** in the rail draws `usage.py`'s report for the last 14 days as one bar per stream on one scale, read and kept, with a cost column once a stream's own cost is known (recorded from 2.25 on; older run folders hold the run's total only). Usage, Attention Contract and an opened stream share one head (`.view .vtop`: the name, and the figure that sums the view up), and the two views may grow wider than the reading column, to the right, so the sidebar stays put. **Attention Contract** in the rail lists the streams with what each one read and showed (`contract_view.outline`); the reader sets how far back it counts, as days or as a since date (`contract` in `feed/prefs.json`, 14 days until chosen). A stream opens as four steps the reader can change: what it reads, its sort rules, its classifier's wording and its keep rule, plus its name in the feed. `editor.py` replays the change over the recent traces and says what would appear or go; the page holds no rule of its own. New wording is judged by the model only when the reader asks (**Score them again**), and what that cost is shown. **Save** installs the change through `proposals.py` as a new revision (the name in the view) and offers **Undo**; a form that is out of date is refused. Changing the wording of a classifier that other streams share copies it for this stream, unless the reader picks all of them. Watch streams, pools and anything larger go to the agent; new interests are added in a conversation with the explore skill. Streams only an agent reads are not a fault of a Refresh: the menu names them as read in your chat, and copies the request for `start --agent`. Coverage gives each stream the status of the last run that tried it (`current`: whether that was the newest one). The feed view names the streams and the interface (`feed`, or a template of your own: see the [compose skill](skills/compose/SKILL.md)); the run keeps its own view, or names the feed view itself: then a run writes no page, and `serve` and `top` can leave out `--view`. Every contract of the run needs `memory.traces`.

### Interfaces

An **interface** is how a reader reads (structure and controls); a **theme** is how it looks. The Feed's template keeps its style and script in `interfaces/feed/parts/`, one file per job (the page, the two drawings, themes; the shell, the contract view, usage, the rest); `interfaces.template_text` joins them where the template names them, so a page is still one file and the parts of the script share one scope. A view names its interface by ID. `interfaces/catalog.json` maps each interface to its template per target (`html`, `artifact`, `server`); templates are internal and never offered to a reader. Views with `template` (`needs-you`, `front-page`, or `custom` with `plugin:<folder>`) keep working; `custom` is otherwise for a template of your own. Feed applies a whole theme in the browser; the others get its colours and type from `themes.page_style`, through `$theme` and `$scheme` in their template. Each view has its own choice (`appearance.json`, `views`); a page without one keeps its own look. Feed, One at a time, Posters, Running, Museum, Playbill and the reader's own are live, on `feed_server.py`; the others are pages a run writes. Posters, Running, Museum, Playbill and the reader's own are **layouts**: a template without `<html>` and `$data`, which `interfaces.on_runtime` puts into `interfaces/runtime/page.html` with `runtime.js` (data, saving, new stories, refresh, errors) and `runtime.css` (a starting look in a CSS layer, so any rule of a layout wins). The runtime must never impose a look; what it offers is in the [interface guide](skills/compose/references/interfaces.md), and its names (`Attention.*`, `data-part`, `data-open`) stay stable, because the reader's own layouts rely on them. A layout that fails falls back to a plain list with the error. One at a time keeps the reader's place in `feed/seen/<run>.json` in the state home: a story passed or rated does not come back, a request stays until it is settled. Nothing ranks or learns from it.

```sh
python3 SCRIPTS/start.py interface list
python3 SCRIPTS/start.py interface new sunday --from posters   # one of your own; without --from, working controls and no look
python3 SCRIPTS/start.py interface check sunday --shots FOLDER # problems, notes and pictures
python3 SCRIPTS/start.py preview builder --interface sunday --stories many   # one-source, many, wide, mail, papers, posts, none, hard or new
python3 SCRIPTS/start.py preview RUN --interface sunday --theme folio   # the reader's own stories in a throwaway copy of their profile: nothing pressed there is kept
python3 SCRIPTS/start.py interface use one-at-a-time --view VIEW   # an installed view; streams, sections and theme stay
python3 SCRIPTS/start.py preview researcher --interface newspaper --theme folio --mode dark   # fictional stories; without --interface, the live feed
```

### Feed themes

See [the theme guide](skills/compose/references/themes.md) for the design settings and how to share a file.

```sh
python3 SCRIPTS/start.py theme list
python3 SCRIPTS/start.py theme new sunday --from folio
python3 SCRIPTS/start.py theme check FILE
python3 SCRIPTS/start.py preview builder --theme sunday
python3 SCRIPTS/start.py theme use sunday --view VIEW --mode system
python3 SCRIPTS/start.py theme undo --view VIEW                # the choice the last change replaced
python3 SCRIPTS/start.py theme install FILE
```

### The key

```sh
python3 SCRIPTS/start.py key check    # one tiny real call; status missing, refused, no_credit, unreachable, failed or working
python3 SCRIPTS/start.py key add      # only in a reader's own terminal: hidden prompt, saved, tested; `key check` prints a short add-key.py in the config home that starts it
```

### Decision models

See [decision models](skills/tune/references/decision-models.md#choose-a-model).

```sh
python3 SCRIPTS/start.py model list
python3 SCRIPTS/start.py model test MODEL --contract ID --classifier C   # without the two flags: a sample classifier
```

### Contracts, views, runs, sources

```sh
PYTHON SCRIPTS/contract.py list
PYTHON SCRIPTS/contract.py resolve --id morning_attention              # document and digest
PYTHON SCRIPTS/contract.py prepare --id morning_attention --expected-digest DIGEST --input -   # {"reason", "patch"}; --label LIST=LABEL, --view V
PYTHON SCRIPTS/contract.py prepare --id reading --new --input -       # from templates/contract.json
PYTHON SCRIPTS/contract.py apply --proposal ID
PYTHON SCRIPTS/contract.py discard --proposal ID
PYTHON SCRIPTS/contract.py install --kind view --file morning.json    # also run, source, or a hand-edited contract
PYTHON SCRIPTS/contract.py validate --kind contract --file draft.json   # also what installing it would change
PYTHON SCRIPTS/contract.py history --id morning_attention             # revisions; --kind view|run|source: the versions an install replaced
PYTHON SCRIPTS/contract.py undo --id morning_attention --revision 3   # prepares a proposal; --dry-run
PYTHON SCRIPTS/contract.py undo --kind view --id morning              # puts the last replaced version back; --version, --dry-run
PYTHON SCRIPTS/contract.py remove --kind run --id morning              # archived, never deleted
PYTHON SCRIPTS/contract_view.py --id morning_attention
PYTHON SCRIPTS/brief.py contract --id morning_attention --run morning   # for an agent: paths, digest, the prepare command; --run adds 14 days of figures
PYTHON SCRIPTS/brief.py stream --contract morning_attention --list morning_attention.x.agent-search   # labels, the keep rule verdict, wrong items, near misses
PYTHON SCRIPTS/import_following.py --handle YOUR_X_HANDLE
```

A patch is the add/replace/remove subset of JSON Patch. The helper owns `schema`, `id` and `revision`. Every surface a reader can change has the same three steps: see the change before it is made, keep what it replaced, put it back. A contract does it with numbered revisions and proposals; a view, run or source with `validate`, `history` and `undo`; a theme choice with `theme undo`.

## Contributing a preset

A preset is a selection of public source IDs, editorial focus, a ready-made classifier, optional feed ranking settings and suggested connector capabilities. It has no account bindings. The [schema](schemas/preset.schema.json) rejects extra fields. Keep names and focus text free of personal details and secrets. Never distribute installed contracts, credentials, labels or traces.

1. Copy the [Builder](presets/builder/preset.json) into a new directory named after its new ID. Choose public source IDs from [the catalog](presets/catalog.json). Each selected source becomes one stream. The optional feed object uses the existing contract settings.
2. Write a sibling [preview](presets/builder/preview.json) with at least one original fictional story per source. Only source, title and text are used. The preview adds a sample request, timestamps and a temporary profile. It never fetches the stories.
3. Run `python3 scripts/start.py preview YOUR_ID` and check `python3 scripts/start.py draft YOUR_ID`. Run the test suite. For catalog additions verify that the existing RSS reader can fetch the public HTTPS address without authentication.

### Ready-made classifiers

[presets/classifiers.json](presets/classifiers.json) holds the classifiers setup offers, each with a keep rule and what it keeps and drops in plain words. They are starting points until measured. Add `calibration` (`labels`, at least 20; `agreement`; `date`; `version`) only from `calibrate.py` results on labelled items. `version` is `presets.version(classifier, keep)` for the wording that was measured, so any later edit fails the tests until it is measured again. Never commit the labelled items themselves.

Only bundled presets are loaded. Remote imports and exporting private configurations are outside this version.
