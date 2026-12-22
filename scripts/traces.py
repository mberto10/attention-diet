"""Traces and labels: what was judged, and what you thought of it.

With `memory.traces: true`, every run appends one trace per judged item to
<memory dir>/traces/traces.jsonl: the item, the list, the contract revision, the classifier as it
was asked (stored once per version in classifiers.json, keyed by digest), the model's answers, the
scores and the decision, or the sort rule that decided it. Traces are never rewritten.

Labels live beside them in labels.jsonl: like or dislike, an optional comment, and the item and run
they refer to. The latest label for an item in a list wins; clear withdraws it. Labels are explicit judgements; nothing
here learns from clicks or changes a contract.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import digest, read_json, require, write_json  # noqa: E402

LABELS = {'like', 'dislike', 'clear'}  # clear withdraws an earlier label
COMMENT_LIMIT = 500


def folder(contract):
    return Path(contract['memory']['directory']).expanduser() / 'traces'


def enabled(contract):
    return bool(contract['memory'].get('traces'))


def _append(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(path, 'a') as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + '\n')
    path.chmod(0o600)


def _read_lines(path):
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text().split('\n') if line.strip()]


def write(contract, sources, run_id, records, offered=(), now=None):
    """Append the run's judged records of this contract. `offered` are keys shown for labelling."""
    base = folder(contract)
    snapshots_path = base / 'classifiers.json'
    snapshots = read_json(snapshots_path) if snapshots_path.is_file() else {}
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec='seconds')
    rows = []
    for r in records:
        thread = contract['coverage_threads'][r['list'].split('.')[1]]
        snapshot_id = None
        if r.get('classifier'):
            snapshot = {'classifier': contract['classifiers'][r['classifier']],
                        'content': sources[thread['source']]['content']}
            snapshot_id = digest(snapshot)[:16]
            snapshots.setdefault(snapshot_id, snapshot)
        rows.append({'run': run_id, 'at': stamp, 'contract': contract['id'], 'revision': contract['revision'],
                     'list': r['list'], 'key': r['key'], 'identifier': r.get('identifier'), 'url': r.get('url'),
                     'title': r.get('title'), 'author': r.get('author'), 'published': r.get('published'),
                     'text': r.get('text'), 'via': r.get('via'), 'engagement': r.get('engagement'), 'classifier': r.get('classifier'),
                     'classifier_version': snapshot_id, 'model': r.get('model'), 'answers': r.get('answers'),
                     'scores': r.get('scores'), 'kept': r['kept'], 'reason': r['reason'], 'held': r.get('held'),
                     'rank': r.get('rank'), 'sorted': r.get('sorted'), 'shown': r['key'] in offered})
    if rows:
        _append(base / 'traces.jsonl', rows)
        write_json(snapshots_path, snapshots)
    return {'path': str(base / 'traces.jsonl'), 'added': len(rows)}


def load(contract, list_key=None):
    rows = _read_lines(folder(contract) / 'traces.jsonl')
    return [r for r in rows if list_key is None or r['list'] == list_key]


def classifier_versions(contract):
    path = folder(contract) / 'classifiers.json'
    return read_json(path) if path.is_file() else {}


def add_labels(contract, labels, now=None):
    """Append labels that refer to traced items; each needs key, label and, when ambiguous, run or list."""
    return append_labels(contract, match_labels(contract, labels, now))


def append_labels(contract, rows):
    if rows:
        _append(folder(contract) / 'labels.jsonl', rows)
    return {'path': str(folder(contract) / 'labels.jsonl'), 'added': len(rows)}


def match_labels(contract, labels, now=None, rejected=None):
    """The rows for these labels, each matched to its trace; writes nothing. A label that matches none is an error,
    or is added to `rejected` when that list is given."""
    require(isinstance(labels, list) and labels, 'Supply a nonempty list of labels')
    traced = load(contract)
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec='seconds')
    rows = []
    for label in labels:
        if rejected is not None and not (isinstance(label, dict) and label.get('label') in LABELS):
            rejected.append('A label is not like, dislike or clear')
            continue
        require(isinstance(label, dict) and label.get('label') in LABELS, 'Each label needs label: like, dislike or clear')
        matches = [t for t in traced if t['key'] == label.get('key')
                   and (not label.get('run') or t['run'] == label['run'])
                   and (not label.get('list') or t['list'] == label['list'])]
        if not matches and rejected is not None:
            rejected.append(f'No trace of {label.get("key")} in {contract["id"]}')
            continue
        require(matches, f'No trace of {label.get("key")} in {contract["id"]}; is memory.traces on?')
        trace = matches[-1]
        comment = ' '.join(str(label.get('comment') or '').split())[:COMMENT_LIMIT] or None
        rows.append({'at': label.get('at') or stamp, 'key': trace['key'], 'list': trace['list'], 'run': trace['run'],
                     'label': label['label'], 'comment': comment})
    return rows


def label_time(value):
    """Seconds of a label's `at`; 0 for none or an unreadable one."""
    if not value:
        return 0.0
    try:
        dt = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except (ValueError, OverflowError):
        return 0.0


def labels(contract, list_key=None):
    """The latest label by its time, not by its place in the file, since an old export can arrive late, per (list, key); an item whose latest label is clear has none."""
    latest = {}
    for row in _read_lines(folder(contract) / 'labels.jsonl'):
        if list_key is None or row['list'] == list_key:
            place = (row['list'], row['key'])
            if place not in latest or label_time(row.get('at')) >= label_time(latest[place].get('at')):
                latest[place] = row
    return {k: v for k, v in latest.items() if v['label'] != 'clear'}
