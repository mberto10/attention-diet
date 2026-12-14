# Supermemory setup

Used by the `setup` and `tune` skills, not during a run. See [memory](memory.md) for what is mirrored and the [run procedure](../../attention-diet/references/supermemory.md) for saving.

## Required operations

Discover tool names in the exact provider namespace first, then inspect only these definitions. Do not print a cross-provider tool catalog. A connector that offers only semantic recall is insufficient.

| Operation | Tool |
|---|---|
| Resolve an accessible space | `list_spaces` |
| Save an exact artifact | `add_memory` with `action: "save"` |

Map equivalent tools only when their documented capabilities match. A successful connection alone does not show that records can be stored and retrieved. Where account inspection is available, use it to confirm identity and write access.

## Configure the cont## Configure the contract

Resolve the user's chosen space with `list_spaces` and store its returned key, not its display name, as the mirror of the contract's memory:

```json
"memory": {"directory": "~/.local/state/attention-diet/<contract-id>",
           "mirror": {"provider": "supermemory", "space": "<returned-space-key>"}}
```

Keep the local `directory`: it stays the only source for what was already shown. Install the change as a normal revision through tune. Use a space the user selected; never invent a key or assume the connector can create one.

l

Test a save and retrieve round trip with a clearly labelled synthetic record under its own contract ID and account key, outside real briefing history. Do not upload source content to test access.

`add_memory(action: "forget")` does not reliably delete an original document: it can match extracted memories while the stored artifact remains. Remove or correct a record through a documented document-management operation or the service's own interface, and verify against the document listing. If no such operation exists, tell the user which artifact remains. Never widen a forget request to unrelated memories.
