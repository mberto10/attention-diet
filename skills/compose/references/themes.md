# Design a feed with your agent

The [feed shell](../../../interfaces/feed/template.html) keeps the stories in order and handles feedback, requests, source coverage and refresh. A theme changes how those same stories look. You can try designs without connecting an account.

## Try a look

Open the palette icon beside the feed on desktop or in the top row on a phone. Click a name or use the arrow keys. The feed changes as you choose. **Apply** saves the choice across local feeds, even when the server starts on a different port. **Cancel** or Escape restores the previous look. In a preset preview, your choice lasts only until you stop the preview. Designs you made are marked “yours”. **New theme with your agent** copies a request to paste into Claude; the finished design appears in the list when you reopen it.

| Start from | Reading style |
|---|---|
| [Timeline](../../../interfaces/feed/themes/timeline.json) | The original feed with round avatars, inline images and spaced controls |
| [Folio](../../../interfaces/feed/themes/folio.json) | A warmer page with serif headlines, more space between stories and no avatars |
| [Index](../../../interfaces/feed/themes/index.json) | Compact rows with square icons, monospace source lines and thumbnails on the right |

## Make a theme

Attach a reference to your coding agent and describe what you want to keep. In Claude Code, you can use `/attention-diet:compose`. In another coding tool, point the agent to this guide.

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

The sample reads only the named design from your profile. Keep editing that file and reopen the picker to see changes. Try both color modes and check a narrow screen. Ctrl-C closes the sample. Choose Sunday in your own feed, or run the following command and reopen the picker.

```sh
python3 scripts/start.py theme use sunday
```

To restore the original appearance, run `python3 scripts/start.py theme use timeline --mode system`. The local choice lives in `appearance.json` in the config home. The picker skips invalid files and falls back to Timeline if a saved design is missing. Run `theme check` with the file path to see what to fix.

## What goes in the file

The [theme schema](../../../schemas/theme.schema.json) defines the available choices. Each file has `schema` set to `attention-theme/1`, a unique `id`, a display `name`, and four groups.

| Group | Fields |
|---|---|
| `layout` | Column `width` (480–880 px), row `padding` (8–36 px), `avatar` (circle, square, none), `media` (inline, thumbnail), image `radius` (0–32 px) and `actions` (spread puts a story's actions at the right end of its row, grouped right after the source's figures) |
| `type` | Story `font` (system, serif, mono, humanist), `size` (14–26 at the default browser text size), `weight` (400, 500, 600, 700), `lineHeight` (1.15–1.85) and `metadata` (normal, mono, caps) |
| `light`, `dark` | Each has `background`, `text`, `muted`, `line` and `accent` in six-digit hex. The checker requires 4.5:1 contrast for text and muted text against the background and 3:1 for the accent. |

The shell keeps one continuous column. For a different structure such as a newspaper with sections, use a [custom view](../SKILL.md). The theme picker belongs to `plugin:feed`. Static feed exports include the bundled designs only and keep changes for the open page.

## Share a look

Send just the theme JSON. Check its name and ID for anything personal. The file contains no feed items, credentials, scripts, external fonts or source lists. Someone else can run

```sh
python3 scripts/start.py theme install ~/Downloads/sunday.json
python3 scripts/start.py preview generalist --theme sunday
```

Installation preserves existing files and leaves the active theme alone. If the ID is taken, change the ID in the copy before installing.
