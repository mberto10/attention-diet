"""What was shown before, so an item appears once.

Each contract keeps a local store, shown.json in its memory directory: one row per shown item (kept,
or offered below the cut for labelling), keyed by its stable identity. Test runs neither read nor save it.
Supermemory is optional: with `memory.mirror`, the pipeline prepares one document per kept item
for the agent to save with its Supermemory tools. The local store stays the only source for
"already shown".
"""
from datetime import datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import read_json, write_json  # noqa: E402

FILE = 'shown.json'


def store(contract):
    return Path(contract['memory']['directory']).expanduser() / FILE


def seen(contract):
    path = store(contract)
    return set(read_json(path)['items']) if path.is_file() else set()


def recent(contract, since):
    """The shown items with a title from `since` (an aware datetime) on: what a new story is compared with."""
    path = store(contract)
    rows = read_json(path)['items'] if path.is_file() else {}
    return [{'key': key, 'title': row['title'], 'url': row.get('url'), 'list': row.get('list') or '',
             'shown_at': row.get('shown_at')}
            for key, row in rows.items()
            if row.get('title') and row.get('shown_at') and datetime.fromisoformat(row['shown_at']) >= since]


def save(contract, records, now=None):
    """Add the shown records; earlier rows are never rewritten."""
    path = store(contract)
    document = read_json(path) if path.is_file() else {'contract': contract['id'], 'items': {}}
    stamp = (now or datetime.now(timezone.utc)).isoformat(timespec='seconds')
    added = 0
    for r in records:
        if r['key'] not in document['items']:
            document['items'][r['key']] = {'shown_at': stamp, 'list': r['list'], 'url': r.get('url'), 'title': r.get('title')}
            added += 1
    write_json(path, document)
    return {'path': str(path), 'added': added, 'total': len(document['items'])}


def mirror_documents(contract, records):
    """Supermemory documents for the agent to save, when the contract mirrors memory there."""
    mirror = contract['memory'].get('mirror')
    if not mirror:
        return None
    return {'provider': 'supermemory', 'space': mirror['space'], 'documents': [
        {'content': f'{r.get("title") or ""}\n{r.get("line") or ""}\n{r.get("url") or ""}'.strip(),
         'metadata': {'contract': contract['id'], 'list': r['list'], 'key': r['key'], 'reason': r['reason']}}
        for r in records]}
