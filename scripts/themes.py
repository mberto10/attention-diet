"""List, create, validate, install or select a theme. No run or contract is needed.

The live feed applies a whole theme itself. Every other interface takes its colours and type, as the
style page_style returns. A choice belongs to one view; `appearance.json` keeps them under `views`,
beside the default for live feeds that have no choice of their own."""
import argparse
import json
import math
from pathlib import Path
import re
import sys
import threading

from common import PLUGIN, home, read_json, require, write_json
import validation

BUNDLED = PLUGIN / 'interfaces' / 'feed' / 'themes'
DEFAULT = 'timeline'
MODES = ('system', 'light', 'dark')
BEFORE = 'appearance-before.json'  # the choices the last changes replaced, for undo
DEFAULT_CHOICE = '*'  # the default's place in that file; no view has this ID
LOCK = threading.Lock()  # two feeds of one server process may save at once


# The feed page names the same fonts (interfaces/feed/parts/style.css).
SANS = 'system-ui, -apple-system, "Segoe UI", sans-serif'
MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'
FONTS = {'system': SANS, 'serif': 'Georgia, "Times New Roman", serif', 'mono': MONO,
         'humanist': '"Avenir Next", "Trebuchet MS", sans-serif'}


def luminance(color):
    channels = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [n / 12.92 if n <= 0.04045 else ((n + 0.055) / 1.055) ** 2.4 for n in channels]
    return sum(k * n for k, n in zip((0.2126, 0.7152, 0.0722), linear))


def contrast(a, b):
    a, b = luminance(a) + 0.05, luminance(b) + 0.05
    return max(a, b) / min(a, b)


def mix(color, other, share):
    """color with a share of other in it."""
    return '#' + ''.join('%02x' % round(int(color[i:i + 2], 16) * (1 - share) + int(other[i:i + 2], 16) * share) for i in (1, 3, 5))


def readable(color, text, background):
    """The colour itself where small type in it can be read on the background, else as little of the text colour as helps."""
    return next((c for c in (mix(color, text, n / 10) for n in range(10)) if contrast(c, background) >= 4.5), text)


def page_style(theme):
    """A theme's colours and type under the names the page templates use. Sizes and arrangement stay the interface's own."""
    def colors(palette):
        bg, text, line = palette['background'], palette['text'], palette['line']
        card = mix(bg, text, 0.05)
        accent = readable(palette['accent'], text, card)
        muted = readable(palette['muted'], text, card)
        names = {'bg paper on-accent': bg, 'ink head strong like no': text, 'ink2 soft': mix(text, bg, 0.15), 'muted': muted,
                 'line rule': line, 'card chip tint': card, 'accent claret': accent}
        return ';'.join(f'--{name}:{value}' for group, value in names.items() for name in group.split())
    kind = theme['type']
    story = FONTS[kind['font']]
    label = MONO if kind['metadata'] == 'mono' else story if kind.get('everywhere') else SANS
    shared = f'--serif:{story};--display:{story};--text:{story};--sans:{label};--label:{label};--weight:{kind["weight"]};--glow:none'
    light, dark = 'color-scheme:light;' + colors(theme['light']), 'color-scheme:dark;' + colors(theme['dark'])
    return (f'<style data-theme-id="{theme["id"]}">:root{{{shared};{light}}}'
            f'@media (prefers-color-scheme:dark){{:root:not([data-theme=light]){{{dark}}}}}'
            f':root[data-theme=dark]{{{dark}}}</style>')


# The schema still accepts needs, edition and explore, controls an older shared theme may name; the page ignores them.
CONTROLS = ('hide', 'feed', 'sources', 'refresh', 'contract', 'usage', 'theme')
ACTIONS = ('rate', 'why', 'open', 'copy')
# A shared theme is data from someone else. Its CSS may restyle and move what the shell draws; it may not
# load anything, write text onto the page or hide what it does behind an escape.
CSS_BANNED = ('@import', '@font-face', '@namespace', '@charset', 'url(', 'image-set(', 'expression(', 'javascript:',
              'behavior:', '-moz-binding', '<', '\\')


