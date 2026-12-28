"""The interfaces: the ways to read a feed, and the template behind each.

An interface is how you read (structure and controls); a theme is how it looks. A view names an
interface by ID. interfaces/catalog.json says where each can be shown and which template draws it there.
Views that name a template instead keep working, and a template of your own is still `custom`.

An interface of your own is a folder in the config home, interfaces/<id>/, with interface.json (its name) and
layout.html. The layout holds only what is its own; interfaces/runtime/ is the page and the behaviour around it.
"""
import argparse
import base64
import json
from pathlib import Path
import re

import shutil

from common import PLUGIN, home, read_json, require, write_json
import validation

TARGETS = {'html': 'a local page', 'artifact': 'a claude.ai page', 'server': 'the live feed'}


def catalog():
    return validation.validate(read_json(PLUGIN / 'interfaces/catalog.json'), 'interfaces.schema.json')


ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')


def folder(ident):
    require(ID.fullmatch(ident), f'Not an interface ID: {ident}')
    return home() / 'interfaces' / ident


def own(ident):
    """The catalog entry of an interface of your own."""
    path = folder(ident)
    entry = validation.validate(read_json(path / 'interface.json'), 'interface.schema.json')
    require(entry['id'] == ident, f'{path / "interface.json"}: the id must be the name of its folder, {ident}')
    require((path / 'layout.html').is_file(), f'The interface {ident} has no layout.html in {path}')
    return {'name': entry['name'], 'description': entry['description'], 'themes': entry.get('themes', True),
            'pages': [{'target': 'server', 'template': 'own:' + ident}]}


def known():
    """The plugin's interfaces, then your own. One that cannot be read is left out here; using it says why."""
    out = catalog()
    base = home() / 'interfaces'
    for path in sorted(base.iterdir()) if base.is_dir() else ():
        if ID.fullmatch(path.name) and path.name not in out and (path / 'interface.json').is_file():
            try:
                out[path.name] = own(path.name)
            except (ValueError, OSError):
                continue
    return out


def entry_of(ident):
    listed = known()
    if ident not in listed and ID.fullmatch(ident) and (folder(ident) / 'interface.json').is_file():
        return own(ident)  # says what is wrong with it
    require(ident in listed, f'Unknown interface {ident}. Choose one of: ' + ', '.join(listed))
    return listed[ident]


def wired(view):
    """The view with the template its interface uses for this target and feedback; any other view unchanged."""
    if 'interface' not in view:
        return view
    ident, target = view['interface'], view.get('target', 'html')
    entry = entry_of(ident)
    pages = [p for p in entry['pages'] if p['target'] == target]
    targets = dict.fromkeys(p['target'] for p in entry['pages'])
    require(pages, f'The {entry["name"]} interface cannot be shown with target {target}. Set target to: ' + ', '.join(targets))
    feedback = (view.get('feedback') or {}).get('enabled', False)
    page = next((p for p in pages if p.get('feedback', feedback) == feedback), None)
    require(page, f'The {entry["name"]} interface has no feedback buttons' if feedback
            else f'The {entry["name"]} interface needs feedback turned on')
    template = page['template']
    chosen = {'template': 'custom', 'template_path': template} if template.startswith(('plugin:', 'own:')) else {'template': template}
    return {**{k: v for k, v in view.items() if k != 'interface'}, **chosen}


def name_of(view):
    """The ID of the interface a view shows, also for a view that names one of its templates; None for your own."""
    if 'interface' in view:
        return view['interface']
    template = view['template_path'] if view['template'] == 'custom' else view['template']
    return next((ident for ident, entry in known().items() if any(p['template'] == template for p in entry['pages'])), None)


def listing():
    return {ident: {'name': entry['name'], 'description': entry['description'],
                    'targets': {t: TARGETS[t] for t in dict.fromkeys(p['target'] for p in entry['pages'])},
                    'feedback': any(p['target'] == 'server' or p.get('feedback', True) for p in entry['pages']),
                    'themes': entry.get('themes', True), 'yours': entry['pages'][0]['template'].startswith('own:')}
            for ident, entry in known().items()}


INCLUDE = re.compile(r'^/\*@include (parts/[a-z0-9-]+\.(?:css|js))\*/$', re.M)


ASSET = re.compile(r'url\((plugin:|\./)([A-Za-z0-9/_-]+\.(woff2|png|jpg|webp|svg))\)')
ASSET_TYPES = {'woff2': 'font/woff2', 'png': 'image/png', 'jpg': 'image/jpeg', 'webp': 'image/webp', 'svg': 'image/svg+xml'}
# A bundled file that got a new name, for interfaces readers made before.
RENAMED = {'newspaper/fonts/plex-sans.woff2': 'newspaper/fonts/attention-sans.woff2'}


def with_assets(own, folder):
    """Fonts and pictures an interface names in its CSS, put inside the page, which loads nothing from the network:
    url(./name.woff2) beside the file, url(plugin:newspaper/fonts/attention-sans.woff2) from the plugin's interfaces."""
    def inline(match):
        base = (PLUGIN / 'interfaces' if match.group(1) == 'plugin:' else Path(folder)).resolve()
        name = RENAMED.get(match.group(2), match.group(2)) if match.group(1) == 'plugin:' else match.group(2)
        path = (base / name).resolve()
        require(base in path.parents and path.is_file(), f'The interface names a file that is not there: {match.group(2)}')
        return f'url(data:{ASSET_TYPES[match.group(3)]};base64,{base64.b64encode(path.read_bytes()).decode()})'
    return ASSET.sub(inline, own)


