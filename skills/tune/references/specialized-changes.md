# Specialized changes

Paths use JSON Pointer; `~1` stands for `/` inside a key. `T` is a source (an entry of `coverage_threads`), `L` a stream (an entry of its `lists`), `C` a classifier.

| The user says | Patch |
|---|---|
| "Show every post from @a" | add `a` to a stream with `fetch.accounts` and `keep: "every_post"`: `{"op": "add", "path": "/coverage_threads/x/lists/people/fetch/accounts/-", "value": "a"}`. No such stream: add one. |
| "Add a search for …" | a new stream `{"fetch": {"query": "…", "max": 30}, "classify": C, "keep": {"top_share": 0.2, "min": 0.5}}` at `/coverage_threads/T/lists/<name>` |
| "Find … on the web, let the agent search" | a stream of the `agent-web` source with an intent instead of queries: `{"fetch": {"intent": "What to find, in plain words.", "window_days": 2, "max": 30}, "classify": C, "keep": {"top": 5, "min": 0.8}}` |
| "Fewer / more from L" | replace `/coverage_threads/T/lists/L/keep/top_share`, `/top`, `/threshold` or `/min` |
| "Always show mail from X" / "X is always relevant" | a sort rule, no model asked: `{"op": "add", "path": "/coverage_threads/T/lists/L/sort/-", "value": {"name": "x", "match": {"from": ["x.com"]}, "then": "keep"}}` (no `sort` yet: add `/coverage_threads/T/lists/L/sort` as a list). Order matters: the first matching rule decides. |
| "Never show mail with … in the subject" | the same with `"match": {"subject": ["…"]}, "then": "drop"` |
| "Leave out …" | add to `/classifiers/C/exclude/-` (only the classifier the user means; ask if several judge that stream). A classifier may judge other streams too: name them, since the exclusion reaches them as well |
| "I care about …" | add `{"id": "...", "focus": "..."}` to `/classifiers/C/interests/-` |
| "Use Gemini for C" / "Which models can I use?" | pick the id from `start.py model list`, check it with `start.py model test MODEL --contract ID --classifier C`, then replace `/classifiers/C/model`. See [decision models](decision-models.md#choose-a-model). |
| "Something surprising from L" | a pooled stream `{"from": ["L"], "pool": "not_kept", "classify": C2, "keep": {"top": 2, "min": 0.6}}`, with its own classifier C2 |
| "Add my newsletters / another source" | a new source at `/coverage_threads/<name>` with `source` and `lists` |
| "Add / rename / remove a stream" | patch `/coverage_threads/T/lists/<name>` (add, remove, or remove+add in the same source to rename); `contract.py prepare` reports `view_sync` updates, selective-view omissions and conflicts, and `apply` updates full views atomically (pass `--approve-conflicts` only after the user approves updating an affected selective view) |
| "Mirror to Supermemory" | add `/memory/mirror` as [Supermemory setup](supermemory-setup.md) describes |

After following new X accounts, run `import_following.py --handle H` again; that is not a contract change.
