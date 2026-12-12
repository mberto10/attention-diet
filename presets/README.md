# Contributing a preset

A preset is a selection of public source IDs, editorial focus, optional feed ranking settings and suggested connector capabilities. It has no account bindings. The [schema](../schemas/preset.schema.json) rejects extra fields. Keep names and focus text free of personal details and secrets. Never distribute installed contracts, credentials, labels or traces.

1. Copy the [Builder](builder/preset.json) into a new directory named after its new ID. Choose public source IDs from [the catalog](catalog.json). Each selected source becomes one list. The optional feed object uses the existing contract settings.
2. Write a sibling [preview](builder/preview.json) with at least one original fictional story per source. Only source, title and text are used. The preview adds a sample request, timestamps and a temporary profile. It never fetches the stories.
3. Run `python3 scripts/start.py preview YOUR_ID` and check `python3 scripts/start.py draft YOUR_ID`. Run the test suite. For catalog additions verify that the existing RSS reader can fetch the public HTTPS address without authentication.

Only bundled presets are loaded. Remote imports and exporting private configurations are outside this version.
