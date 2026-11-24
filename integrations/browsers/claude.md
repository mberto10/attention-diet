# Claude Browser integration

Read when a browser adapter names `provider: claude_browser`.

The isolated browser is the desktop app's built-in Browser pane, with tools named `mcp__Claude_Browser__*`. It is separate from the user's Chrome and keeps its own sign-in. Verify those tools exist before touching a source. The Claude in Chrome extension and computer use drive the user's everyday browser and desktop; they do not satisfy this access mode. If only those are available, report the list as unavailable.

Open the first page with `preview_start` and its `url`, and keep the returned tab id for that service. If a login is required, ask the user to sign in inside the Browser pane and wait. A declined site permission makes the list unavailable.

`get_page_text` and `read_page` return the whole page; use them for single items and account checks. For lists longer than the task's `max`, run the [bounded extraction helper](../../skills/attention-diet/references/browser-extraction.md) with `mcp__Claude_Browser__javascript_tool`. Click only to navigate or expand content. When done, close the tabs this task opened with `tabs_close`; leave the pane's sign-in alone.
