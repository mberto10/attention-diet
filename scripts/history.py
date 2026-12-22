#!/usr/bin/env python3
"""Run history: the run folders, which every other module reads through here.

  list     How many run folders a run definition has, from when to when, and how much room they take.
  archive  Move run folders older than --older-than days (at least 30) to runs-archive, beside runs.
           Nothing is deleted, and nothing here runs on its own.

One run is one folder, <state home>/runs/<UTC stamp>-<run id or view id>[-refresh], holding state.json:

  run, view, contracts, sources   the definitions as they were when the run started
  started, budget, charged_micro  when it began, what it may spend and what it spent
  lists                           per stream: status, records (every judged item with its scores,
                                  decision and reason), coverage, checked_at, charged_micro
  notices, lines                  what was not read, and the line written per kept item
  test, rendered, refresh         a test run; a finished run; 'done' for a finished Refresh, 'agent' for one a chat
                                  is still making
  agent_only                      a Refresh made from a chat: only the streams an agent reads

pipeline.py writes it; the feed, usage, the contract view, the feedback preview and the benchmark
read it. A finished folder is never rewritten, so a long-lived reader (the feed server) keeps what
it parsed: a folder is read again only when its file changed. What `run_states` returns is
therefore shared and read-only; copy before changing anything.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import read_json, require, state_home, write_json  # noqa: E402

FILE = 'state.json'
ARCHIVE_MIN_DAYS = 30  # the feed's window and its pinned requests reach back less than this
_parsed = {}           # path -> ((mtime_ns, size), state)
_lock = threading.Lock()


def runs_dir():
    return state_home() / 'runs'


def archive_dir():
    return state_home() / 'runs-archive'


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def save(state):
    write_json(Path(state['dir']) / FILE, state)


def claim(name):
    """A folder of its own for one run: two runs started in the same second never share one."""
    runs_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    folder, n = runs_dir() / name, 1
    while True:
        try:
            folder.mkdir(mode=0o700)
            return folder
        except FileExistsError:
            folder, n = runs_dir() / f'{name}-{n}', n + 1


@contextmanager
def locked(folder):
    """One writer at a time for a run's state: agents hand over several lists at once, and each reads, changes and
    writes the whole state."""
    import fcntl
    folder = Path(folder).expanduser()
    require((folder / FILE).is_file(), f'No run state in {folder}')
    with open(folder / '.lock', 'w') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def load(folder):
    return read_json(Path(folder).expanduser() / FILE)


def _states():
    """Every readable state.json, parsed once per version of its file."""
    found = {}
    for path in sorted(runs_dir().glob('*/' + FILE)):
        try:
            info = path.stat()
            version = (info.st_mtime_ns, info.st_size)
            with _lock:
                cached = _parsed.get(path)
            if not cached or cached[0] != version:
                cached = (version, read_json(path))
            found[path] = cached
        except (ValueError, OSError):
            continue
    with _lock:
        _parsed.clear()
        _parsed.update(found)
    return [(path, state) for path, (_, state) in found.items()]


def run_states(run_id):
    """The finished, non-test run folders of one run definition, oldest first. Shared: read, never change."""
    states = []
    for path, state in _states():
        finished = state.get('rendered') or state.get('refresh') == 'done'  # a scheduled run, or a completed Refresh
        if (state.get('run') or {}).get('id') == run_id and finished and not state.get('test'):
            states.append(dict(state, name=path.parent.name))
    return sorted(states, key=lambda s: (s['started'], s['name']))


def _size(folder):
    return sum(f.stat().st_size for f in folder.rglob('*') if f.is_file())


def listed(run_id=None):
    rows = {}
    for path, state in _states():
        ident = (state.get('run') or {}).get('id') or ('test' if state.get('test') else state['view']['id'])
        if run_id and ident != run_id:
            continue
        row = rows.setdefault(ident, {'run': ident, 'folders': 0, 'first': None, 'last': None, 'bytes': 0})
        row['folders'] += 1
        row['bytes'] += _size(path.parent)
        row['first'] = min(row['first'] or state['started'], state['started'])
        row['last'] = max(row['last'] or state['started'], state['started'])
    for row in rows.values():
        row['first'], row['last'] = (datetime.fromtimestamp(row[k], timezone.utc).isoformat(timespec='seconds') for k in ('first', 'last'))
    return {'dir': str(runs_dir()), 'runs': sorted(rows.values(), key=lambda r: r['run'])}


def archive(older_than_days, run_id=None, now=None):
    """Move run folders that started more than `older_than_days` ago to runs-archive. The feed, usage and the
    feedback preview no longer count them; traces and labels live with the contract's memory and stay."""
    require(type(older_than_days) is int and older_than_days >= ARCHIVE_MIN_DAYS,
            f'--older-than is a whole number of days, at least {ARCHIVE_MIN_DAYS}: the feed still reads newer runs')
    cutoff = (time.time() if now is None else now) - older_than_days * 86400
    moved = []
    for path, state in _states():
        ident = (state.get('run') or {}).get('id')
        if state['started'] >= cutoff or (run_id and ident != run_id):
            continue
        target = archive_dir() / path.parent.name
        require(not target.exists(), f'{target} exists already')
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.move(str(path.parent), str(target))
        moved.append(path.parent.name)
    return {'archived': len(moved), 'to': str(archive_dir()), 'folders': moved}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['list', 'archive'])
    parser.add_argument('--run', help='only the folders of this run definition')
    parser.add_argument('--older-than', type=int, help='archive: days')
    args = parser.parse_args()
    try:
        if args.command == 'list':
            result = listed(args.run)
        else:
            require(args.older_than is not None, '--older-than is required')
            result = archive(args.older_than, args.run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
