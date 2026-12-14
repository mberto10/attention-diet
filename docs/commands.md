# Commands

`PYTHON` is `~/.cache/attention-diet-venv/bin/python`; `SCRIPTS` is the plugin's `scripts` folder. Every command prints JSON; errors go to stderr as `{"error": ...}` with exit status 1.

## A run

```sh
PYTHON SCRIPTS/pipeline.py start --run morning                          # an installed run
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --view morning
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --test   # preview every list, no memory
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --test --only morning_attention.x.off-map
```

`start` reads and judges every Python-read list and prints `dir` (the run folder), `agent_tasks` and per-list status.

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

## Feedback

```sh
PYTHON SCRIPTS/labels.py add --dir DIR --input - <<'JSON'
{"labels": [{"n": 2, "label": "dislike", "comment": "hype"}]}
JSON
PYTHON SCRIPTS/labels.py import --input ~/Downloads/labels-<run>.json
PYTHON SCRIPTS/labels.py show --contract morning_attention
PYTHON SCRIPTS/calibrate.py report --contract morning_attention --list morning_attention.x.agent-search
PYTHON SCRIPTS/calibrate.py rejudge --contract morning_attention --list morning_attention.x.agent-search --file proposed.json
PYTHON SCRIPTS/pipeline.py published --dir DIR --url https://claude.ai/…   # after publishing an Artifact view
PYTHON SCRIPTS/pipeline.py start --contract morning_attention --test --view-file view.json
```

## The feed

```sh
PYTHON SCRIPTS/contract.py install --kind view --file examples/views/feed.json   # a view with target "server"
PYTHON SCRIPTS/feed_server.py serve --run morning --view feed             # prints http://127.0.0.1:<port>/, Ctrl-C stops it
PYTHON SCRIPTS/ranking.py top --run morning --view feed                   # the first 20 items of the feed as text
```

`serve` shows the kept items of the run's last days as one ranked column and saves +, − and comments as they are made. Items that need you carry Snooze, Done and Dismiss; their states are kept in `feed/state.json` in the state home. **Refresh** at the end of the feed starts `pipeline.py refresh --run <run id>`: only the lists Python reads, inside the run's budget, judged and traced, with no page and nothing remembered as shown, so the next scheduled run judges the same items with everything else. A Refresh skips what an earlier Refresh judged (`feed/refreshed/<run-id>.json`). The feed view names the lists and the template (`plugin:feed`, or your own: see the [compose skill](../skills/compose/SKILL.md)); the run keeps its own view, or names the feed view itself: then a run writes no page, and `serve` and `top` can leave out `--view`. Every contract of the run needs `memory.traces`.

## Feed themes

See [the theme guide](themes.md) for the design settings and how to share a file.

```sh
python3 SCRIPTS/start.py theme list
python3 SCRIPTS/start.py theme new sunday --from folio
python3 SCRIPTS/start.py theme check FILE
python3 SCRIPTS/start.py preview builder --theme sunday
python3 SCRIPTS/start.py theme use sunday --mode system
python3 SCRIPTS/start.py theme install FILE
```

## Contracts, views, runs, sources

```sh
PYTHON SCRIPTS/contract.py list
PYTHON SCRIPTS/contract.py resolve --id morning_attention              # document and digest
PYTHON SCRIPTS/contract.py prepare --id morning_attention --expected-digest DIGEST --input -   # {"reason", "patch"}
PYTHON SCRIPTS/contract.py prepare --id reading --new --input -       # from templates/contract.json
PYTHON SCRIPTS/contract.py apply --proposal ID
PYTHON SCRIPTS/contract.py discard --proposal ID
PYTHON SCRIPTS/contract.py install --kind view --file morning.json    # also run, source, or a hand-edited contract
PYTHON SCRIPTS/contract.py validate --kind contract --file draft.json
PYTHON SCRIPTS/contract.py remove --kind run --id morning              # archived, never deleted
PYTHON SCRIPTS/contract_view.py --id morning_attention
PYTHON SCRIPTS/import_following.py --handle YOUR_X_HANDLE
```

A patch is the add/replace/remove subset of JSON Patch. The helper owns `schema`, `id` and `revision`.
