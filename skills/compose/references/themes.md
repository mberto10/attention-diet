# Design a feed with your agent

The [feed shell](../../../interfaces/feed/template.html) keeps the stories in order and handles feedback, requests, source coverage and refresh. A theme changes how those same stories look. You can try designs without connecting an account.

## Try a look

Open the palette icon beside the feed on desktop or in the top row on a phone. Click a name or use the arrow keys. The feed changes as you choose. **Apply** saves the choice for this feed; your other feeds keep theirs. **Cancel** or Escape restores the previous look. In a preset preview, your choice lasts only until you stop the preview. Designs you made are marked “yours”. **New theme with your agent** copies a request to paste into your agent chat; the finished design appears in the list when you reopen it.

| Start from | Reading style |
|---|---|
| [Timeline](../../../interfaces/feed/themes/timeline.json) | The original feed with round avatars, inline images and spaced controls |
| [Folio](../../../interfaces/feed/themes/folio.json) | A warmer page with serif headlines, more space between stories and no avatars |
| [Index](../../../interfaces/feed/themes/index.json) | Compact rows with square icons, monospace source lines and thumbnails on the right |
| [Desk](../../../interfaces/feed/themes/desk.json) | Cards under a labelled row of controls |
| [Gallery](../../../interfaces/feed/themes/gallery.json) | A wall of tall posters, each with a drawn sky above its headline |
| [Swiss](../../../interfaces/feed/themes/swiss.json) | One red poster for the first story, then ruled columns in black and white |
| [Cut-out](../../../interfaces/feed/themes/cutout.json) | Tiles in flat, bright colours with paper shapes |
| [Aurora](../../../interfaces/feed/themes/aurora.json) | Glass cards over northern lights, or over a pale morning in light mode |

Gallery, Swiss, Cut-out and Aurora place stories side by side in feed order, row by row, where the window is wide enough. A phone gets one column. Their drawings are CSS, so they load nothing.

## Use a theme in the other interfaces

One at a time, Newspaper, Front page, Briefing and List take a theme's colours, story font and weight, and the typeface of its source lines. Their sizes and arrangement stay their own, so `layout`, `size`, `lineHeight`, `arrange` and `css` act on the Feed only. Small type in the accent colour is darkened or lightened where the theme's accent would be hard to read. Until you choose a theme, each page keeps the look it came with.

```sh
python3 scripts/start.py theme use folio --view morning --mode system   # one view: a page shows it from its next run on, One at a time after a reload
python3 scripts/start.py theme reset --view morning                     # back to its own look, or a feed's default
python3 scripts/start.py theme undo --view morning                      # the choice the last change replaced; without --view, the default
python3 scripts/start.py theme use folio                                # the default for views of the Feed without a choice of their own
```

`contract.py list` shows the view IDs. On a Newspaper, the reader's Dark/Light button wins over the chosen mode. An Artifact carries the theme chosen for its own view, also one of your designs, and no other.

To see a page in a theme first, with fictional stories, run `python3 scripts/start.py preview builder --interface newspaper --theme folio`. Reload it after editing the theme file.

## Make a theme

Attach a reference to your coding agent and describe what you want to keep. In Claude Code, use `/attention-diet:compose`; in Codex, use `$attention-diet:compose`. In another coding tool, point the agent to this guide.

> Start from Folio and make a theme called Sunday. Match the paper and ink in this screenshot. Keep the text a bit smaller and use the thumbnails from Index. Try it on the Builder sample and leave my current theme selected.

From a checkout, the agent can run

```sh
python3 scripts/start.py theme list
python3 scripts/start.py theme new sunday --from folio
```

Edit the file printed by `new`. The default location is `~/.config/attention-diet/themes/sunday.json`. Use the printed path if you have a custom config home. The filename stem and `id` must match.

```sh
python3 scripts/start.py theme check ~/.config/attention-diet/themes/sunday.json
python3 scripts/start.py preview builder --theme sunday
```

The sample reads only the named design from your profile. Keep editing that file and reopen the picker to see changes. Try both color modes and check a narrow screen. Ctrl-C closes the sample. Choose Sunday in your own feed, or run the following command with its view ID and reopen the picker.

```sh
python3 scripts/start.py theme use sunday --view FEED_VIEW
```

To restore the original appearance, run `python3 scripts/start.py theme use timeline --mode system --view FEED_VIEW`. The choices live in `appearance.json` in the config home. The picker skips invalid files and falls back to Timeline if a saved design is missing. Run `theme check` with the file path to see what to fix.

## What goes in the file

The [theme schema](../../../schemas/theme.schema.json) defines the available choices. Each file has `schema` set to `attention-theme/1`, a unique `id`, a display `name`, four groups for the look, and two optional ones for the surface: `arrange` and `css`.

