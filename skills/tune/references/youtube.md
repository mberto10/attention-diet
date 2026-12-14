# YouTube

The [youtube adapter](../../../sources/youtube.json) reads the public feed every channel has, with Python; no account, key or cost. Name channels by handle, channel URL or channel id:

```json
"video": {
  "source": "youtube",
  "lists": {
    "channels": {
      "fetch": { "channels": ["@aiexplained-official", "https://www.youtube.com/@TwoMinutePapers"], "window_days": 2 },
      "classify": "ai-industry",
      "keep": { "threshold": 0.7 }
    }
  }
}
```

A feed needs the channel id (`UC…`). A handle is looked up once on its channel page and remembered in `~/.local/state/attention-diet/sources/youtube/channels.json`; later runs read only the feeds. A handle that does not exist is reported on the page as an alert, and the other channels are still read. The classifier sees the title and the opening of the description; a feed holds a channel's 15 newest videos, Shorts included.
