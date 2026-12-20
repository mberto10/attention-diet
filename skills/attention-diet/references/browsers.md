# Browser integrations

A browser source is read by the agent in an isolated browser, as a last resort when a service has no feed, connector or treg route. Write it as your own adapter (`~/.config/attention-diet/sources/<id>.json`) with `access.type: browser`, `access.provider` naming one browser below, `fallback: none`, and a `fetch` kind whose `does` describes the pages to read. The stream's task then tells the agent what to read and how many items at most; the items go back through `pipeline.py ingest`.

| `access.provider` | Guide | Needs |
|---|---|---|
| `claude_browser` | [Claude Browser](browser-claude.md) | Claude Code with the desktop Browser pane tools (Claude Code only) |
| `agent_browser` | [agent-browser](browser-agent-browser.md) | The local CLI, a browser runtime and a visible window for sign-in (works in both Claude Code and Codex) |

Rules every browser shares: a task-owned tab in a dedicated environment, sign-in by the user only, read-only interaction (no replies, reactions, follows or settings), bounded reading with the [extraction helper](browser-extraction.md), and cleanup of the tabs the task opened. If the browser's tools are missing, report the stream as unavailable; never switch to another browser or to the user's everyday browser. Check a service's terms before adding it: most feed platforms prohibit automated access.
