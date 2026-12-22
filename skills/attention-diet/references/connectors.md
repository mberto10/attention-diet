# Connectors

A connector source is read by the agent, because only the agent can call MCP tools. The plugin ships two adapters, and the [setup skill](../../setup/SKILL.md#draft-an-adapter-for-a-connected-service) drafts one for another connected service you ask for: [gmail](../../../sources/gmail.json) and [parallel-web](../../../sources/parallel-web.json).

## Making sure the connector is the one used

1. **Exact tools.** The adapter names `tool_namespace` and `tools`, with `fallback: none`. The task `start` prints names the exact call and arguments. One connector carries another namespace in each host: a UUID where a scheduled task runs, `mcp__claude_ai_Gmail` in Claude Code, or `mcp__gmail` / `functions.mcp__gmail` in Codex. So a tool also counts when it has the same tool name under an MCP namespace that names the connector as a word (`adapters.connector_tool`); the task lists the bare names as `tool_names`.
2. **Pre-flight.** Before reading, the agent confirms those tools are loaded in the session — in Claude Code, `ToolSearch` with `select:<name>` or with the connector's name for this host's namespace; in Codex, inspect the session's registered MCP and connected-app tools directly. Missing tools: `ingest --unavailable "<Connector> connector not found"`, which shows as an alert on the page. No other tool is used instead: not the built-in web search, not treg.
3. **Proof per item.** `ingest` rejects an item without the adapter's proof field (`search_id` for Parallel, `view_url` for Gmail) or with a tool in `via` that is neither pinned nor the connector's own under another namespace. With `account_check`, the proof link's `account_param` (Gmail: `authuser` in `view_url`) must name exactly the source's `account`.
4. **Permissions.** A scheduled task allows exactly these tools, read-only.

The adapter keeps the connector's name next to its namespace, and is the same for every reader. A host that names the connector in the namespace needs nothing. A host with UUID namespaces (a scheduled task in Claude) gives each reader their own, and a new one when a connector is removed and added again: write it to `~/.config/attention-diet/connectors.json` as `{"Gmail": "mcp__<uuid>"}`, one entry per connector, with no trailing `__`. Tasks then name that namespace; the adapter stays untouched.

## Gmail

`search_threads` with the stream's query, view `THREAD_VIEW_SUMMARY`, `pageSize` 50, following `pageToken` up to the stream's `max`. One item per thread, its latest message: `identifier` (the message id), `title` (subject), `author` (sender), `published`, `text` (snippet), `url` and `view_url` exactly as returned. Check the account in the first result before reading subjects or snippets. `get_thread` with `MINIMAL` only when a snippet is cut before the request. Never send, reply, forward, label, archive, mark read, mark spam or trash.

## Parallel

One `web_search` call per stream with the task's `objective` and `search_queries` (Parallel takes at most 5). When several results report the same event, hand over one: the outlet that reported it first or most fully. The pipeline compares headlines with other streams and earlier runs, not within one stream's batch, so without this one story can fill a stream. Each result becomes an item: `identifier` and `url` (the page URL), `title`, `published` (`publish_date`), `text` (the excerpts, joined) and `search_id` from the call. `web_fetch` only when the excerpts do not show what the page argues. The tool has no date filter; the pipeline drops items older than the stream's window. `publish_date` is a bare date: it counts as that whole day.

## Built-in web search (`agent-web`)

The [agent-web](../../../sources/agent-web.json) adapter has `access.type: agent`: no connector, only the host's own read tools (`WebSearch` and `WebFetch` in Claude Code, `web_search` in Codex; a source of this type may name no others). A stream gives either `query` (fixed searches, one call each) or `intent`: what to find, in plain words, and the agent plans its own searches for it, broad first and then following what matters, up to the adapter's `max_searches` (8). Either way the window goes into the search's words, since the search has no date filter, and the classifier, not the agent, decides what is kept. Each result link becomes an item: `identifier` and `url` (the https link as returned), `title`, `author` (the domain), `text` (the search's own words about it) and `published` only when the result or the page states it: when the result does not, open the page and look. Leave out a page without a date and standing guidance (a council's advice page, a glossary) unless the stream asks for reference pages: in a feed they pass for news. When several results report one event, hand over one. `WebFetch` only to read a page's date or what it reports. The proof is the link itself: `ingest` refuses an item without an https `url`, and any tool not in the adapter's `tools`. That proves less than a connector's `search_id`, so prefer a connector or Exa where you have one.

## Writing a connector adapter

Start from a shipped adapter: [gmail](../../../sources/gmail.json) for a query and an account, [parallel-web](../../../sources/parallel-web.json) for fixed arguments. Give it an `id` no other source has; the same `id` as a shipped adapter replaces that one.

| Field | What to write |
|---|---|
| `service`, `content` | The service's name in lowercase. `private_communication` for messages, mail, documents and anything else behind an account; `public_posts` only for public pages. |
| `access` | `type: connector`, the `connector` name as it appears in the namespace (`Slack` for `mcp__claude_ai_Slack`), `tool_namespace` with no trailing `__`, `tools` as bare names, `account_actions: none`, `fallback: none`, `on_failure: skip_list_with_notice`. |
| `reads_by`, `preflight` | `agent`, and which tools to confirm before reading. |
| `window_hours` or `window_days` | How far back a read goes by default. |
| `fetch` | One kind per way of reading, such as `query`. Each has `does` (the call, its paging, what one item is, how to limit it to the window) and `tool`. With `args`, a string may use `{query}`, `{objective}` and `{window_days}`. |
| `proof` | A string field that every result carries and the agent cannot guess, such as the service's own link or ID, with a `pattern` it matches. |
| `item` | `identity` (a stable ID: the same item has it on every read, and a new reply has a new one if it should show again), `author`, and `fields`: `identifier`, `title`, `author`, `published`, `text`, `url` and the proof field. |

Leave `account_check` out unless the proof is a link with a query parameter that names the signed-in account, as `authuser` does in Gmail's: name that parameter as `proof.account_param`. It is the only account check `ingest` can make. Name the account in the stream's query or in `does` instead.

`display` is optional and says how the pages name and picture the items: `name` (the service as a reader names it), `shows` (`repository`, `paper`, `video`, `mail` or `discussion`) and `reach` (`likes` or `upvotes`). Without it an item is named after its stream and shows no picture.

`published` is an ISO time. The pipeline keeps an item without one, so without dates old items are not filtered out: let the query limit the time.

`contract.py validate --kind source --file …` checks the structure and that the tools only read, going by their names. It refuses `send_message` or `get_or_create_label`, but a name cannot prove that a tool only reads, so check the description too. `contract.py install --kind source --file …` runs the same checks and saves it to `~/.config/attention-diet/sources/<id>.json`.