| Group | Fields |
|---|---|
| `layout` | Column `width` (480–880 px), row `padding` (8–36 px), `avatar` (circle, square, none), `media` (inline, thumbnail), image `radius` (0–32 px) and `actions` (spread puts a story's actions at the right end of its row, grouped right after the source's figures) |
| `type` | Story `font` (system, serif, mono, humanist), `size` (14–26 at the default browser text size), `weight` (400, 500, 600, 700), `lineHeight` (1.15–1.85) and `metadata` (normal, mono, caps). `everywhere: true` gives the text under the headline, the buttons and the menu the same typeface and lets them grow with `size`: set it for "bigger letters" or "a proper serif", instead of CSS |
| `light`, `dark` | Each has `background`, `text`, `muted`, `line` and `accent` in six-digit hex. The checker requires 4.5:1 contrast for text and muted text against the background and 3:1 for the accent. |

## Arrange the surface

The feed is made of modules that keep their behaviour wherever they sit: the controls (Feed, Sources, Refresh, Contract, Usage, Theme, Hide) and a story's row (Rate, Why, Open, Copy). `arrange` places them. [Desk](../../../interfaces/feed/themes/desk.json) is a bundled example.

| Field | Choices |
|---|---|
| `sidebar` | Where the controls sit on a wide screen: `left`, `right`, or as a row at the `top` or `bottom`. A phone always gets the row on top. |
| `labels` | `always` writes the name next to every icon. `hover` shows it on hover or focus. Without it: `always` where the window has room (1080 pixels), else `hover`. |
| `controls` | Which controls show, in order: `hide`, `feed`, `sources`, `refresh`, `contract`, `usage`, `theme`, with `divider` between groups. `feed` and `theme` must stay, so a reader can always get back to the stories and to another theme. `needs`, `edition` and `explore`, controls of earlier versions, are accepted and ignored. |
| `actions` | Which actions a story's row holds, in order: `rate`, `why`, `open`, `copy`. |
| `action_labels` | `both`, `icons` or `text`. |
| `figures` | `row` shows the source's stars, upvotes and comments in the row; `hidden` leaves them out. |
| `dates` | `date` writes the day on every story ("21 Dec"); `age`, the default, writes "2d" for one of the last week. |

A control the host does not offer (Usage in a preview) stays out whatever the theme says. `theme check` prints `notes`: what the theme leaves out, so nobody loses a module without knowing.

## Restyle with CSS

`css` is a stylesheet of up to 24,000 characters, applied after the shell's own. It can move, size, hide and restyle anything the shell draws. Rely on these names, which the browser tests hold stable, not on the shell's class names:

| Selector | What it is |
|---|---|
| `[data-part="controls"]`, `[data-control="usage"]` | The controls, and one of them by name |
| `[data-part="column"]`, `[data-part="feed"]`, `[data-part="needs"]` | The reading column, the stories, the pinned requests |
| `[data-part="story"]`, with `[data-service="github"]` | One story, and its source's service (`gmail`, `github`, `reddit`, `youtube`, `feed`, `huggingface`, `web`, `x`) |
| `[data-part="source"]`, `"title"`, `"detail"`, `"media"`, `"figures"`, `"actions"`, `"panel"` | The parts of a story; `[data-a="rate"]` and the other actions inside the row |
| `[data-part="since"]` | The line above the stories you already had. In a grid, give it a full row: `grid-column: 1 / -1` |
| `[data-part="others"]` | "3 more on this": the other reports of the same event |
| `[data-part="usage"]`, `"contract"` | The views beside the feed |
| `[data-part="menu"]`, `"picker"`, `"toast"`, `"end"` | The control menus, the theme picker, the confirmation, the end of the feed |
| `:root[data-theme="dark"]`, `[data-sidebar="top"]`, `body[data-view="usage"]` | The colour mode, the arrangement, the open view |

Use the theme's own values through `var(--bg)`, `--text`, `--muted`, `--line`, `--accent`, `--column` and `--padding`, so light and dark both work.

A theme's CSS may not load or write anything: no `url()`, `@import`, `@font-face`, `image-set()`, `content:`, `<` or backslash escapes, and quotes only in an attribute selector, a font name or grid areas. `theme check` refuses the rest, so a theme from someone else can load nothing and write no words of its own. It can still hide or move things: look at it with `preview` before you use it. While a reader reviews a change to their rules, the feed sets the theme's CSS aside, so a misleading look cannot hide what they save.

For a structure the modules cannot give, use another interface (`start.py interface list`), such as Newspaper, or [design one](interfaces.md). That is code, so it is not something to install from a stranger. The theme picker belongs to the Feed interface. Static feed exports include the bundled designs only and keep changes for the open page.

## Share a look

Send just the theme JSON. Check its name and ID for anything personal. The file contains no feed items, credentials, scripts, external fonts or source lists; `arrange` and `css` travel with it. Whoever installs it sees the `notes` first. Someone else can run

```sh
python3 scripts/start.py theme install ~/Downloads/sunday.json
python3 scripts/start.py preview generalist --theme sunday
```

Installation preserves existing files and leaves the active theme alone. If the ID is taken, change the ID in the copy before installing.
