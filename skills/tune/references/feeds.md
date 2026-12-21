# Feeds

The [feed adapter](../../../sources/feed.json) reads RSS 2.0, RSS 1.0 and Atom with Python: `fetch: {"url": "https://…"}` or a list of URLs. Only plain https; redirects away from https are refused; documents over 5 MB, DOCTYPEs and entity declarations are refused. No cookies or credentials; the user agent names the plugin.

Entries keep the feed's order. An entry needs an id or a link to be read; others are counted and skipped. A stream may set `window_hours` or `window_days` to drop older entries; without one, every entry not shown before counts. Text is reduced to visible text and clipped at 1000 characters.

The feeds of one stream take turns up to its `max`, the newest first within each turn, so a busy feed cannot crowd out the others.

A homepage is not a feed. `python3 SCRIPTS/start.py import https://example.com` finds the feed a site names, or one at a usual path such as `/feed`, and prints its address without adding it to anything.

Most writers, podcasts, YouTube channels (`https://www.youtube.com/feeds/videos.xml?channel_id=…`), GitHub releases (`https://github.com/OWNER/REPO/releases.atom`) and many newsletters publish feeds.
