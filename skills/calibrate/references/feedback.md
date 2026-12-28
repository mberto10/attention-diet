# Feedback and calibration

Tuning by feel works until a stream has a few hundred items a week. Then it helps to know which decisions you disagreed with. Four pieces make that possible; each is optional.

```
traces (memory.traces) → a page with feedback (compose) → your labels (label) → calibrate: measure, test, propose
```

## Traces

`"memory": {"directory": "…", "traces": true}` makes every run append one trace per judged item to `<memory dir>/traces/traces.jsonl`: run, stream, key, the item's text and link, the contract revision, the classifier version (its full definition is stored once in `classifiers.json`), the model, every question's answer, the scores, kept or not, and the reason. Traces are never rewritten, so an old decision can always be compared with a new wording. Item text, mail snippets included, is stored locally; that is why traces are off in a contract written by hand. Every feed that setup creates turns them on, because marks need them.

## A page with feedback

A view with `"feedback": {"enabled": true, "held_per_list": 2}` and any interface but Front page shows like, dislike and comment on every item, and adds the best items each stream held back, so a label can also say "you missed this". On a page these interfaces work as they are (the feed saves marks by itself):

| `interface` | `target` | Labels |
|---|---|---|
| `list` | `html` | Kept in the browser; the Export button downloads `labels-<run>.json` |
| `list` | `artifact` | Saved in the Artifact's database on claude.ai; works on the phone |
| `briefing` | `html` | A salmon morning paper; kept in the browser, exported like the list |
| `newspaper` | `html` | A digital newspaper edition; kept in the browser, exported like the list |

The briefing reads each section's `layout`: `box` (a tinted box at the top, for what needs you, with the sort rule or interest as a tag), `lead` (every item with its teaser, the first large), `half` (two half sections in a row sit side by side, each item with a line of text) and `list` (the default). Each item shows its stars, upvotes or score on the right; clicking it shows why the item is there. Repositories, papers and image posts get a thumbnail, a video its frame at full width, and every section a line icon for its kind of source. Pictures load only from GitHub's preview cards, Hugging Face, YouTube and Reddit's image hosts (the page's Content-Security-Policy allows no others), so opening the page tells those hosts it was opened; mail never brings pictures. [examples/views/morning-paper.json](../../../examples/views/morning-paper.json) is a starting point. The paper is rendered on the server side, so it also reads where scripts don't run; there, the reason shows as a tooltip and feedback is off.

The newspaper reads the same layouts as an edition: a masthead and section index, the first `lead` section as the front page (its first story large with its full teaser, the rest in two columns), the `box` section as a "For your attention" panel beside it (first on a phone; without a box, the first `list` section takes its place), `half` sections in pairs with a column rule, and `list` sections as briefs in columns. Each story has a kicker (the sort rule or interest), the agent's line as its headline, a byline with the source, author, age and stars or upvotes, a Why toggle for the reason, and like and dislike, which show on hover. Pictures: a section of videos becomes a dark band of stills right below the front page, the first paper of a section shows its first page large and the others a crop of it, a repository shows its owner's avatar (GitHub's preview cards only repeat the text), and Reddit image posts their picture; images load from YouTube, Hugging Face, GitHub's avatar host and Reddit only. The page is white with a dark theme; it follows the system until the Dark/Light button under the date is used, which the browser remembers. A half section left without a partner spans the page in two columns. Newsreader and Attention Sans, a smaller cut of IBM Plex Sans (both SIL OFL 1.1), are embedded, so the page looks the same everywhere and still loads no fonts from the network. [examples/views/newspaper.json](../../../examples/views/newspaper.json) is a starting point.

`compose` builds your own templates on the same page contract: the data block, the `data-key`/`data-run`/`data-feedback` hooks and the label shape. See the [compose skill](../../compose/SKILL.md).

## Labels

On the newspaper, + and − are kept in the browser, and a **Tune preferences** button at the top saves them as `labels-<run>.json` to your Downloads. The next run imports every such file at its start (`labels.py collect`), moves it out of Downloads and says how many labels it saved; `/attention-diet:calibrate` (Claude Code) or `$attention-diet:calibrate` (Codex) imports them too before it measures. No server, nothing running in the background.

On the feed (`feed_server.py serve`), a click on + or − is written to `labels.jsonl` at once, and the same click again withdraws it (a `clear` row). The server runs only while you keep it running.

`label` adds them from the conversation (by the number the page shows), from an exported file, or from the Artifact's database: `<memory dir>/traces/labels.jsonl`, one row per label, the latest per item winning. A like means "should be kept", a dislike "should not".

## Calibrate

- `calibrate.py report` measures each stream against your labels without a model call: agreement, the items it got wrong, how each question scored liked versus disliked items, your comments, and, from 20 labels on, a keep rule (it may add an evidence floor) that agrees better on the later labels too, not only on the earlier ones it was chosen from.
- `calibrate.py rejudge --file proposed.json` asks the model again about the labelled runs with a proposed contract and shows agreement before and after and every item that flips. It costs one decision call per item.
- The `calibrate` skill turns the best change into a contract proposal you approve.

Nothing learns from clicks or changes a contract by itself: labels are explicit, and every change goes through a proposal. A later step can run the rewrite as a DSPy (GEPA) optimization over the same traces and labels; it will end in the same kind of proposal.
