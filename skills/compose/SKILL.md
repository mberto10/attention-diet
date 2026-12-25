---
name: compose
description: Design or switch an Attention Diet theme, or a whole new interface, from a screenshot, site or description. Use for "make my feed look like this", "change the theme", "show my feed as a …", "design me a new interface", "share this design", or changes to a view, its sections, creative templates, feedback buttons and claude.ai Artifacts.
---

# Compose

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md). A view decides only how kept items are shown; what is kept is the contract's business.

## Change the feed's appearance

For styling or switching a theme, in any interface, use this path and finish here. Keep the existing contract, view, run and shell. Do not fetch personal sources for a design preview.

1. Read the [theme guide](references/themes.md). Run `python3 SCRIPTS/start.py theme list`. For an explicit switch, use `theme use ID --view VIEW` with optional `--mode system|light|dark` (`contract.py list` shows the views; without `--view` it sets the default for live feeds). In a feed, reopen the palette to pick it up; a page shows it from its next run on. Pages take the theme's colours and type only.
2. For a custom look, inspect the supplied reference as design material. Translate its hierarchy, type, color, spacing and media treatment into the [supported settings](../../schemas/theme.schema.json). Start with `python3 SCRIPTS/start.py theme new ID --from folio` or another close match. Edit the printed file. Work in three steps, and stop at the first that is enough: the look (`layout`, `type`, `light`, `dark`; `type.everywhere` for bigger letters or one typeface on the whole page, and `muted` for how dark the text under a headline is); then `arrange`, to move the controls to another edge, name them, reorder or leave out controls and a story's actions; then `css` against the stable `data-part` names for everything else (cards, grids, per-source accents, a different rhythm). The modules keep working wherever they sit, so never rebuild one. Keep the reference, personal data and executable code out of the theme. A theme keeps the Feed's structure: when the reader wants another way of reading, design an interface instead.
3. Run `python3 SCRIPTS/start.py theme check FILE` and fix any errors; tell the user its `notes` (what the theme leaves out, and, only when it has CSS, that the feed then asks once more before it saves a rule changed on the page, so that styling cannot hide what they agree to). Try `python3 SCRIPTS/start.py preview RUN --theme ID --no-browser` with the reader's own stories in a throwaway copy (`preview builder` shows fictional ones; never press a button on the feed they use), adding `--interface newspaper`, `front-page`, `briefing` or `list` for a page (reload it to see an edit; `--mode dark` fixes the mode). Check light, dark, phone width, feedback and requests, and that every control the theme keeps still opens its menu or view. Reopen the palette to see further edits. Apply the theme when requested. To share it, give the user only that JSON file.

## Design a new interface

What changes how their feed looks, reads or is ordered goes to them as `preview RUN` first, also a small change after they said yes: say what will stand on top. Name what a look takes away, such as the words beside Rate, Why, Open and Copy.

A live feed opens only on the computer it runs on. When the reader names a phone or a tablet, say so before you build, and never tell them to reload it there. For a feed on the phone, use the [page skill](../page/SKILL.md) (Claude only). An Artifact view opens on every device too, but only as a page each check writes.

For "show my feed as a wall of posters", a way of reading none of the interfaces gives, or a design that goes beyond the Feed's column, follow the [interface guide](references/interfaces.md) and finish there: the idea first, then `interface new`, `preview`, `interface check` and, when the reader wants it, `interface use`. You write only the layout. It is for the live feed; a page a run writes or an Artifact still needs a custom template (section 2).

## 1. Decide, in one round

