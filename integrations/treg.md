# treg

treg is only for sources that are hard to read without a custom adapter, such as X. Python reads them through the `treg` CLI (`treg login` once); treg relays each call to a data vendor and bills your treg balance. The plugin holds no credentials.

The [x-treg adapter](../sources/x-treg.json) has three fetch kinds:

| Fetch kind | Calls | Typical keep rule |
|---|---|---|
| `accounts: [...]` | `treg.x.user.posts`, one per account; replies skipped | `every_post` for people you read in full |
| `following_of: "handle"` | `treg.x.search.posts`, one per group of 15 accounts as `(from:a OR from:b …)` | `top_share` |
| `query: "…"` or `[...]` | `treg.x.search.posts`, one per query; X operators such as `min_faves:` allowed | `top_share` |

- `following_of` reads the list stored by `import_following.py --handle …` (about 50 accounts per billed page). Run it again when you follow new accounts. Accounts another list of the same thread reads by name are left out.
- The window is 24 hours unless the list sets `window_hours` or `window_days`; `since:` is filled in for searches. Older rows are dropped.
- A call that fails or returns no identifiable post is asked once more; both attempts are billed. A call that fails twice is reported; the other calls continue.
- One user-posts call returns about 20 posts; one search returns one page. Further pages are not requested.

Cost is roughly $0.0005 to $0.001 per call. Check X's terms before adding a list.
