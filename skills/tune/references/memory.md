# Memory

Memory makes an item appear once. Each contract keeps a local store, `shown.json` in its `memory.directory`: one row per shown item, keyed by its stable identity (an X post's status id, a feed entry's id, a mail's latest message id, a page's URL). `start` skips items in it; `render` adds what the page showed. Nothing else is learned.

A second check goes by headline: a story under another link whose headline matches one shown in the last 14 days, or one kept by another stream of the same run, is held as “Shown before”, without a model call. An “Update:” or “Correction:” always counts as new, and mail is never compared this way.

```json
"memory": {"directory": "~/.local/state/attention-diet/morning_attention"}
```

## Optional: a Supermemory mirror

```json
"memory": {"directory": "~/.local/state/attention-diet/morning_attention",
           "mirror": {"provider": "supermemory", "space": "attention-diet"}}
```

With a mirror, `render` also writes `mirror-<contract>.json` in the run folder: one short document per shown item (its line, title and link, with the contract, stream and reason as metadata). The agent saves each with its Supermemory tools; see [Supermemory](../../attention-diet/references/supermemory.md). The local store stays the only source for "already shown", so a missing or failed mirror never changes what a run shows. [Setup](supermemory-setup.md) covers connecting Supermemory.
