<h1 align="center">Attention Diet</h1>

<p align="center">
  <b>Your attention, on your terms.</b><br>
  Your own rules between you and the sources that pull on you.<br>
  A plugin for Claude Code and Codex.
</p>

<p align="center">
  <a href="#install-in-claude-code">Install</a> ·
  <a href="#try-it-with-sample-stories">Try the sample</a> ·
  <a href="docs/guide.md">Guide</a> ·
  <a href="skills/setup/references/data-handling.md">What leaves your computer</a>
</p>

https://github.com/user-attachments/assets/be5c2722-f425-40c6-8d0f-68b3db2170c3

<p align="center"><i>The film: 95 seconds, with sound. Its stories, scores and ratings are fictional.</i></p>

## How it works

Most feeds decide for you, from what you click. Here you decide first, in an **attention contract**: which sources to read, what to keep and what to leave out.

```mermaid
flowchart LR
  subgraph sources["Sources (read-only)"]
    S1["RSS, YouTube, GitHub,<br/>arXiv, HF Papers, Exa"]
    S2["Gmail, Parallel, X,<br/>Reddit, Web search"]
  end

  subgraph local["On your computer"]
    C["<b>Attention contract</b><br/>sources · rules · keep cut"]
    P["<b>Pipeline</b><br/>fetch → drop seen →<br/>hold repeats → keep"]
    M["<b>Memory &amp; traces</b><br/>shown items · ratings"]
    F["<b>Your feed</b><br/>10 interfaces · 8 themes<br/>Why · Rate · Undo"]
  end

  DM["<b>Decision model</b><br/>via OpenRouter<br/>scores each story"]
  YOU["<b>You + Agent</b><br/>Claude Code / Codex"]

  S1 --> P
  S2 --> P
  C --> P
  M <--> P
  P <-->|"story text + your words"| DM
  P --> F
  F -.->|"ratings saved locally<br/>(clicks never used)"| M
  M -.->|"only when you ask"| YOU
  YOU -->|"propose → preview → approve"| C
```

1. **Add what you want to follow.** News sites, blogs, podcasts, YouTube channels, GitHub and research papers. With a connection of yours also Gmail, web search, X and Reddit.
2. **Say what you want to see,** in your own words: "messages where someone needs my decision", "advances in space science", "no product launches". Your agent turns that into the contract.
3. **A decision model checks every story** against your words. What fits reaches your feed. Everything else stays out.
4. **Read to the end.** The feed ends, stories you were shown don't come back in later runs, and **Why** gives the reason a story is there.

### What an attention contract looks like

Your contract is a plain JSON file on your computer (`~/.config/attention-diet/contracts/<id>.json`). You never have to write it by hand — your agent creates and edits it through previews you approve — and you can read or undo any revision at any time.

```jsonc
{
  "id": "morning_attention",
  "classifiers": {
    "needs-me": {
      "model": "typesafe/jev-1.16",           // decision model via OpenRouter
      "interests": [                          // what deserves your attention
        { "id": "reply", "focus": "A person wrote to me and expects an answer or decision." }
      ],
      "exclude": [                            // what to leave out
        "Newsletters, promotions, and receipts that ask nothing of me."
      ]
    }
  },
  "coverage_threads": {                       // your sources (read-only)
    "email": {
      "source": "gmail",
      "lists": {                              // one or more streams per source
        "inbox": {
          "fetch": { "query": "in:inbox newer_than:2d", "max": 100 },
          "classify": "needs-me",             // scored against your words above
          "keep": { "threshold": 0.7 }        // keep cut: threshold, top N, top share, or every_post
        }
      }
    }
  }
}
```

Each stream runs the same pipeline: **fetch** unseen items → **drop** anything already shown in memory → **score** each item against your classifier → **keep** only what clears the cut, with the score and reason attached to **Why**. See a [full example contract](examples/contracts/morning_attention.json) or the [contract guide](skills/setup/references/contract-guide.md).

![A feed of sample stories, with the reason under the first one opened](docs/images/feed.png)

## You stay in charge

- **You approve every change.** Clicks are never used. Your ratings teach the contract only when you ask: your agent proposes a better rule, shows what would appear or go, and applies it once you agree.
- **You can see and undo it.** The **Attention Contract** view shows what each source brought in and how much was left out. Try a change there on your recent stories before you save it, and undo it later if you like.
- **It only reads.** Nothing is sent, replied to, archived, marked read, liked or followed.
- **Your files stay yours.** Contract, ratings and history are plain files on your computer. To be checked, a story's text goes to the decision model through OpenRouter. [What leaves your computer](skills/setup/references/data-handling.md) lists it all.

