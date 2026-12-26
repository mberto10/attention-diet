# Contributing

Bug reports with the steps that lead there help most. For a larger change, open an issue first, so we can agree on it before you write it.

1. Python 3.9 or later on macOS or Linux is all you need. The scripts use the standard library only; please keep it that way, because readers install nothing.
2. Try your change with made-up stories: `python3 scripts/start.py preview builder`. To test with a profile that is not your own, set `ATTENTION_DIET_HOME` and `ATTENTION_DIET_STATE` to empty folders.
3. Run `python3 -m unittest discover -s tests`. The tests that need `jsonschema` or a browser skip themselves without them; [CLAUDE.md](CLAUDE.md) says when to install those.
4. Open a pull request that says what changed and how you checked it.

[CLAUDE.md](CLAUDE.md) is the map of the code: what each module does, how a stream runs, every command, and how to add a preset. It is written for people and coding agents alike.

Never commit your own contracts, feeds, labels, traces, mail or keys. Examples and test data are made up.
