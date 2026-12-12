# Installation and first run

Use macOS or Linux with Python 3.10+ including venv and pip. See [the quick start](../README.md) for Claude Code installation. For local development, run `claude --plugin-dir "$PWD"` from the plugin root.

## Preview and customize

Run `/attention-diet:setup` or use the following commands from a checkout. The first command prepares the runtime at `~/.cache/attention-diet-venv`. Each server runs until Ctrl-C. Add `--no-browser` to open the printed URL yourself.

```sh
python3 scripts/start.py preview generalist
```

This previews the same [preset](../presets/generalist/preset.json) you can adopt. Fictional cards and feedback are isolated in temporary storage. The sample request shows how a connected inbox would look. No inbox is connected by adopting the preset.

Inspect a live selection with `draft`. It prepares no permanent feed configuration and reads no sources.

```sh
python3 scripts/start.py draft custom --id science --sources nasa quanta --focus "Space and science"
```

Review the source URLs and [data handling](data-handling.md). An adopted starter requests public feeds and stores run history, article text, traces and your feedback on this machine. It uses no paid services. The focus text is saved for optional future filtering. Every fetched entry qualifies until you enable filtering. Use the same options with `adopt` and explicitly approve with `--yes`.

```sh
python3 scripts/start.py adopt custom --id science --sources nasa quanta --focus "Space and science" --yes
```

Open an installed feed again with `python3 scripts/start.py open science`. Refresh checks Python sources. Expand **Source details** for each list's latest result and last successful check. An agent check also processes connected lists and produces the static edition.

For an existing run with a separately named timeline, use `python3 scripts/start.py open RUN --view VIEW`. Use the run ID and the ID of the server view. Opening a feed only reads saved results.

## Connectors and AI filtering

During setup the agent matches available tool names to installed source adapters. It can suggest relevant connectors without reading private data. A tool match alone does not establish authentication. Confirm the account, query and access scope before adding private content. Mail snippets can be retained locally in traces. The advanced [morning example](../examples/contracts/morning_attention.json) includes personal placeholders and enables traces. Replace accounts and review it before use.

Ask tune to enable model-based filtering on selected lists. Put OPENROUTER_API_KEY in the environment or the local config key file described in the [README](../README.md#runtime-setup). Each judged item's content goes to OpenRouter and its model provider. Model calls may cost money. The generated run checks a $0.15 budget and two minutes between lists. An individual list can exceed a limit. Connector and host costs are separate.

## Troubleshooting

- If the name is taken, open the existing feed or choose a fresh `--id`.
- If a connector is skipped, run a full agent check with the adapter's required tools enabled.
- If an RSS source fails, inspect the launch output and source details. Other feeds still work. Retry with Refresh.
- To use a manual Python environment, install [requirements](../requirements.txt) and run `scripts/presets.py` instead of the bootstrap launcher.

## First-run check

On 12 December 2026, two clean macOS profiles reached the first visible Builder story within the three-minute target. The preview took 8.74 seconds and the live public feed took 8.87 seconds. Each measurement started before adding the local checkout as a Claude Code marketplace and installing the plugin. It included creating a fresh Python environment and downloading dependencies with the pip cache disabled. The live test fetched all five feeds.

To repeat, use a temporary home and Claude configuration directory, add the checkout with `claude plugin marketplace add "$PWD"`, then run `claude plugin install attention-diet@attention-diet`. Invoke the installed launcher with `preview builder --no-browser` or `adopt builder --yes --no-browser` in separate clean profiles. Open the printed address in Chrome and stop timing when the first ordinary article is visible. The test used an already running Chrome instance at 390 × 844. It excludes a remote checkout, conversation time and private connector authorization. Network and machine speed affect the result.
