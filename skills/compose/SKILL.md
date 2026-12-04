---
name: compose
description: Build or change how an attention run is shown — a view's sections, its template, a creative page of your own, and whether it has like, dislike and comment buttons (feedback) as a local HTML page or a claude.ai Artifact. Use for "make the morning page look like …", "add feedback buttons", "show only X and the web", "publish it as an artifact".
---

# Compose

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md). A view decides only how kept items are shown; what is kept is the contract's business.

## 1. Decide, in one round

- Which lists, as `contract.thread.list` (or `contract.thread.*`), in which sections and order (`contract.py list` shows them).
- Template: `needs-you` or `front-page` (built in), or `custom` for a page of your own.
- `feedback`: `{"enabled": true, "held_per_list": 2}` adds like, dislike and comment, and shows the best items each list held back so you can say what it missed. Needs a custom template.
- `target`: `html` (a local file; labels are exported with a button) or `artifact` (a claude.ai page; labels save to its database and work on the phone). An Artifact lives on claude.ai: if the view shows a mail or other private list, say so and let the user choose.

## 2. A custom template

Start from `plugin:feedback-html`, `plugin:feedback-artifact` `plugin:morning-paper` or `plugin:newspaper` (sections take `layout`: `box`, `lead`, `half`, `list`) ([html](../../interfaces/feedback-html/template.html), [artifact](../../interfaces/feedback-artifact/template.html)); they work as they are. For a creative page, write your own to `~/.config/attention-diet/views/<view-id>.template.html` and set `template_path` to that file name. For an Artifact, load the `artifact-design` skill first and follow its page contract (tokens, dark mode, phone width).

The page contract, checked when the view is validated:

- `<script type="application/json" id="attention-data">$data</script>`: the data block. Render everything from it: `sections[].items[]` and `held_back[]`, each with `n`, `key`, `list`, `run`, `title`, `url`, `reason`, `source`; plus `notices` (show them as alerts) and `view.feedback`. Set text with `textContent`; link only `https://` URLs. Show `n`, so labels can also be given by number in the conversation.
- `$title` and `$meta` are filled in. `$` starts a placeholder anywhere in the file: write `$$` for a literal dollar sign and avoid JavaScript template literals.
- No external scripts. A local page keeps a CSP meta tag that allows inline script and style only.
- With feedback, each item's controls carry `data-key` and `data-run`, with `data-feedback="like"`, `"dislike"` and `"comment"`. A label is `{key, list, run, label: "like"|"dislike", comment, at}`.
  - `html`: keep labels in `localStorage` (inside try/catch) and offer `data-feedback="export"`, which downloads `labels-<run>.json` as `{"schema": "attention-labels/1", "view", "run", "labels": [...]}`.
  - `artifact`: `claude.use("db")`, and write each label to collection `labels`, document `<run>--<key>` with unsafe characters replaced by `_`; delete it when the label is taken back. Handle `null` (not on claude.ai): show the page, disable the buttons.

## 3. Check and install

```sh
PYTHON SCRIPTS/contract.py validate --kind view --file VIEW.json
PYTHON SCRIPTS/pipeline.py start --contract C --test --view-file VIEW.json   # preview without memory
PYTHON SCRIPTS/contract.py install --kind view --file VIEW.json
```

Open the preview, check it at phone width, then install. A run that uses an Artifact view returns `publish`; the run skill publishes it and keeps its link.