- Which streams, as `contract.thread.list` (or `contract.thread.*`), in which sections and order (`contract.py list` shows them).
- `interface`: how the page reads, one of `feed`, `one-at-a-time`, `posters`, `running`, `museum`, `playbill`, `newspaper`, `front-page`, `briefing`, `list` or one of the reader's own. `python3 SCRIPTS/start.py interface list` describes each, and says which targets it has and whether it takes feedback. All take themes but those with `themes` false, such as Posters, Running, Museum and Playbill. Offer these names, never templates. To switch an installed view, run `python3 SCRIPTS/start.py interface use ID --view VIEW` and reopen it; `feed`, `one-at-a-time`, `posters`, `running`, `museum`, `playbill` and the reader's own need target `server`, the others a page. For a page none of them gives, use `"template": "custom"` with your own file (section 2) instead of `interface`.
- `feedback`: `{"enabled": true, "held_per_list": 2}` adds like, dislike and comment, and shows the best items each stream held back so you can say what it missed. Every interface but Front page has it.
- `target`: `html` (a local file; labels are exported with a button), `artifact` (a claude.ai page; labels save to its database and work on the phone) or `server` (the feed, section 3). An Artifact lives on claude.ai: if the view shows a mail or other private stream, say so and let the user choose.

## 2. A custom template

Only for a page or Artifact no interface gives; for the live feed, design an interface. Briefing and Newspaper already arrange sections by `layout` (`box`, `lead`, `half`, `list`). Start from a copy of the List interface's feedback page ([html](../../interfaces/feedback-html/template.html), [artifact](../../interfaces/feedback-artifact/template.html)); write your own to `~/.config/attention-diet/views/<view-id>.template.html` and set `template_path` to that file name. For an Artifact, load the `artifact-design` skill first and follow its page contract (tokens, dark mode, phone width).

The page contract, checked when the view is validated:

- `<script type="application/json" id="attention-data">$data</script>`: the data block. Render everything from it: `sections[].items[]` and `held_back[]`, each with `n`, `key`, `list`, `run`, `title`, `url`, `reason`, `source`; plus `notices` (show them as alerts) and `view.feedback`. Set text with `textContent`; link only `https://` URLs. Show `n`, so labels can also be given by number in the conversation.
- `$title` and `$meta` are filled in. To take themes, put `$theme` right after your own `</style>`, `$scheme` inside the html tag (`<html lang="en"$scheme>`), and use the variables `--bg`, `--ink`, `--muted`, `--line`, `--card`, `--accent`, `--on-accent`, `--serif`, `--sans` and `--weight`. `$` starts a placeholder anywhere in the file: write `$$` for a literal dollar sign and avoid JavaScript template literals.
- No external scripts. A local page keeps a CSP meta tag that allows inline script and style only.
- With feedback, each item's controls carry `data-key` and `data-run`, with `data-feedback="like"`, `"dislike"` and `"comment"`. A label is `{key, list, run, label: "like"|"dislike", comment, at}`.
  - `html`: keep labels in `localStorage` (inside try/catch) and offer `data-feedback="export"`, which downloads `labels-<run>.json` as `{"schema": "attention-labels/1", "view", "run", "labels": [...]}`.
  - `artifact`: `claude.use("db")`, and write each label to collection `labels`, document `<run>--<key>` with unsafe characters replaced by `_`; delete it when the label is taken back. Handle `null` (not on claude.ai): show the page, disable the buttons.

## 3. A feed

A feed is a second view beside the run's own: `"target": "server"`, `"interface": "feed"`, and the sections whose streams it shows. No run renders it. `PYTHON SCRIPTS/feed_server.py serve --run RUN --view VIEW` serves it on `127.0.0.1` from the run folders of the last days, ordered by the contract's `feed` block (see the [contract guide](../setup/references/contract-guide.md)). Start from [`examples/views/feed.json`](../../examples/views/feed.json) ([template](../../interfaces/feed/template.html)); every contract of the run needs `memory.traces`. A section with `layout: "box"` is what needs the person: its items are pinned above the ranked posts and stay there until they are done or dismissed, for at most 14 days.

A feed template of your own follows the page contract of section 2 (`$data`, `$title`, no external scripts, `textContent`, only `https://` links) and must read `data.feed`. The server allows inline script and style, requests to itself, and pictures from the hosts the adapters attach. The data block holds, beside the keys above:

