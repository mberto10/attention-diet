# Installation and first run

Attention Diet is a Claude Code plugin. It needs local Python, an OpenRouter key for the decision models, and whatever each source needs: the `treg` CLI for X, your connectors in Claude for Gmail or Parallel, nothing for feeds.

## Install

Inside Claude Code, add this repository as a marketplace and install the plugin from it, then start a new session:

```text
/plugin marketplace add mberto10/attention-diet
/plugin install attention-diet@attention-diet
```

The repository is private: the machine needs git credentials that can read it (`gh auth login`, then `gh auth setup-git`).

To load a local checkout for one session, run `claude --plugin-dir "$PWD"` from the plugin root.

## Prepare

1. Python: follow [runtime setup](../README.md#runtime-setup).
2. Key: `OPENROUTER_API_KEY=…` in `~/.config/attention-diet/.env`, or in the environment the run sees. A scheduled task does not read your shell profile, so the file is the reliable place.
3. Sources: sign in to `treg` for X (`treg login`); add the Gmail or Parallel connectors in Claude for those threads; for X's following list, run `import_following.py --handle YOUR_HANDLE` once.

## First run

1. Ask setup for a first contract, a view and a run. Look at the proposal before it is applied.
2. Ask for a test run: every list is read and judged without memory, and a preview page is written.
3. Ask for a check, or schedule the run skill with the run id. The page lands at the run's `out`.
4. Ask tune for lasting changes.

## Common problems

| Symptom | What to check |
|---|---|
| "OPENROUTER_API_KEY is not set" | The key file or the environment of the session that runs the check. |
| "… not checked: … connector not found" | The connector is added and enabled in Claude; its tool namespace matches the adapter. |
| "The following list of @… is not imported yet" | Run `import_following.py --handle …`. |
| A list is skipped for the budget | Raise the run's `budget`, or lower the list's `max`. |
| Nothing new | Everything found was shown before or held back; the page's Held back section says why. |
