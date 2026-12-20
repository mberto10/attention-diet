# treg

treg is only for sources that are hard to read without a custom adapter, such as X. Python reads them through the `treg` CLI (`treg login` once); treg relays each call to a data vendor and bills your treg balance. The plugin holds no credentials.

The [x-treg adapter](../../../sources/x-treg.json) has three fetch kinds:

| Fetch kind | Calls | Typical keep rule |
|---|---|---|
| `accounts: [...]` | `treg.x.user.posts`, one per account; replies skipped | `every_post` for people you read in full |
| `following_of: "handle"` | `treg.x.search.posts`, one per group of 15 accounts as `(from:a OR from:b …)` | `top_share` |
| `query: "…"` or `[...]` | `treg.x.search.posts`, one per query; X operators such as `min_faves:` allowed | `top_share` |

- `following_of` reads the list stored by `import_following.py --handle …` (about 50 accounts per billed page). Run it again when you follow new accounts. Accounts another stream of the same source reads by name are left out.
- The window is 24 hours unless the stream sets `window_hours` or `window_days`; `since:` is filled in for searches. Older rows are dropped.
- A call that fails or returns no identifiable post is asked once more; both attempts are billed. A call that fails twice is reported; the other calls continue.
- One user-posts call returns about 20 posts; one search returns one page. Further pages are not requested.

Cost is roughly $0.0005 to $0.001 per call. Check X's terms before adding a stream.

## Reddit

Reddit refuses anonymous reads of its feeds and JSON, so the [reddit-treg adapter](../../../sources/reddit-treg.json) reads subreddits through treg's ScrapeCreators endpoint (`scrapecreators.reddit.subreddit.posts`, about $0.002 a call, one call per subreddit):

```json
"reddit": {
  "source": "reddit-treg",
  "lists": {
    "subreddits": {
      "fetch": { "subreddits": ["r/LocalLLaMA", "ClaudeAI"] },
      "classify": "ai-industry",
      "keep": { "top": 5 }
    }
  }
}
```

It asks for each subreddit's top posts of the day, or of the week or month when the stream's window is longer than two or seven days. The classifier sees the title, then the post's text; score and comment count go along as engagement.
