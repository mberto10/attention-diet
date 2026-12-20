# Connectors

A connector source is read by the agent, because only the agent can call MCP tools. The plugin ships two adapters: [gmail](../../../sources/gmail.json) and [parallel-web](../../../sources/parallel-web.json).

## Making sure the connector is the one used

1. **Exact tools.** The adapter names `tool_namespace` and `tools`, with `fallback: none`. The task `start` prints names the exact call and arguments. One connector carries another namespace in each host: a UUID where a scheduled task runs, `mcp__claude_ai_Gmail` in Claude Code, or `mcp__gmail` / `functions.mcp__gmail` in Codex. So a tool also counts when it has the same tool name under an MCP namespace that names the connector as a word (`adapters.connector_tool`); the task lists the bare names as `tool_names`.
2. **Pre-flight.** Before reading, the agent confirms those tools are loaded in the session — in Claude Code, `ToolSearch` with `select:<name>` or with the connector's name for this host's namespace; in Codex, inspect the session's registered MCP and connected-app tools directly. Missing tools: `ingest --unavailable "<Connector> connector not found"`, which shows as an alert on the page. No other tool is used instead: not the built-in web search, not treg.
3. **Proof per item.** `ingest` rejects an item without the adapter's proof field (`search_id` for Parallel, `view_url` for Gmail) or with a tool in `via` that is neither pinned nor the connector's own under another namespace. For Gmail, the `authuser` in `view_url` must name the source's `account`.
4. **Permissions.** A scheduled task allows exactly these tools, read-only.

The adapter keeps the connector's name next to its namespace. When a connector is removed and added again in Claude, its UUID namespace changes. A host that names the connector in the namespace needs nothing; for a host with UUID namespaces, update `tool_namespace` in your own copy of the adapter (`~/.config/attention-diet/sources/<id>.json`).

## Gmail

`search_threads` with the stream's query, view `THREAD_VIEW_SUMMARY`, `pageSize` 50, following `pageToken` up to the stream's `max`. One item per thread, its latest message: `identifier` (the message id), `title` (subject), `author` (sender), `published`, `text` (snippet), `url` and `view_url` exactly as returned. Check the account in the first result before reading subjects or snippets. `get_thread` with `MINIMAL` only when a snippet is cut before the request. Never send, reply, forward, label, archive, mark read, mark spam or trash.

## Parallel

One `web_search` call per stream with the task's `objective` and `search_queries` (Parallel takes at most 5). When several results report the same event, hand over one: the outlet that reported it first or most fully. The pipeline cannot tell two outlets' pages about one story apart, so without this one story can fill a stream. Each result becomes an item: `identifier` and `url` (the page URL), `title`, `published` (`publish_date`), `text` (the excerpts, joined) and `search_id` from the call. `web_fetch` only when the excerpts do not show what the page argues. The tool has no date filter; the pipeline drops items older than the stream's window. `publish_date` is a bare date: it counts as that whole day.

## Writing a connector adapter

Copy one of the shipped adapters to `~/.config/attention-diet/sources/<id>.json` and change `access` (connector name, namespace, tools), `fetch` (one kind per way of reading, with `does` and the tool and arguments), `proof` (a field every result carries, with a pattern) and `item` (the fields the agent hands over). Validate it with `contract.py validate --kind source --file …`.