# Strings and comments in the order a browser reads them: a quote opened in one never closes in the other.
CSS_PIECES = re.compile(r'"[^"\n\r\f]*"|' + r"'[^'\n\r\f]*'" + r'|/\*.*?\*/', re.S)
# A string may be the value of an attribute selector, a font name or grid areas. Anywhere else it can put words on
# the page (list-style, text-overflow, content) or name something to load.
CSS_STRING_PLACES = re.compile(r'(?:\[[-\w|]+[~|^$*]?=|(?:^|[{;])(?:font-family|font|grid-template-areas|grid-template|grid):[^{};]*)$')


def check_css(css):
    plain, end = '', 0
    for piece in CSS_PIECES.finditer(css):
        plain += css[end:piece.start()]
        end = piece.end()
        if not piece.group().startswith('/*'):
            require(CSS_STRING_PLACES.search(re.sub(r'\s+', '', plain).lower()),
                    'css may use quotes only in an attribute selector, a font name or grid areas')
            require('<' not in piece.group() and '\\' not in piece.group(), 'css may not use < or \\ in quotes')
            plain += '_'
    plain += css[end:]
    require('/*' not in plain, 'css has a comment that does not end')
    require('"' not in plain and "'" not in plain, 'css has a quote that does not end')
    require(plain.count('{') == plain.count('}'), 'css has unbalanced braces')
    packed = re.sub(r'\s+', '', plain).lower()
    for word in CSS_BANNED:
        require(word not in packed, f'css may not use {word}')
    require(not re.search(r'(?<![-\w])content:', packed), 'css may not use content: the page says only what the shell wrote')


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
        out.append('Carries its own CSS. The feed sets it aside while you review a changed rule, so styling cannot hide what you agree to.')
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
        for key, minimum in [('text', 4.5), ('muted', 4.5), ('accent', 3)]:
            require(contrast(palette[key], palette['background']) >= minimum,
                    f'{mode}.{key} needs at least {minimum}:1 contrast against {mode}.background')
    return theme


def read(path):
    require(path.is_file() and path.stat().st_size <= 49152, 'Expected a theme file up to 48 KiB')
    return check(read_json(path))


