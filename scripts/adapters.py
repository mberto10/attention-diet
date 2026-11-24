"""Source adapters behind one interface: fetch(list) -> entries.

An adapter (sources/<id>.json) says how one service is read. Python reads `treg`, `feed` and `github`
sources itself. `connector` and `browser` sources are read by the agent, which only it can do, and handed
back through `pipeline.py ingest` with the adapter's proof field on every item.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import read_json, require, state_home  # noqa: E402
import contract as contract_api  # noqa: E402
import feed  # noqa: E402
import github_source  # noqa: E402
import item_identity as identity  # noqa: E402
import treg_source  # noqa: E402

PYTHON_ACCESS = {'treg', 'feed', 'github'}
DEFAULT_MAX = 30


def load(source_id):
    return contract_api.load('source', source_id)


def reads_by(source):
    return 'python' if source['access']['type'] in PYTHON_ACCESS else 'agent'


def fetch_kind(spec):
    """The one fetch kind a list names, and its value."""
    named = [k for k in spec['fetch'] if k not in contract_api.FETCH_EXTRAS]
    return named[0], spec['fetch'][named[0]]


def window_hours(source, spec):
    fetch = spec.get('fetch', {})
    if fetch.get('window_hours'):
        return fetch['window_hours']
    if fetch.get('window_days'):
        return fetch['window_days'] * 24
    if source.get('window_hours'):
        return source['window_hours']
    return source['window_days'] * 24 if source.get('window_days') else 24


def max_items(spec):
    return spec['fetch'].get('max', DEFAULT_MAX)


def as_list(value):
    return [value] if isinstance(value, str) else list(value or [])


def following_path(handle):
    return state_home() / 'sources' / 'x-treg' / f'following-{handle.lstrip("@").lower()}.json'


def following(handle):
    path = following_path(handle)
    require(path.is_file(), f'The following list of @{handle} is not imported yet; run import_following.py --handle {handle}')
    return read_json(path)['accounts']


def value_sets(kind, template, value, read_elsewhere=()):
    """One placeholder set per call: an account, a group of accounts, or a query."""
    per = template.get('per', 'query')
    if per == 'account':
        return [{'account': a.lstrip('@')} for a in as_list(value)]
    if per == 'group':
        accounts = following(value) if 'resolve' in template else as_list(value)
        skip = {a.lower() for a in read_elsewhere}
        accounts = [a for a in accounts if a.lower() not in skip]
        size = template.get('group_size', 10)
        groups = [accounts[i:i + size] for i in range(0, len(accounts), size)]
        return [{'from_accounts': '(' + ' OR '.join('from:' + a for a in g) + ')'} for g in groups]
    return [{'query': q} for q in as_list(value)]


def fetch(source, spec, seen=(), read_elsewhere=(), runner=None, opener=None, now=None):
    """Read one list. Returns entries (unseen, inside the window, at most the list's max), coverage and charge."""
    require(reads_by(source) == 'python', f'{source["id"]} is read by the agent; hand its items over with ingest')
    kind, value = fetch_kind(spec)
    require(kind in source['fetch'], f'{source["id"]} has no fetch kind {kind}')
    template, hours, limit = source['fetch'][kind], window_hours(source, spec), max_items(spec)
    if source['access']['type'] == 'treg':
        got = treg_source.fetch_calls(template, value_sets(kind, template, value, read_elsewhere),
                                      source['service'].upper() if len(source['service']) <= 2 else source['service'].title(),
                                      hours, limit, seen, runner, now, source['access'].get('retry', 1))
    elif source['access']['type'] == 'github':
        got = github_source.fetch(kind, value, hours, limit, seen, runner, now, source['access'].get('retry', 1))
    else:
        got = {'entries': [], 'charged_micro': 0, 'coverage': {'calls': 0, 'identified': 0, 'outside_window': 0,
                                                                'unidentified': 0, 'more_available': False}}
        keys = set(seen)
        for url in as_list(value):
            one = feed.fetch_url(url, limit, keys, hours if spec['fetch'].get('window_hours') or spec['fetch'].get('window_days') else None,
                                 now, opener)
            keys |= {identity.count_key(e['identifier']) for e in one['entries']}
            got['entries'] += one['entries']
            for name in ('calls', 'identified', 'outside_window', 'unidentified'):
                got['coverage'][name] += one['coverage'][name]
            got['coverage']['more_available'] |= one['coverage']['more_available']
        got['coverage']['more_available'] |= len(got['entries']) > limit
        got['entries'] = got['entries'][:limit]
    for entry in got['entries']:
        entry['via'] = template.get('catalog_id') or source['access']['type']
    return got


def agent_task(source, contract, thread_id, thread, name, spec):
    """What the agent needs to read one connector or browser list, and to hand it back."""
    kind, value = fetch_kind(spec)
    template = source['fetch'].get(kind, {})
    access = source['access']
    task = {'list': f'{contract["id"]}.{thread_id}.{name}', 'source': source['id'], 'access': access['type'],
            'fetch': {'kind': kind, 'value': value, 'max': max_items(spec), 'how': template.get('does')},
            'window_hours': window_hours(source, spec), 'preflight': source.get('preflight'),
            'proof': source.get('proof'), 'fields': source['item'].get('fields'),
            'author': source['item'].get('author')}
    if access['type'] == 'connector':
        task['tools'] = [f'{access["tool_namespace"]}__{tool}' for tool in access['tools']]
        task['connector'] = access['connector']
        if template.get('args'):
            values = {'objective': spec['fetch'].get('objective', ''), 'query': value,
                      'window_days': round(task['window_hours'] / 24)}
            task['call'] = {'tool': f'{access["tool_namespace"]}__{template["tool"]}',
                            'args': {k: (values[v[1:-1]] if isinstance(v, str) and v.startswith('{') and v.endswith('}') and v[1:-1] in values
                                         else v.format(**values) if isinstance(v, str) else v) for k, v in template['args'].items()}}
        elif template.get('tool'):
            task['call'] = {'tool': f'{access["tool_namespace"]}__{template["tool"]}', 'query': value}
        for extra in ('open_thread', 'open_page'):
            if template.get(extra):
                task['fetch'][extra] = template[extra]
    if access.get('account_check'):
        task['account'] = thread.get('account')
        task['account_check'] = access['account_check']
    return task
