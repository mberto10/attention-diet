# Supermemory mirror during a run

Read when `render` returns `mirror` paths. The plugin bundles no Supermemory client: you save the prepared documents with the Supermemory connector.

1. Read the file `render` named. It holds `space` and `documents`, each with `content` and `metadata`.
2. For each document, call the connector's add-memory tool with `containerTag` set to the space and the document's content unchanged (include the metadata where the tool accepts it). Never change the account's active space or fall back to a default.
3. Report how many were saved. If the connector is missing or a save fails, say so in one line; the page and the local memory are unaffected.

Do not search Supermemory to decide what was shown; the local store does that.