def saved():
    """The stored choices; a damaged file counts as none."""
    try:
        found = read_json(home() / 'appearance.json')
    except (ValueError, OSError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def chosen(view_id):
    """The theme and mode chosen for this view, or None: then a page keeps its own look."""
    views = saved().get('views')
    choice = views.get(view_id) if isinstance(views, dict) else None
    try:
        require(isinstance(choice, dict) and choice.get('mode') in MODES, 'No usable choice')
        return resolve(choice.get('id'))[1], choice['mode']
    except (ValueError, OSError, RecursionError):
        return None


def library(local=True, view_id=None):
    """The themes a feed page offers and the active one: the view's own choice, else the default.
    Only bundled themes travel with a static page, and the one chosen for that very page.
    Unfinished local edits cannot break the feed."""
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
        preference = saved()
    own_choice = chosen(view_id) if view_id else None
    if own_choice:
        theme, mode = own_choice
        items.setdefault(theme['id'], theme)
        preference = {'id': theme['id'], 'mode': mode}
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


def select(choice, view_id=None):
    """Save a choice for one view, or the default for live feeds. Only a selection, never a document or a file path."""
    require(isinstance(choice, dict) and set(choice) == {'id', 'mode'} and choice['mode'] in MODES,
            'Choose a theme ID and a mode (system, light or dark)')
    resolve(choice['id'])
    store(view_id, choice)
    return choice


def store(view_id, choice):
    """Write one choice and keep the others; None takes it back. The choice it replaces is kept, for undo."""
    with LOCK:
        kept = saved()
        views = dict(kept['views']) if isinstance(kept.get('views'), dict) else {}
        default = {k: kept[k] for k in ('id', 'mode') if k in kept}
        was = (views.get(view_id) if view_id else default) or None
        if was != (choice or None):
            write_json(home() / BEFORE, {**earlier(), view_id or DEFAULT_CHOICE: was})
        if view_id:
            views.pop(view_id, None)
            if choice:
                views[view_id] = choice
        else:
            default = choice or {}
        write_json(home() / 'appearance.json', {**default, **({'views': views} if views else {})})
    return was


def earlier():
    """The choice each view, and the default, held before its last change."""
    try:
        found = read_json(home() / BEFORE)
    except (ValueError, OSError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def undo(view_id=None):
    """Put back the choice the last change replaced, for one view or for the default. Undoing twice returns."""
    before, slot = earlier(), view_id or DEFAULT_CHOICE
    require(slot in before, 'No earlier choice is kept')
    was = before[slot]
    if was is not None:
        require(isinstance(was, dict) and set(was) == {'id', 'mode'} and was['mode'] in MODES, 'The earlier choice is unusable')
        resolve(was['id'])
    return {'theme': was, 'replaced': store(view_id, was)}


def view_for(ident):
    """The installed view a theme is meant for; refuses one whose page cannot show it."""
    import contract  # noqa: E402  (only needed to name a view)
    import views  # noqa: E402
    view = contract.load('view', ident)
    require(views.takes_theme(view), f'View {ident} uses a template without $theme or an interface that brings its own look, so a theme does not change it')
    return view


def install(theme):
    check(theme)
    filename = theme['id'] + '.json'
    path = home() / 'themes' / filename
    require(not (BUNDLED / filename).exists() and not path.exists(), 'Theme ID already in use. Choose another ID.')
    write_json(path, theme)
    return path


def preview(source, mode='system', view_ids=()):
    if source.parent != BUNDLED:
        # A link only to this design lets the agent keep editing it. The picker writes
        # its selection separately, inside the temporary profile, and never writes a theme.
        folder = home() / 'themes'
        folder.mkdir(parents=True, mode=0o700, exist_ok=True)
        if not (folder / source.name).exists():  # a copy of the reader's profile has their themes already
            (folder / source.name).symlink_to(source)
    for view_id in (None, *view_ids):
        select({'id': source.stem, 'mode': mode}, view_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__, prog='start.py theme')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('list', help='show the current theme and available choices').add_argument('--view', help='the choice of this view')
    new = commands.add_parser('new', help='copy a theme into your personal themes folder')
    new.add_argument('id')
    new.add_argument('--from', dest='source', default=DEFAULT)
    for command in ('check', 'install'):
        commands.add_parser(command).add_argument('file', type=Path)
    use = commands.add_parser('use', help='choose a theme for one view, or the default for live feeds')
    use.add_argument('id')
    use.add_argument('--mode', choices=MODES)
    use.add_argument('--view', help='only this view: a live feed, or a page from its next run on')
    commands.add_parser('reset', help="take a view's choice back").add_argument('--view', required=True)
    commands.add_parser('undo', help='put back the choice the last change replaced').add_argument('--view', help='only this view')
    args = parser.parse_args()
    if args.action == 'list':
        result = library(view_id=args.view)
        result['items'] = {item['id']: item['name'] for item in result['items']}
        result['folder'] = str(home() / 'themes')
    elif args.action == 'new':
        _, base = resolve(args.source)
        theme = dict(base, id=args.id, name=args.id.replace('-', ' ').replace('_', ' ').title()[:40])
        result = {'file': str(install(theme))}
    elif args.action == 'use':
        if args.view:
            view_for(args.view)
        result = select({'id': args.id, 'mode': args.mode or library(view_id=args.view)['mode']}, args.view)
        if args.view:
            result = dict(result, view=args.view)
    elif args.action == 'undo':
        result = dict(undo(args.view), **({'view': args.view} if args.view else {}))
    elif args.action == 'reset':
        store(args.view, None)
        result = {'view': args.view, 'theme': None}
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