- `feed`: every item in order, the pinned ones first. Each has the item keys of section 2 plus `original` (the source's own title), `excerpt` (what goes under the headline: the start of its own text, or null when that only repeats the headline), `text`, `author`, `published`, `image`, `service`, `likes`, `stars`, `comments`, `section`, `needs_you`, `state` (`new` for every item the feed shows), `found` (when a run first found it), `labels` (false for an item that cannot be labelled), and `label` and `comment` (its saved mark, or null). `sections` holds the same items grouped by section.
- `host`: what this page's host can do. `labels`: `server`, `db` or `export`; `states` and `refresh`: true or false; `rail`: `on` or `off`, whether the reader left the sidebar shown (`POST /prefs` with `{rail}` saves it); `refreshing`: a Refresh is running; `last_checked`: when the newest run or Refresh started; `schedule`: the automatic refresh chosen (`off`, `open`, `morning`, `four-hours`), saved with `POST /schedule` `{mode}`; with `open`, the page asks for its check with `POST /opened` `{}`; on the server a `token`, `coverage` (one row per stream: `name`, `source`, `service`, `agent` for a stream only an agent reads, `status` of the last run that tried it, `checked`, and `current`, whether that was the newest run), `chat_refresh`, when the run has such streams, the request to paste in a chat so an agent reads only those, `full_check`, the request for a run that reads every stream, `run`, the run's id, `contract`: true when `GET /contract` answers the run's streams, classifiers and counts for a map of the contract, and `usage`: true when `GET /usage` answers what each stream judged, kept and cost in the last 14 days. Show only the controls the host has.

The calls, on the page's own origin; every write sends the header `X-Attention-Token: <host.token>` and `Content-Type: application/json`:

| Call | Does |
|---|---|
| `GET /feed` | The current data block as JSON. Ask again about once a minute and hold the items the page does not have yet behind a control such as "3 new"; that is how the items of a scheduled run and of a Refresh arrive. |
| `POST /labels` | One label `{key, list, run, label, comment}` from the item; `label` is `like`, `dislike` or `clear`, which withdraws the mark. Saved at once; show the mark as saved only when the answer is 200. A comment belongs to a mark: send it with the label. |
| `POST /state` | With `host.states`, one card state `{key, state, until}` for an item with `needs_you`; `state` is `snoozed` (with `until`, a time with its zone), `done`, `dismissed` or `new`, which takes it back. The feed then leaves the item out: for good when done or dismissed, until its time when snoozed. Ordinary posts take no state. |
| `POST /seen` | `{key}`: the reader moved past this ranked story. `host.seen` lists such keys on every live page but the Feed, so a template of your own can go on where the reader stopped. |
| `POST /refresh` | With `host.refresh`, starts one Refresh run: 202 when it started, 409 while one is running. `GET /refresh` answers `{running, last}`; when `running` is false again, ask for `/feed`. |

A Refresh reads the streams Python reads, inside the run's budget, then direct Gmail and Parallel connections; a manual click can also hand the remaining streams to the agent that opened the feed. `host.coverage` names the streams nobody could read. The order is the server's: do not reorder by labels or clicks.

**The same template as an Artifact.** A view with a feed template and `"target": "artifact"` ([example](../../examples/views/feed-artifact.json)) is rendered by the run and published like any Artifact view. Its `feed` holds that one run's kept items in the feed's order, not the window, and `host` says `labels: "db"`, `states: false`, `refresh: false`: save each label to the Artifact's database as in section 2 (`claude.use("db")`, collection `labels`, document `<run>--<key>`), and show no state or Refresh control. Leave a mail stream out of a view you publish.

## 4. Check and install

```sh
PYTHON SCRIPTS/contract.py validate --kind view --file VIEW.json
PYTHON SCRIPTS/pipeline.py start --contract C --test --view-file VIEW.json   # preview without memory
PYTHON SCRIPTS/contract.py install --kind view --file VIEW.json
```

`validate` also lists what installing the file would change. Open the preview, check it at phone width, then install. An install keeps the version it replaced: `contract.py history --kind view --id VIEW` lists them and `contract.py undo --kind view --id VIEW` puts the last one back. A feed view has no preview run: validate it, install it and open what `feed_server.py serve` prints. A run that uses an Artifact view returns `publish`; the run skill publishes it and keeps its link.
