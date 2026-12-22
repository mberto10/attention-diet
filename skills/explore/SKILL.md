---
name: explore
description: Expand an attention contract with a new stream — from a request that already says what to find ("add padel highlight videos from the best tournaments": drafted, tried and offered with one question), or from what the user is curious about, with real examples to pick from. Use for "add … to my feed", "I want to see …", "explore new angles for my feed", "what am I missing", "find new searches for my feed", "I'm curious about … lately", "show me some examples first". For a change to an existing stream, a named account or search, and for tightening or dropping a stream, use tune.
---

# Explore

`PYTHON` and `SCRIPTS` as in the [run skill](../attention-diet/SKILL.md). Patches are written as in [tune's recipes](../tune/references/specialized-changes.md); the source guides next to them say what each source can fetch.

Explore widens the contract in one conversation: the user names an interest, picks from real examples, and agrees to the stream that finds more like them. When the request already says what to find, the [quick path](#quick-path) goes straight to a tried stream and one question. Nothing changes before they agree.

- Ask with `AskUserQuestion`. Without that tool (Codex, for example), ask the same question in chat with the options as a short list, and wait.
- Its dialog may hide what you wrote before it. Put what the user needs for the answer into the question and its options, links included. Never write "in the list above".
- Every step needs the user's answer. In a scheduled or unattended run, stop and say so; never answer for them.

## Quick path

Take it when the request already says what to find: a subject and the kind of item, enough to search for. "Padel highlight videos from the best tournaments", "new releases of DuckDB", "papers on sparse autoencoders" qualify; "something about sports" or "what am I missing" does not. Without the quick path, start at step 1. Use the quick path when the user asks for examples first only if they also say what to find, and then start at step 3.

1. **Profile.** Run step 1. If a stream already reads the right place, plan to widen it, as step 5 says.
2. **Where it appears.** Pick the source that publishes these items, preferring one Python reads (see step 5). When the source reads named places (YouTube channels, feeds, accounts, repositories), find them with the session's web search, from the topic alone: the official channel of a tour or league, the project's own release feed. Open each one to confirm that it exists and posted recently. Take three to five at most. When no named place covers the request, use a search: Exa with `query`, or `agent-web` with an `intent` (it needs an agent at every run: say so).
3. **Draft and try.** Write the stream with its own classifier. Its one interest is the user's request in their words. It has no exclusions they did not name, and its keep rule is strict (`{"top": 5, "min": 0.7}`, or `threshold` for a stream that reads only a few channels). Run the trial and adjust it as step 5 says. If two adjustments still keep nothing that fits, say so and continue at step 3 with examples.
4. **One question.** Prepare the proposal as step 6 says. Then ask one `AskUserQuestion` with what the stream reads (the channels or search, by name), the two or three best items the trial kept as linked titles, how many a week to expect and the cost, from the trial. Options: **Add it**, **Adjust** (the user says what in their own words: adjust, try again and ask once more), **Show examples first** (discard, then step 3), **Don't add** (discard). Apply only on **Add it**.

The quick path skips steps 2 to 4, not the trial or the approval.

## 1. Read the profile

`PYTHON SCRIPTS/contract.py list` when the run is not named; ask only if several fit.

```sh
PYTHON SCRIPTS/explore.py context --run RUN
```

It returns the run's `lists` (what each stream fetches and keeps), the `classifiers`' interests and exclusions, `usage` per stream for the last 14 days, and the user's newest `marks` with their comments. Comments say the most: they tell why something landed. Never use clicks, opens or reading time: they are not recorded and not evidence.

## 2. Ask what they are curious about

Skip this when they already said it. Otherwise ask one question, "What are you curious about lately?", with three or four options and several answers allowed. The user can always type a few words of their own.

The options are your guesses from the profile, there to help them put an interest into words. Each is a concrete topic, and its description says what in the profile led to it. Include one or two that go beyond it: the same question in another field, or the people behind a thing they follow. Leave out what a stream already covers and what the contract excludes.

## 3. Find examples

Find six to eight real, recent items that read the interest in clearly different ways: practice and theory, makers and critics, a paper, a repository, a personal post. They are there to find out what the user means, so eight of one kind teach nothing.

Use the web search of this session. Without one, try two or three draft streams as in step 5 and take examples from what they kept. Put only the topic into a search, never personal details from the contract, marks or mail. Open what you are unsure of: every example needs a working link and a title and summary taken from the page. Never invent one. If you find fewer good ones, show fewer. When the good ones are all older than a stream can look back (60 days for a web search), such as how-to pieces, say that now, give the links to read, and do not ask them to pick examples for a stream that would stay empty.

## 4. Let them pick

List the examples in chat with their links. Then ask in one `AskUserQuestion` call which they would want in their feed: at most four options per question, several answers allowed, split over two questions. Each option is the title, with the source and one line on what it is about as its description.

Read the picks for what they share: subject, depth, kind of author, kind of source. What they passed over counts as well. If the picks do not settle it, ask one short question about the difference you cannot place. If they picked nothing, ask what was off and search once more; if that fails too, stop and leave the contract as it is.

## 5. Draft the stream and try it

Say in one sentence what you understood. Then make the smallest change that would find more of it:

- **Widen a stream** when one already reads the right place: another search term, account or interest.
- **Add a stream** otherwise. Prefer a source Python reads (RSS, GitHub, YouTube, arXiv, Hugging Face papers, Reddit, Exa), with a small `fetch.max` and a strict `keep`. A stream read through a connector needs that connector at every run: say so.

A changed classifier interest affects every stream that uses the classifier. Give the new stream its own classifier when the interest is not meant for the others.

```sh
PYTHON SCRIPTS/explore.py trial --run RUN --input - <<'JSON'
{"contract": "C", "list": "C.thread.new-list",
 "patch": [{"op": "add", "path": "/coverage_threads/thread/lists/new-list", "value": {"fetch": {...}, "classify": "...", "keep": {...}}}]}
JSON
```

The trial reads that one stream as the patch would leave it, as a test run inside the run's budget: nothing is installed, remembered or shown in the feed. It returns `lists` (looked at, kept), `kept` (title, text, url, reason) and `charged_usd`. With `agent_tasks`, read the stream as the run skill's step 2 says, hand the items to `pipeline.py ingest --dir DIR --list LIST`, and read `pipeline.py kept --dir DIR`.

Compare what it kept with the picks. When it kept noise or nothing, adjust the query or the keep rule and try again, twice at most. If it still does not find what they picked, say so and do not offer it.

## 6. Agree and apply

Prepare the patch that was tried, with the contract's `digest` from step 1:

```sh
PYTHON SCRIPTS/contract.py prepare --id C --expected-digest DIGEST --label C.thread.new-list=LABEL --input - <<'JSON'
{"reason": "<what the user is curious about, in their words>", "patch": [ ... ]}
JSON
```

`--label` names the added stream's section in the feed; leave it out when you widened a stream. If `view_sync.omissions` names the view the user reads, the stream would be read but not seen there: discard the proposal and prepare again with `--view V` for each view that should change, the ones under `updates` included.

Ask for approval with what the stream will read, every item the trial kept (by title; past ten, the first ten and the number), how many a week to expect and what it costs, as far as the trial supports it. Say what the trials cost together. On yes run `contract.py apply --proposal P`, otherwise `contract.py discard --proposal P`. Then run `python3 SCRIPTS/start.py refresh RUN` so its first stories, and what else the change affects, show now; a stream the agent reads needs `start --agent` as in the run skill. Hand over only finds that keep to what the user ruled out anywhere in the contract. When it brings stories the trial had not shown, name them and say so.

If usage shows a stream that keeps little or is mostly marked down, mention it in one line and offer [tune](../tune/SKILL.md): the feed is finite.
