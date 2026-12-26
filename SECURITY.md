# Security

Please report a security problem privately: on GitHub, open the **Security** tab of this repository and choose **Report a vulnerability**. Don't open a public issue for it. Say what you did, what happened and which version you use (`version` in `.claude-plugin/plugin.json`). Never include your keys, mail or other private content.

Fixes go into the newest version only.

## What to look at

- The local server (`scripts/feed_server.py`). It listens on 127.0.0.1 only, refuses other host names, and every write needs a token that is new at each start. Reading needs no token, so another program or account on the same computer can read an open feed.
- Text from sources: feeds, mail, search results. It must never run as script in a page or be followed as an instruction.
- Shared themes. Their CSS may load nothing and write no words of its own. An interface, unlike a theme, is code: use only ones you or your agent wrote.
- Keys and sign-ins in `~/.config/attention-diet`.

What leaves your computer is described in [data handling](skills/setup/references/data-handling.md).
