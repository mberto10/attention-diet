#!/usr/bin/env python3
"""The files of a feed that lives in a claude.ai page: the page, the plugin it runs, and Python for the browser.

    page_build.py show
    page_build.py build --out FOLDER [--python FOLDER] [--all]
    page_build.py created --url URL --out FOLDER [--version ID] [--replace]
    page_build.py python --out FOLDER

claude.ai lets a page load scripts from a CDN but data only from its own files, so Python's three data files go beside
the page. They are downloaded once and checked against the hashes below; --python names a folder that has them.
`created` remembers the reader's page in page.json in the config home, so that the next build holds only what changed.
One page is remembered; --version is the version id claude.ai gave it, to notice a change made elsewhere.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import urllib.request

import common

ROOT = Path(__file__).resolve().parents[1]
VERSION = '314.0.8'  # Pyodide; page/app.js loads its script in the same version
SOURCE = f'https://cdn.jsdelivr.net/npm/pyodide@{VERSION}/'
PYTHON = {  # as npm published them
    'pyodide-lock.json': '5dc2fc119108bc148c7457dc86e7675b5c87e1cafd420b9c34c1eaef7b36c010',
    'python_stdlib.zip': '2bd3394a145bfbbe5bbc9d9d6ab9136abbb986c6fef6c142b3a2962227aa5c28',
    'pyodide.asm.wasm': 'e14d49ceca9b4a0e274ea918f3a898de2d3880b6e5573a6cfe1a2267ecc70329',
}
PAGE = ('index.html', 'app.js', 'host.py', 'shelf.py')
FOLDERS = ('scripts', 'schemas', 'sources', 'templates', 'interfaces/feed')
SINGLE = ('presets/catalog.json', 'interfaces/catalog.json')
KINDS = {'.py', '.json', '.html', '.css', '.js'}
CAPABILITIES = {'sample': {'webSearch': True}, 'db': {}, 'user': {}}


def plugin():
    """The plugin's own files that run in the page, path -> text."""
    paths = [p for folder in FOLDERS for p in sorted((ROOT / folder).rglob('*'))
             if p.is_file() and p.suffix in KINDS and '__pycache__' not in p.parts]
    return {p.relative_to(ROOT).as_posix(): p.read_text(encoding='utf-8') for p in paths + [ROOT / name for name in SINGLE]}


def download(url):
    with urllib.request.urlopen(url, timeout=120, context=common.tls_context()) as answer:
        return answer.read()


def python(out, have=None, fetch=download):
    """Python's data files in `out`, each with the published hash. `have` is a folder that may hold them already."""
    out.mkdir(parents=True, exist_ok=True)
    for name, expected in PYTHON.items():
        found = next((p for p in (out / name, *([Path(have) / name] if have else [])) if p.is_file()), None)
        common.require(found or not have, f'{have} has no {name}')
        content = found.read_bytes() if found else fetch(SOURCE + name)
        common.require(hashlib.sha256(content).hexdigest() == expected, f'{name} is not the published file of Pyodide {VERSION}')
        if found != out / name:
            (out / name).write_bytes(content)
    return sorted(out / name for name in PYTHON)


def contents():
    """The page's own files, name -> bytes, and the hash of every file it is served with."""
    own = {name: (ROOT / 'page' / name).read_bytes() for name in PAGE}
    own['plugin.json'] = json.dumps(plugin(), ensure_ascii=False).encode('utf-8')
    return own, {**{f'python/{name}': value for name, value in PYTHON.items()},
                 **{name: hashlib.sha256(data).hexdigest() for name, data in own.items()}}


def record():
    return common.home() / 'page.json'


def show():
    """The reader's page as `created` remembered it, and whether this plugin would build another one."""
    if not record().is_file():
        return {'url': None}
    kept, (_, hashes) = common.read_json(record()), contents()
    return {'url': kept['url'], 'version': kept.get('version'), 'current': kept['files'] == hashes}


def build(out, have=None, fetch=download, everything=False):
    """The files the reader's page does not have yet; all of them for a new page."""
    kept = {} if everything or not record().is_file() else common.read_json(record())
    out, (own, hashes) = Path(out).resolve(), contents()
    there = kept.get('files', {})
    names = [name for name, value in hashes.items() if there.get(name) != value]
    out.mkdir(parents=True, exist_ok=True)
    if any(name.startswith('python/') for name in names):
        python(out / 'python', have, fetch)
    for name in names:
        if name in own:
            (out / name).write_bytes(own[name])
    return {'url': kept.get('url'), 'files': [{'as': name, 'path': str(out / name)} for name in names],
            'remove': sorted(set(there) - set(hashes)), 'capabilities': CAPABILITIES}


def created(url, out, version=None, replace=False):
    """Remember the page at `url`, which now has what `build` put in `out`."""
    common.require(re.fullmatch(r'https://claude\.ai/[\w./-]*artifact/[\w-]+', url), 'Give the page\'s own link, https://claude.ai/artifact/…')
    own, hashes = contents()
    kept = common.read_json(record()) if record().is_file() else {}
    common.require(replace or kept.get('url') in (None, url), f'This computer remembers another page, {kept.get("url")}. With --replace it forgets that one')
    there = kept.get('files', {}) if kept.get('url') == url else {}
    for name, value in hashes.items():
        path = Path(out) / name
        have = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else there.get(name)
        common.require(have == value, f'{name} is not what this plugin builds: build again and update the page with it')
    common.write_json(record(), {'url': url, 'version': version, 'files': hashes})
    return show()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    one = commands.add_parser('build', help='every file of the page, and the capabilities it declares')
    one.add_argument('--out', required=True)
    one.add_argument('--python', help='a folder that already holds the three Python files')
    one.add_argument('--all', action='store_true', help='every file, for a new page')
    commands.add_parser('show', help="the reader's page, and whether it is up to date")
    one = commands.add_parser('created', help='remember the page that was created or updated')
    one.add_argument('--url', required=True)
    one.add_argument('--out', required=True, help='the folder that was built')
    one.add_argument('--version', help='the version id that claude.ai gave it')
    one.add_argument('--replace', action='store_true', help='forget the page remembered before')
    commands.add_parser('python', help='only the Python files').add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'build':
            done = build(args.out, args.python, everything=args.all)
        elif args.command == 'python':
            done = {'files': [str(p) for p in python(Path(args.out).resolve())]}
        else:
            done = show() if args.command == 'show' else created(args.url, args.out, args.version, args.replace)
    except (ValueError, OSError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(done, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