## Install in Claude Code

You need macOS or Linux, Python 3.9 or later and an [OpenRouter key](docs/guide.md#the-key-for-filtering) with a little credit. Setup helps you add the key.

```text
/plugin marketplace add mberto10/attention-diet
/plugin install attention-diet@attention-diet
```

Start a new session and run `/attention-diet:setup`. It asks **what deserves your attention**, finds sites about it and tries them. You see today's stories as your feed would show them, and what it would leave out, before you approve. No account is read before that.

## Install in Codex

```sh
codex plugin marketplace add mberto10/attention-diet
codex plugin add attention-diet@attention-diet
```

Start a new session and run `$attention-diet:setup`. The requirements are the same. Codex support is experimental, and its sandbox asks for [a few permissions](docs/guide.md#codex).

## Try it with sample stories

No key, account or model call, and nothing is installed:

```sh
git clone https://github.com/mberto10/attention-diet.git
cd attention-diet
python3 scripts/start.py preview builder
```

A feed of fictional stories opens in your browser. Try **Why**, rate a story, or open **Needs you**. Ctrl-C stops it and deletes its temporary profile. `generalist` and `researcher` are the other two samples.

## Good to know

- **Cost.** Filtering a thousand stories costs a few cents on your OpenRouter key.
- **Your Claude or Codex allowance.** Setup, checks in a chat and changes use it. In our tests one long session (setup, two checks, a rule change, a theme and an interface) used $2.60 to $5.00 of Claude at API list prices. **Refresh** in the feed uses none, unless you let it hand searches to your agent.
- **Where you read.** On this computer, while the session that opened the feed runs. It does not reach your phone. "Open my feed" brings it back at the same address.
- **Windows.** Install and run it inside [WSL](https://learn.microsoft.com/windows/wsl/install).
- **Still experimental.** Codex, the direct Gmail connection, watch streams, calibration and interfaces of your own. They work in our tests but have had little use outside them.
- **What it doesn't do.** Mute the original apps or their notifications. It gives you a place to read by your own rules.

## Read it your way

The same stories, in the form you like. Pick one of ten interfaces, change the look with a theme, or describe your own. The stories here are made up.

<table>
  <tr>
    <td width="50%"><img src="docs/images/posters.jpg" alt="Posters: a wall of large coloured headlines with drawn patterns"><br><b>Posters</b>, a wall where each story gets its own drawing</td>
    <td width="50%"><img src="docs/images/museum.jpg" alt="Museum: a hall with a request on a stand and a framed picture in the next room"><br><b>Museum</b>, a room for each source, to walk through</td>
  </tr>
  <tr>
    <td><img src="docs/images/playbill.jpg" alt="Playbill: a printed sheet with headlines in different sizes"><br><b>Playbill</b>, one printed sheet, the best match largest</td>
    <td><img src="docs/images/newspaper.jpg" alt="Newspaper: a masthead, a lead story and columns"><br><b>Newspaper</b>, an edition with a lead story and sections</td>
  </tr>
</table>

The feed itself comes in eight looks. **Gallery**, **Swiss**, **Cut-out** and **Aurora** are the ones in the film.

> Make my feed feel like this magazine. Use a warm background and serif headlines. Show me a sample before switching.

[All interfaces and themes](docs/guide.md#make-it-look-like-yours)

## Then just ask

| Say to your agent | What happens |
|---|---|
| "Open my feed", "Refresh my feed" | It brings your feed back, or reads your sources again |
| "Fewer following posts", "Show every post from @someone" | You see which stories would appear or go, then agree or not |
| "What am I missing?", "Add padel highlight videos" | It looks further, shows real examples, and adds what you pick |
| "Tune it from my ratings" | It measures a filter against your ratings and proposes a better rule |
| "What does my contract check?" | It explains your contract in plain words |

## Learn more

- [Guide](docs/guide.md): your own sources and rules, the key, refresh and schedules, looks, updates and uninstalling.
- [Reference](docs/reference.md): the parts of a contract, every kind of source and the settings.
- [Data handling](skills/setup/references/data-handling.md): what is stored, and what leaves your computer.
- [How well it works](evals/strangers/README.md): five rounds of setup tests with AI testers, including what still fails.

## Help and contributing

Questions and bugs: [open an issue](https://github.com/mberto10/attention-diet/issues), without mail, keys or anything else private. Security problems: [SECURITY.md](SECURITY.md). Changes: [CONTRIBUTING.md](CONTRIBUTING.md) and the [map of the code](CLAUDE.md).

The code is under the [MIT licence](LICENSE). The bundled fonts are under the SIL Open Font License, with their licence files beside them.
