# Bounded browser extraction

Ordinary browser observations need no helper when they bound what is read. On a list longer than the task's `max`, use [browser_extract.js](../../../scripts/browser_extract.js) or an equivalent read that stops before extracting excess text; reading all cards and slicing the output is not bounded extraction. It uses no network or hidden state.

In the Claude Browser pane, send the helper's source followed by the call to `mcp__Claude_Browser__javascript_tool` and keep the returned JSON:

```javascript
observation = attentionDietExtract({window: {limit: MAX, deadline_ms: Date.now() + 60000, ticket: 'list', seen_identifiers: []},
                                    recipe, previous: observation});
```

Ground the `recipe` selectors in the observed DOM: the card, its `identifier`, and a `basis` with `sender` and `text` selectors (or `incoming_id`). The result holds at most `limit` cards with their identifiers and text; scroll and call again with `previous` to continue. Map each card into an item with the adapter's `item` fields and hand the items to `pipeline.py ingest`. Clear retained source text when done.
