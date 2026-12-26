#!/usr/bin/env python3
"""The computer's part of a feed that lives in a claude.ai page: read the streams a page cannot, judge them by the
page's rules, and make one package the page takes in.

    page_check.py --user ID --state DOCS.json [MORE.json ...] --out FOLDER

DOCS.json holds the documents of the page's collection data/users/ID/feed/files as Claude saved them (db_list, as_file;
one file for each page of the listing, or a folder of them). The package is written as documents for the collection
`inbox` beside it, one JSON file each. It only adds documents: it never touches the page's rules or ratings. Claude (Haiku, through the signed-in `claude` command) judges, with the questions the page asks.
"""
import argparse
import concurrent.futures
import datetime
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

Pool = concurrent.futures.ThreadPoolExecutor  # page/host.py replaces the name for the plugin's own modules
PART = 60000  # characters of one document, as in page/app.js
MOST_CALLS = 60
OWN = dict(os.environ)  # page/host.py gives the plugin another home; Claude keeps this one
PAGE_HOME = '/home/reader'
ROOT = Path(__file__).resolve().parents[1]


def saved_rows(paths):
    files = [f for p in map(Path, paths) for f in (sorted(p.rglob('*.json')) if p.is_dir() else [p])]
    return [row for f in files for row in documents(f.read_text(encoding='utf-8'))]


def documents(text):
    """The documents of a saved listing: one JSON object, a JSON list, or one object per line."""
    try:
        value = json.loads(text)
        rows = value.get('docs', [value]) if isinstance(value, dict) else value
    except ValueError:
        rows = [json.loads(line) for line in text.splitlines() if line.strip().startswith('{')]
    return [row.get('data', row) for row in rows]


def assembled(rows):
    """The feed these documents hold: its files, path -> text, and its generation."""
    sys.path.insert(0, str(ROOT / 'page'))
    import shelf
    kept = shelf.Shelf()
    kept.load(rows)
    return kept.files, kept.gen


def command():
    """Claude Code's own program: the one on the path, or the one this session runs in (the desktop app brings its own)."""
    found = shutil.which('claude', path=OWN.get('PATH')) or OWN.get('CLAUDE_CODE_EXECPATH')
    if not found:
        raise ValueError('The claude command was not found, and it judges the stories. Install Claude Code, then try again')
    return found


def claude(prompt):
    done = subprocess.run([command(), '-p', '--model', 'haiku', '--tools', '', '--safe-mode', '--no-session-persistence'],
                          input=prompt, capture_output=True, text=True, timeout=180, cwd=tempfile.gettempdir(), env=OWN)
    found = re.search(r'\[.*\]', done.stdout, re.S)
    return json.loads(found[0]) if found else None


def judge(prompt, ask):
    for _ in range(2):
        try:
            rows = ask(prompt)
            if rows is not None:
                return rows
        except (json.JSONDecodeError, OSError, subprocess.SubprocessError):
            pass
    return None  # held as unanswered and asked again at the next check


def load_host(home):
    """page/host.py on this computer, with `home` as the reader's. It changes the plugin's modules for good: one per process."""
    os.environ.update(ATTENTION_PLUGIN=str(ROOT), ATTENTION_READER=home, ATTENTION_COMPUTER='1')
    spec = importlib.util.spec_from_file_location('host', ROOT / 'page' / 'host.py')
    host = importlib.util.module_from_spec(spec)
    sys.modules['host'] = host
    spec.loader.exec_module(host)
    return host


def read_once(feed):
    """The step runs again with each round of answers; a feed is read once."""
    pages, download = {}, feed.download

    def once(url, opener=None):
        if url not in pages:
            try:
                pages[url] = download(url, opener)
            except (ValueError, OSError) as error:
                pages[url] = error
        if isinstance(pages[url], Exception):
            raise pages[url]
        return pages[url]
    feed.download = once


def check(saved, generation=0, ask=claude):
    """One check of the page's files `saved`: (the package, what it did)."""
    if not any(path.endswith('/runs/mine.json') for path in saved):
        raise ValueError('This page holds no feed yet: set it up there first')
    began = time.time()
    with tempfile.TemporaryDirectory() as folder:
        home = os.path.realpath(folder)
        host = load_host(home)
        host.restore(json.dumps({path.replace(PAGE_HOME, home): text.replace(PAGE_HOME, home) for path, text in saved.items()}))
        before, known = host.files(), host.helper()
        import feed
        read_once(feed)
        today, calls = datetime.date.today().isoformat(), 0
        while True:
            got = json.loads(host.step('check', json.dumps({'search': False}), began, today))
            if 'error' in got:
                raise ValueError(got['error'])
            if 'done' in got:
                break
            jobs = got['need']['judge']
            calls += len(jobs)
            if calls > MOST_CALLS:
                raise ValueError('Too many questions for one check')
            with Pool(4) as pool:
                for job, rows in zip(jobs, pool.map(lambda job: judge(job['prompt'], ask), jobs)):
                    host.step('answered', json.dumps({'jobs': job['jobs'], 'rows': rows}), began, today)
        done, package = got['done'], {**host.pack(before), 'feed': generation}
        last = (known or {}).get('last_rating')
        titles = {t['key']: t['title'] for t in host.traces.load(host.contract_api.load('contract', host.ID))}
        rated = [{**r, 'title': titles.get(r['key'])} for r in host.ratings() if not last or r['at'] > last]
        package = json.loads(json.dumps(package).replace(home, PAGE_HOME))
    return package, {'lists': {k: v for k, v in done['lists'].items() if v.get('reason') != host.refresh_api.NEEDS_AGENT},
                     'looked_at': sum(v.get('looked_at') or 0 for v in done['lists'].values()), 'kept': done['kept'],
                     'stories': stories(package), 'notices': done['notices'], 'claude_calls': calls,
                     'seconds': round(time.time() - began), 'new_ratings': rated}


def stories(package, most=8):
    """The stories this check adds to the feed, for the reply."""
    rows = [json.loads(line) for line in package['traces'].splitlines()]
    return [{key: row.get(key) for key in ('title', 'url', 'reason')} for row in rows if row.get('kept')][:most]


def write(package, out, user='me'):
    """The package as documents for the inbox of `user`: what to write, for db_write_files."""
    out.mkdir(parents=True, exist_ok=True)
    text = json.dumps(package, ensure_ascii=False)
    count, writes = -(-len(text) // PART), []
    for i in range(count):
        path = out / f'{package["id"]}@{i}.json'
        path.write_text(json.dumps({'package': package['id'], 'i': i, 'count': count, 'text': text[i * PART:(i + 1) * PART]},
                                   ensure_ascii=False), encoding='utf-8')
        writes.append({'op': 'set', 'path': f'data/users/{user}/feed/inbox/{path.stem}', 'file_path': str(path.resolve())})
    return writes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--user', required=True, help='the reader\'s id in the page\'s database (db_whoami)')
    parser.add_argument('--state', required=True, nargs='+', help='the saved listing of the page\'s files collection')
    parser.add_argument('--out', required=True, help='a folder for the documents to write')
    args = parser.parse_args()
    try:
        if not re.fullmatch(r'[\w-]+', args.user):
            raise ValueError('The user id is one word, as db_whoami gives it')
        command()
        package, done = check(*assembled(saved_rows(args.state)))
        done['write'] = write(package, Path(args.out), args.user)
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(done, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
