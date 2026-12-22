#!/usr/bin/env python3
"""Run a preset, key, import, interface, theme or model command. Needs Python 3.9 or later and nothing else."""
import sys

if sys.version_info < (3, 9):
    sys.exit('Attention Diet needs Python 3.9 or later.')


def main():
    if sys.argv[1:2] == ['theme']:
        del sys.argv[1]
        import themes as program
    elif sys.argv[1:2] == ['interface']:
        del sys.argv[1]
        import interfaces as program
    elif sys.argv[1:2] == ['import']:
        del sys.argv[1]
        import import_feeds as program
    elif sys.argv[1:2] == ['model']:
        del sys.argv[1]
        import models as program
    elif sys.argv[1:2] == ['key']:
        del sys.argv[1]
        import keys as program
    else:
        import presets as program
    try:
        program.main()
    except (ValueError, OSError, KeyError, TypeError, RecursionError) as error:
        sys.exit(str(error))


if __name__ == '__main__':
    main()
