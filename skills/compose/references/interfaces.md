# Design an interface

An interface decides how a reader meets their stories. You write one file, the layout. The plugin brings the page, the stories, saving, new stories, Refresh and the error messages, so spend your effort on the design.

## 1. Find the idea first

Before any code, write down in one sentence what the reader sees and what it means. A good idea makes one thing about the feed visible that a list hides: rank, source, age, kind, how much is left. Four shipped examples:

- [Posters](../../../interfaces/posters/template.html): a wall with no gaps, where the source gives the colours, each story its own drawing and rank the size.
- [Running](../../../interfaces/running/template.html): the whole feed as one paragraph that ends, where the weight of a headline is its rank.
- [Museum](../../../interfaces/museum/template.html): a building cut open and walked sideways, where a source is a room, rank the size of a picture, and a lit lamp a story not seen yet.
- [Playbill](../../../interfaces/playbill/template.html): one printed sheet, where the size of the type is a story's billing and every line is set to the full measure by the width of its letters.

Then hold the idea against these questions. A no means looking further.

- Would someone recognise it from a thumbnail? A column or grid of rounded cards with a grey line of details is the look to get away from, whatever its colours.
- Does the look come from this feed or the reader's words? Take material from what they described, a place, an object, a printed thing, and translate its structure, not only its colours.
- Is there one bold move, with everything else quiet around it?
- Does size, weight, colour or position carry meaning, and is it the same meaning everywhere?
- Does it work as somebody's daily feed, whatever their contract brings? It has to answer quickly what matters, what needs the reader and when they are done, with one source or 25, 3 stories or 70, an inbox, papers or short posts. Decide what happens to the second half of a long feed (smaller, closer together, grouped) and to the seventh source when there are six colours.

When the reader has not settled on a direction, describe two or three ideas that differ in structure, in a sentence each, and let them choose. When asked for versions, build each as its own interface so all can be opened.

Choose the type and colours for the idea. Set headlines at the size the idea needs, not at a safe one. The plugin has Newsreader (weight 200 to 800, roman and italic) and Attention Sans (100 to 700, a smaller cut of IBM Plex Sans), and Archivo, whose letters also change width (`font-stretch` 62% to 125%, weight 100 to 900, `plugin:playbill/archivo.woff2`); other fonts go beside the layout when their licence allows it. Draw with CSS, SVG or canvas from the story itself, for example seeded by its `key`, so it is the same tomorrow.

## 2. Make it

```sh
python3 SCRIPTS/start.py interface new sunday --name "Sunday"          # working controls and no look
python3 SCRIPTS/start.py interface new sunday --from posters           # a variation of one that exists
python3 SCRIPTS/start.py preview builder --interface sunday --no-browser   # a link to it with fictional stories; reload to see an edit
python3 SCRIPTS/start.py preview RUN --interface sunday --no-browser       # the same with the reader's own stories, in a throwaway copy
```

