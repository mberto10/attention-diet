"""The interfaces: the ways to read a feed, and the template behind each.

An interface is how you read (structure and controls); a theme is how it looks. A view names an
interface by ID. interfaces/catalog.json says where each can be shown and which template draws it there.
Views that name a template instead keep working, and a template of your own is still `custom`.
"""
import argparse
import base64
import json
from pathlib import Path
import re

from common import PLUGIN, read_json, require
import validation

TARGETS = {'html': 'a local page', 'artifact': 'a claude.ai page', 'server': 'the live feed'}


def catalog():
    return validation.validate(read_json(PLUGIN / 'interfaces/catalog.json'), 'interfaces.schema.json')


def wired(view):
    """The view with the template its interface uses for this target and feedback; any other view unchanged."""
    if 'interface' not in view:
        return view
    known = catalog()
    ident, target = view['interface'], view.get('target', 'html')
    require(ident in known, f'Unknown interface {ident}. Choose one of: ' + ', '.join(known))
    entry = known[ident]
    pages = [p for p in entry['pages'] if p['target'] == target]
    targets = dict.fromkeys(p['target'] for p in entry['pages'])
    require(pages, f'The {entry["name"]} interface cannot be shown with target {target}. Set target to: ' + ', '.join(targets))
    feedback = (view.get('feedback') or {}).get('enabled', False)
    page = next((p for p in pages if p.get('feedback', feedback) == feedback), None)
    require(page, f'The {entry["name"]} interface has no feedback buttons' if feedback
            else f'The {entry["name"]} interface needs feedback turned on')
    template = page['template']
    chosen = {'template': 'custom', 'template_path': template} if template.startswith('plugin:') else {'template': template}
    return {**{k: v for k, v in view.items() if k != 'interface'}, **chosen}


def name_of(view):
    """The ID of the interface a view shows, also for a view that names one of its templates; None for your own."""
    if 'interface' in view:
        return view['interface']
    template = view['template_path'] if view['template'] == 'custom' else view['template']
    return next((ident for ident, entry in catalog().items() if any(p['template'] == template for p in entry['pages'])), None)


def listing():
    return {ident: {'name': entry['name'], 'description': entry['description'],
                    'targets': {t: TARGETS[t] for t in dict.fromkeys(p['target'] for p in entry['pages'])},
                    'feedback': any(p['target'] == 'server' or p.get('feedback', True) for p in entry['pages'])}
            for ident, entry in catalog().items()}


INCLUDE = re.compile(r'^/\*@include (parts/[a-z0-9-]+\.(?:css|js))\*/$', re.M)


ASSET = re.compile(r'url\((plugin:|\./)([A-Za-z0-9/_-]+\.(woff2|png|jpg|webp|svg))\)')
ASSET_TYPES = {'woff2': 'font/woff2', 'png': 'image/png', 'jpg': 'image/jpeg', 'webp': 'image/webp', 'svg': 'image/svg+xml'}


def with_assets(own, folder):
    """Fonts and pictures an interface names in its CSS, put inside the page, which loads nothing from the network:
    url(./name.woff2) beside the file, url(plugin:newspaper/fonts/plex-sans.woff2) from the plugin's interfaces."""
    def inline(match):
        base = (PLUGIN / 'interfaces' if match.group(1) == 'plugin:' else Path(folder)).resolve()
        path = (base / match.group(2)).resolve()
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


def template_text(path):
    """A template as the page is built from it. A large one keeps its style and script in parts beside it,
    each with one job, and names them on lines of their own; they are joined here, so a page is still one file."""
    path = Path(path)
    if not re.search(r'<html|\$data', path.read_text()):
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


def main():
    parser = argparse.ArgumentParser(description='The ways to read a feed.', prog='start.py interface')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('list', help='describe them')
    switch = commands.add_parser('use', help='show an installed view through another interface')
    switch.add_argument('id')
    switch.add_argument('--view', required=True, help='a view ID, from contract.py list')
    args = parser.parse_args()
    print(json.dumps(listing() if args.action == 'list' else use(args.id, args.view), indent=2))