def on_runtime(own):
    """A whole template from an interface that holds only its layout: the shared page and runtime around it.
    Dollar signs are doubled, so the interface can use JavaScript template literals."""
    folder = PLUGIN / 'interfaces' / 'runtime'
    page = re.sub(r'/\*@runtime (runtime\.(?:css|js))\*/',
                  lambda m: (folder / m.group(1)).read_text().replace('$', '$$'), (folder / 'page.html').read_text())
    return page.replace('<!--@interface-->', own.replace('$', '$$'))


def whole(text):
    """Whether a template is a whole page; a layout names neither the page nor the data block."""
    return bool(re.search(r'<html|\$data', text))


def template_text(path):
    """A template as the page is built from it. A large one keeps its style and script in parts beside it,
    each with one job, and names them on lines of their own; they are joined here, so a page is still one file."""
    path = Path(path)
    if not whole(path.read_text()):
        return on_runtime(with_assets(path.read_text(), path.parent))
    if PLUGIN not in path.resolve().parents:
        return path.read_text()  # a template of your own is used as written
    return INCLUDE.sub(lambda m: (path.parent / m.group(1)).read_text()[:-1], path.read_text())


def use(ident, view_id):
    """Show an installed view through another interface. Its streams, sections and theme stay."""
    import contract  # noqa: E402  (only needed to change a view)
    with contract.edit_lock():
        view = contract.load('view', view_id)
        changed = {**{k: v for k, v in view.items() if k not in ('template', 'template_path')}, 'interface': ident}
        result = contract.install_document('view', changed)
        if result['changes']:
            contract.log_change('view', view_id, None, f'Interface: {ident}', result['changes'])
    return {'view': view_id, 'interface': ident, 'before': name_of(view)}


def layout_of(ident):
    """The layout an interface draws the live feed with; None when it is a whole page of its own."""
    template = next((p['template'] for p in entry_of(ident)['pages'] if p['target'] == 'server'), '')
    if template.startswith('own:'):
        return folder(ident) / 'layout.html'
    path = PLUGIN / 'interfaces' / template[len('plugin:'):] / 'template.html'
    return path if template and whole(path.read_text()) is False else None


def new(ident, source=None, name=None):
    """A folder for an interface of your own, from the bare starter or a copy of another one."""
    path = folder(ident)
    require(ident not in catalog() and not path.exists(), f'The interface {ident} already exists. Choose another ID.')
    layout = layout_of(source) if source else PLUGIN / 'interfaces' / 'runtime' / 'starter' / 'layout.html'
    require(layout, f'{source} is a page of its own, not a layout. Start from: '
                    + ', '.join(i for i in known() if layout_of(i)) + ', or leave out --from')
    path.parent.mkdir(parents=True, exist_ok=True)
    if source and (layout.parent / 'interface.json').is_file():
        shutil.copytree(layout.parent, path)  # with its fonts and pictures
    else:
        path.mkdir()
        shutil.copyfile(layout, path / 'layout.html')
    entry = entry_of(source) if source else read_json(layout.parent / 'interface.json')
    write_json(path / 'interface.json', {
        'schema': 'attention-interface/1', 'id': ident, 'name': name or ident.replace('-', ' ').replace('_', ' ').title()[:40],
        'description': entry['description'], 'themes': entry.get('themes', True)})
    return {'interface': ident, 'layout': str(path / 'layout.html'), 'about': str(path / 'interface.json'),
            'next': ['Set the description, and "themes": false for a look of its own, in interface.json',
                     f'start.py interface check {ident}', f'start.py preview builder --interface {ident}',
                     f'start.py interface use {ident} --view VIEW']}


def main():
    parser = argparse.ArgumentParser(description='The ways to read a feed.', prog='start.py interface')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('list', help='describe them')
    switch = commands.add_parser('use', help='show an installed view through another interface')
    switch.add_argument('id')
    switch.add_argument('--view', required=True, help='a view ID, from contract.py list')
    make = commands.add_parser('new', help='start an interface of your own')
    make.add_argument('id')
    make.add_argument('--from', dest='source', metavar='ID', help='copy this one; without it, working controls and no look')
    make.add_argument('--name')
    look = commands.add_parser('check', help='draw one with awkward feeds, try its controls and take pictures')
    look.add_argument('id')
    look.add_argument('--shots', metavar='FOLDER', help='where the pictures go (default: a new temporary folder)')
    args = parser.parse_args()
    if args.action == 'check':
        import interface_check  # noqa: E402  (it needs the preview, which needs this module)
        result = interface_check.check(args.id, args.shots)
        print(json.dumps(result, indent=2))
        raise SystemExit(1 if result['problems'] else 0)
    done = {'list': listing, 'use': lambda: use(args.id, args.view), 'new': lambda: new(args.id, args.source, args.name)}
    print(json.dumps(done[args.action](), indent=2))
