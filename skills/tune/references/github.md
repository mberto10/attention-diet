# GitHub

The [github adapter](../../../sources/github.json) reads repositories with Python through the GitHub CLI. Install `gh` and sign in once with `gh auth login`; the adapter only makes GET requests and never acts on your account.

| Fetch kind | Searches |
|---|---|
| `new_repos` | Repositories created inside the window (`window_days`, default 7), sorted by stars. The value adds qualifiers: `"stars:>50"`, `"language:python topic:agents"`, or `""` for none. Several strings run several searches. |
| `query` | A repository search as written, such as `"topic:mcp stars:>200 pushed:>2026-11-01"`, sorted by stars. |

Forks and archived repositories are skipped, and repositories already shown are dropped before any README is read. For the best unseen candidates, up to the stream's `max`, the README is read and its opening, without badges, images, links and markup, joins the description as the item's text. Stars, language and topics travel as engagement, so the decision model sees them too.

A stream of the three most relevant new repositories:

```json
"github": {
  "source": "github",
  "lists": {
    "new-repos": {
      "fetch": { "new_repos": "stars:>50", "max": 30, "window_days": 7 },
      "classify": "ai-industry",
      "keep": { "top": 3, "min": 0.5 }
    }
  }
}
```

A call that fails for a transient reason (a dropped connection, a timeout, a 5xx) is tried again after a short pause, once by default (`access.retry` in the adapter, up to 2); a 4xx such as a missing README or a rate limit is not. If the search still fails, the stream is shown as not read with the reason.

Search allows 30 requests a minute and README reads count against the 5,000 an hour of a signed-in user; one such stream costs one search and up to `max` README reads.
