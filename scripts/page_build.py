#!/usr/bin/env python3
"""The files of a feed that lives in a claude.ai page: the page, the plugin it runs, and Python for the browser.

    page_build.py build --out FOLDER [--python FOLDER]
    page_build.py python --out FOLDER

claude.ai lets a page load scripts from a CDN but data only from its own files, so Python's three data files go beside
the page. They are downloaded once and checked against the hashes below; --python names a folder that has them.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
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


def build(out, have=None, fetch=download):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    made = python(out / 'python', have, fetch)
    for name in PAGE:
        shutil.copyfile(ROOT / 'page' / name, out / name)
    (out / 'plugin.json').write_text(json.dumps(plugin(), ensure_ascii=False), encoding='utf-8')
    made += [out / name for name in (*PAGE, 'plugin.json')]
    return {'files': [{'as': p.relative_to(out).as_posix(), 'path': str(p)} for p in made], 'capabilities': CAPABILITIES}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest='command', required=True)
    one = commands.add_parser('build', help='every file of the page, and the capabilities it declares')
    one.add_argument('--out', required=True)
    one.add_argument('--python', help='a folder that already holds the three Python files')
    commands.add_parser('python', help='only the Python files').add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        done = build(args.out, args.python) if args.command == 'build' else {'files': [str(p) for p in python(Path(args.out).resolve())]}
    except (ValueError, OSError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(done, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
