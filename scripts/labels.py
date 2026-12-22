#!/usr/bin/env python3
"""Add your likes, dislikes and comments to the traces of a contract.

  add     Labels from the conversation: by item key, or by the number the page showed (--dir run folder).
  import  Labels exported from a local page (labels-<run>.json), or rows read from an Artifact's db.
  collect Labels the pages exported (Tune preferences) into ~/Downloads: imported, then moved out of
          Downloads into the state home. A run does this at its start.
  show    How many items of each list are labelled.

Each label names an item that was traced (memory.traces: true). A view can show lists of several
contracts; every label is routed to the contract its list belongs to.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import read_json, require, state_home  # noqa: E402
import contract as contract_api  # noqa: E402
import history  # noqa: E402
import traces  # noqa: E402


def from_page_numbers(run_dir, labels):
    """Resolve {"n": 3} to the key, list and run the page showed under that number."""
    state = history.load(run_dir)
    page = {str(row['n']): row for row in state.get('page', [])}
    out = []
    for label in labels:
        if 'n' in label and 'key' not in label:
            row = page.get(str(label['n']))
            require(row, f'The page of this run showed no item {label["n"]}')
            label = {**label, 'key': row['key'], 'list': row['list'], 'run': row['run']}
        out.append(label)
    return out


def normalize_rows(document):
    """Labels from a page export ({"labels": [...]}) or db rows ([{"id", "data": {...}}] or flat rows)."""
    rows = document.get('labels') if isinstance(document, dict) else document
    require(isinstance(rows, list), 'Expected {"labels": [...]} or a list of rows')
    out = []
    for row in rows:
        row = row.get('data', row) if isinstance(row, dict) else None
        require(isinstance(row, dict), 'Each label must be an object')
        out.append({k: row.get(k) for k in ('n', 'key', 'list', 'run', 'label', 'comment', 'at') if row.get(k) is not None})
    return out


def route(labels, rejected=None):
    """Group labels by the contract their list belongs to."""
    groups = {}
    for label in labels:
        if rejected is not None and not label.get('list'):
            rejected.append(f'Label for {label.get("key")} names no list')
            continue
        require(label.get('list'), f'Label for {label.get("key")} names no list')
        groups.setdefault(label['list'].split('.')[0], []).append(label)
    return groups


def add(labels, rejected=None):
    """Save labels, each with its contract. Everything is checked before anything is written, so a label that cannot
    be saved stops them all; with a `rejected` list the others are saved and the reasons are added to it."""
    ready = []
    for contract_id, group in route(labels, rejected).items():
        try:
            contract = contract_api.load('contract', contract_id)
        except (ValueError, OSError) as error:
            if rejected is None:
                raise
            rejected += [str(error)] * len(group)
            continue
        ready.append((contract, traces.match_labels(contract, group, rejected=rejected)))
    return {contract['id']: traces.append_labels(contract, rows) for contract, rows in ready}


def downloads():
    return Path(os.environ.get('ATTENTION_DIET_DOWNLOADS') or '~/Downloads').expanduser()


def collect(folder=None):
    """Import every labels-*.json a page exported, and move each imported file out of the folder.
    A file with nothing to import stays where it is and is named in errors; a label that fits no item is named there
    too, while the others in its file are saved."""
    folder = Path(folder).expanduser() if folder else downloads()
    done = state_home() / 'labels' / 'imported'
    result = {'labels': 0, 'files': [], 'errors': []}
    for path in sorted(folder.glob('labels-*.json')) if folder.is_dir() else []:
        try:
            document = read_json(path)
            if not isinstance(document, dict) or document.get('schema') != 'attention-labels/1':
                continue  # not a page export
            rows = normalize_rows(document)
            rejected = []
            added = sum(row['added'] for row in add(rows, rejected).values()) if rows else 0
            require(added or not rejected, '; '.join(dict.fromkeys(rejected)))
            if rejected:
                result['errors'].append({'file': path.name, 'error': f'{len(rejected)} of {len(rows)} labels were not saved: '
                                                                     + '; '.join(dict.fromkeys(rejected))})
        except (ValueError, OSError, KeyError, TypeError) as error:
            result['errors'].append({'file': path.name, 'error': str(error)})
            continue
        done.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.move(str(path), str(done / f'{path.stem}-{int(time.time())}{path.suffix}'))
        result['labels'] += added
        result['files'].append(path.name)
    return result


def show(contract):
    counts = {}
    for (list_key, _), row in traces.labels(contract).items():
        counts.setdefault(list_key, {'like': 0, 'dislike': 0, 'comments': 0})
        counts[list_key][row['label']] += 1
        counts[list_key]['comments'] += bool(row.get('comment'))
    traced = {}
    for row in traces.load(contract):
        traced.setdefault(row['list'], set()).add(row['key'])
    return {k: {'traced': len(v), **counts.get(k, {'like': 0, 'dislike': 0, 'comments': 0})} for k, v in traced.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['add', 'import', 'collect', 'show'])
    parser.add_argument('--folder', help='collect: where the exports are (default ~/Downloads)')
    parser.add_argument('--dir', help='add: the run folder, to resolve page numbers')
    parser.add_argument('--input', help='add/import: JSON file or - for stdin')
    parser.add_argument('--contract', help='show: the contract id')
    args = parser.parse_args()
    try:
        if args.command == 'show':
            result = show(contract_api.load('contract', args.contract))
        elif args.command == 'collect':
            result = collect(args.folder)
        else:
            require(args.input, '--input is required')
            document = json.load(sys.stdin) if args.input == '-' else read_json(args.input)
            rows = normalize_rows(document)
            if args.command == 'add' and args.dir:
                rows = from_page_numbers(args.dir, rows)
            if args.command == 'add':
                for row in rows:
                    if not row.get('list'):  # a bare key: find the list among the traces
                        found = [(c, t) for c in contract_api.listed('contract')
                                 for t in traces.load(contract_api.load('contract', c)) if t['key'] == row.get('key')]
                        require(found, f'No trace of {row.get("key")}')
                        lists = sorted({t['list'] for _, t in found})
                        require(len(lists) == 1, f'{row.get("key")} was judged in several streams; name one as list: ' + ', '.join(lists))
                        row['list'] = lists[0]
            result = add(rows)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
