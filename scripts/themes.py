"""List, create, validate, install or select a feed theme. No run or contract is needed."""
import argparse
import json
import math
from pathlib import Path
import re
import sys

from common import PLUGIN, home, read_json, require, write_json
import validation

BUNDLED = PLUGIN / 'interfaces' / 'feed' / 'themes'
DEFAULT = 'timeline'
MODES = ('system', 'light', 'dark')


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4 for n in channels]
    return sum(k * n for k, n in zip((0.2126, 0.7152, 0.0722), linear))


CONTROLS = ('hide', 'feed', 'needs', 'edition', 'sources', 'refresh', 'contract', 'usage', 'explore', 'theme')
ACTIONS = ('rate', 'why', 'open', 'copy')
# A shared theme is data from someone else. Its CSS may restyle and move what the shell draws; it may not
# load anything, write text onto the page or hide what it does behind an escape.
CSS_BANNED = ('@import', '@font-face', '@namespace', '@charset', 'url(', 'image-set(', 'expression(', 'javascript:',
              'behavior:', '-moz-binding', '<', '\\')


def check_css(css):
    plain = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    require('/*' not in plain, 'css has a comment that does not end')
    require(plain.count('{') == plain.count('}'), 'css has unbalanced braces')
    packed = re.sub(r'\s+', '', plain).lower()
    for word in CSS_BANNED:
        require(word not in packed, f'css may not use {word}')
    require(not re.search(r'(?:^|[{;])content:', packed), 'css may not use content: the page says only what the shell wrote')


def check_arrange(arrange):
    controls = [c for c in arrange.get('controls', CONTROLS) if c != 'divider']
    require(len(controls) == len(set(controls)), 'arrange.controls names a control twice')
    require({'feed', 'theme'} <= set(controls), 'arrange.controls keeps feed and theme: the way back to the stories and to another theme')


def notes(theme):
    """What a reader should know before using a theme someone else made."""
    arrange = theme.get('arrange') or {}
    out = []
    gone = [c for c in CONTROLS if c not in arrange.get('controls', CONTROLS)]
    if gone:
        out.append('Leaves out of the controls: ' + ', '.join(gone))
    gone = [a for a in ACTIONS if a not in arrange.get('actions', ACTIONS)]
    if gone:
        out.append("Leaves out of a story's row: " + ', '.join(gone))
    if theme.get('css'):
        out.append('Carries its own CSS. While it is active, the feed asks in a browser dialog before a contract change.')
    return out


def check(theme):
    validation.validate(theme, 'theme.schema.json')
    check_arrange(theme.get('arrange') or {})
    check_css(theme.get('css') or '')
    require(theme['name'].strip() and theme['id'].strip() == theme['id'], 'Give the theme a name and a valid ID')
    require(math.isfinite(theme['type']['lineHeight']), 'Use a finite line height')
    theme['name'].encode('utf-8')
    for mode in ('light', 'dark'):
        palette = theme[mode]
        bg = luminance(palette['background']) + 0.05
        for key, minimum in [('text', 4.5), ('muted', 4.5), ('accent', 3)]:
            ink = luminance(palette[key]) + 0.05
            require(max(bg, ink) / min(bg, ink) >= minimum,
                    f'{mode}.{key} needs at least {minimum}:1 contrast against {mode}.background')
    return theme


def read(path):
    require(path.is_file() and path.stat().st_size <= 49152, 'Expected a theme file up to 48 KiB')
    return check(read_json(path))


def library(local=True):
    """Only bundled themes travel with a static page. Unfinished local edits cannot break the feed."""
    items = {p.stem: read(p) for p in sorted(BUNDLED.glob('*.json'), key=lambda p: (p.stem != DEFAULT, p.name))}
    skipped = 0
    own = []  # the reader's designs, which the picker marks
    preference = {}
    if local:
        for path in sorted((home() / 'themes').glob('*.json')):
            try:
                theme = read(path)
                require(path.stem == theme['id'] and path.stem not in items, 'Duplicate or mismatched ID')
                items[path.stem] = theme
                own.append(path.stem)
            except (ValueError, OSError, RecursionError):
                skipped += 1
        try:
            saved = read_json(home() / 'appearance.json')
            if isinstance(saved, dict):
                preference = saved
        except (ValueError, OSError, RecursionError):
            pass
    active, mode = preference.get('id'), preference.get('mode')
    return {'items': list(items.values()), 'skipped': skipped, 'own': own,
            'id': active if isinstance(active, str) and active in items else DEFAULT,
            'mode': mode if mode in MODES else 'system'}


def resolve(ident):
    require(isinstance(ident, str) and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', ident), 'Invalid theme ID')
    path = BUNDLED / (ident + '.json')
    if not path.is_file():
        path = (home() / 'themes' / path.name).absolute()
    require(path.is_file(), f'Unknown theme: {ident}. Run theme list for available designs.')
    theme = read(path)
    require(ident == theme['id'], 'Theme ID must match its filename')
    return path, theme


def select(choice):
    """The feed accepts only a selection, never a document or a file path."""
    require(isinstance(choice, dict) and set(choice) == {'id', 'mode'} and choice['mode'] in MODES,
            'Choose a theme ID and a mode (system, light or dark)')
    resolve(choice['id'])
    write_json(home() / 'appearance.json', choice)
    return choice


def install(theme):
    check(theme)
    filename = theme['id'] + '.json'
    path = home() / 'themes' / filename
    require(not (BUNDLED / filename).exists() and not path.exists(), 'Theme ID already in use. Choose another ID.')
    write_json(path, theme)
    return path


def preview(source):
    if source.parent != BUNDLED:
        # A link only to this design lets the agent keep editing it. The picker writes
        # its selection separately, inside the temporary profile, and never writes a theme.
        folder = home() / 'themes'
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        (folder / source.name).symlink_to(source)
    select({'id': source.stem, 'mode': 'system'})


def main():
    parser = argparse.ArgumentParser(description=__doc__, prog='start.py theme')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('list', help='show the current theme and available choices')
    new = commands.add_parser('new', help='copy a theme into your personal themes folder')
    new.add_argument('id')
    new.add_argument('--from', dest='source', default=DEFAULT)
    for command in ('check', 'install'):
        commands.add_parser(command).add_argument('file', type=Path)
    use = commands.add_parser('use', help='set the default for local feeds')
    use.add_argument('id')
    use.add_argument('--mode', choices=MODES)
    args = parser.parse_args()
    if args.action == 'list':
        result = library()
        result['items'] = {item['id']: item['name'] for item in result['items']}
        result['folder'] = str(home() / 'themes')
    elif args.action == 'new':
        _, base = resolve(args.source)
        theme = dict(base, id=args.id, name=args.id.replace('-', ' ').replace('_', ' ').title()[:40])
        result = {'file': str(install(theme))}
    elif args.action == 'use':
        result = select({'id': args.id, 'mode': args.mode or library()['mode']})
    else:
        theme = read(args.file.expanduser())
        result = {'id': theme['id'], 'file': str(install(theme) if args.action == 'install' else args.file),
                  'notes': notes(theme)}
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, RecursionError) as error:
        sys.exit(str(error))