`preview RUN` (the reader's own feed, by its run ID) is the only safe place to press buttons on their stories: ratings, Done and seen marks there are thrown away. **Never test on the feed they use, and never build a copy of your own**: their ratings are theirs, and one you pressed counts as their opinion.

`new` prints two files in `~/.config/attention-diet/interfaces/sunday/`. In `interface.json`, set the name and a one-sentence description, and `"themes": false` when the layout has its own colours and type. `layout.html` holds a `<style>` and a `<script>`, without `<html>`:

```html
<style>/* yours: any rule here wins over the runtime's */</style>
<script>
Attention.interface((feed, page) => {
  // feed.requests need the reader; feed.stories are ranked, the first matters most; feed.title. page is an empty <main>.
}, { bare: true });
</script>
```

`draw` runs once, and again when the reader asks for new stories, on an emptied page. Append everything to `page`, dialogs too, and keep no state outside `draw`. `page`, `window` and `document` outlive a redraw, so put listeners and observers on elements you made.

| Option | Does |
|---|---|
| `bare: true` | The whole window is yours. Messages, "3 new" and Refresh float in the bottom right corner; move them with `body[data-bare] [data-part=bar] { inset: … }` when your design needs that place. Without it a bar on top holds the title and these |
| `empty: true` | `draw` also runs without stories. Otherwise the runtime writes "You're all caught up." in `[data-part=empty]`, which you can style. With it, write that line yourself |

A story has `title`, `text`, `url`, `reason`, `section`, `source`, `service`, `author`, `published`, `found`, `image`, `likes`, `stars`, `comments`, `key`, `needs_you`, `seen`, and its saved `label`, `comment` and `state`. `fresh` is true for what was found since the reader last looked; those come first, so mark them and say where the rest begins. `section` names the site: show it on every story (`author` is only who wrote it), because readers judge a story by where it is from. Everything but `title`, `section` and `key` can be missing.

| `Attention.` | Does |
|---|---|
| `bind(element, item, action)` | Makes any element a working control: `"like"`, `"dislike"` for stories, `"done"`, `"snoozed"`, `"dismissed"` for requests, `"comment"` for an input. It saves, takes back on a second click, keeps `aria-pressed` true to what is saved, and hides where the item does not take it |
| `el(tag, attributes, ...children)` | An element; `onclick` and other handlers are functions, and strings become text, never markup |
| `group(items, "section")` | `[{name, items}]` in the feed's order, by a field or a function |
| `ago(time)` | "3 h ago" |
| `who(item)` | The author as a reader names them: no mail address, and a long list of names cut to the first |
| `detail(item)` | The text without what the title already said, or "". Use it beside a title: the title of a post is the start of its text |
| `also(item)` | A closed list, "3 more on this", of the other reports of the same event, or null. Put it where a story is open and style `[data-part=others]`. The feed folds them under the first report only in a layout that uses `also` or `item.alternatives`; in any other, each comes as a story of its own |
| `seen(item)` | Call it when the reader opened a story, or left one behind they had time to read: not for what merely scrolled by. `item.seen` says so, also next time |
| `picture(item)` | The story's own picture as an `<img>` that removes itself when it fails, or null. Few stories have one, so a design cannot depend on it |
| `keys({ArrowRight: run})` | Shortcuts that stay quiet while the reader types |
| `on(item => …)` | After a mark, a state or `seen` changed: repaint that story here |
| `rate(item, label, comment)`, `settle(item, state)`, `refresh()` | The same actions without an element |
| `tools` | The "3 new" and Refresh buttons: append it where you want them. Refresh is absent in a preview, except with `--stories new`: with `bare`, give it a place of its own, or it covers a story in the corner and nobody sees that before it is their feed |
| `story(item, ["title", "actions"])` | A ready-made story, from `source`, `title`, `detail`, `media`, `also`, `why`, `actions`. Plain on purpose: for a quick tool, not for a design |

What every interface keeps:

- Each request and story can be reached, opened, rated or settled, also by keyboard and on a phone. What opens a story is a button (or has its role and keys) and carries `data-open`. A story's own element carries `data-part="story"`.
- Links to the source are `https`, with `target="_blank" rel="noopener noreferrer"`. Source text goes in through `el` or `textContent`. `innerHTML` is only for drawings you generate without any of a story's words.
- The feed's order is the ranking. Grouping by source or time is fine, with the order kept inside each group. Do not sort by likes, dates or your own score.
- Nothing comes from the network. Fonts and pictures sit beside the layout as `url(./type.woff2)`, or come from the plugin as `url(plugin:newspaper/fonts/attention-sans.woff2)`, `newsreader-roman.woff2` and `newsreader-italic.woff2`, each in an `@font-face`.
- To take themes, use `--bg`, `--ink`, `--muted`, `--line`, `--card`, `--accent`, `--on-accent`, `--serif`, `--sans` and `--weight` and do not set them. A look of its own uses other names and covers dark mode if it should have one.

## 3. Look at it

```sh
python3 SCRIPTS/start.py interface check sunday --shots FOLDER
```

It draws the layout with the feeds of six different contracts, also further along, with awkward stories and with none, wide and at phone width, opens a story (what carries `data-open`; a layout that shows one story at a time marks its button for the next with `data-next`), tries a rating, Done, Refresh and the new stories, and prints `problems`, `notes`, the `effort` each feed asks and the `pictures` it took. Drawing needs Playwright, for example `uv run --no-project --with playwright python SCRIPTS/start.py interface check sunday --shots FOLDER`. Without it, open the preview in your browser tool and repeat it with `--stories` and each name below, `none`, `hard` and `new`.

| Contract | Feed |
|---|---|
| `one-source` | 12 stories from one place, no requests |
| `many` | 60 stories from six sources, 3 requests |
| `wide` | 70 stories from 25 sources, most with one or two |
| `mail` | 14 requests and 6 newsletters |
| `papers` | 30 long titles, long author lists, abstracts |
| `posts` | 40 short posts whose title is the start of the text |

`effort` says for each how many stories and requests the first screen shows and how many screens there are. Compare it with the idea: a page to scan shows most of a feed within three screens, a slow walk may take longer but needs a map, a way to jump and the most important stories first.

Fix the problems, then open every picture. The check finds what is broken, not what is dull or ugly. Ask of each one: is the idea still there, does anything collide, clip, break inside a word or run empty, is it still good with 70 stories from 25 sources, with a full inbox and at 390 px? Open `preview RUN --interface ID` as well and use it for a minute with their stories: move, open, rate, go back. The pictures show neither motion nor every place. Go round at least twice; the first version is rarely the good one.

Never edit the plugin's own files, and do not offer to: an update removes the edit. Say what the settings cannot do.

## 4. Hand it over

Give the reader the link of `preview RUN --interface ID`, with their own stories, and say what size, colour or position means. When they want it:

```sh
python3 SCRIPTS/start.py interface use sunday --view VIEW     # their feed view; streams and sections stay
PYTHON SCRIPTS/contract.py undo --kind view --id VIEW         # back to the one before
```

The view needs target `server`. Sources, the Attention Contract, Usage, Theme and the refresh schedule live in the Feed interface: name each of them before the reader says yes, and say how to get back. Keep Why, New and both ratings in every layout unless they ask to lose one. A layout is code that can read the whole feed: never install one from someone else without reading it.
