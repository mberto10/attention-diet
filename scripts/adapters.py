"""Source adapters behind one interface: fetch(list) -> entries.

An adapter (sources/<id>.json) says how one service is read. Python reads `treg`, `feed` (also YouTube
and arXiv), `github`, `huggingface` and `exa` sources itself. `connector` and `browser` sources are read by the agent, which only it can do, and handed
back through `pipeline.py ingest` with the adapter's proof field on every item.
"""
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
import itertools
from pathlib import Path
import re
import sys
import time
from urllib.parse import parse_qs, quote, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import PLUGIN, home, read_json, require, state_home  # noqa: E402
import contract as contract_api  # noqa: E402
import exa_source  # noqa: E402
import feed  # noqa: E402
import github_source  # noqa: E402
import hf_papers  # noqa: E402
import item_identity as identity  # noqa: E402
import treg_source  # noqa: E402
import youtube_channels  # noqa: E402

DEFAULT_MAX = 30
FEED_WORKERS = 8  # feeds of one stream read at the same time
sleep = time.sleep  # replaced in tests


def bindings_path():
    return home() / 'connectors.json'


def load(source_id):
    """A source adapter, with the namespace this reader's host gives its connector.

    An adapter is the same for everyone. Where a host names a connector by a UUID (a scheduled task),
    the namespace is the reader's own, so it lives in their config home: connectors.json maps a
    connector's name to its namespace, {"Gmail": "mcp__<uuid>"}."""
    source = contract_api.load('source', source_id)
    access = source['access']
    path = bindings_path()
    if access['type'] == 'connector' and path.is_file():
        namespace = read_json(path).get(access['connector'])
        if namespace is not None:
            require(isinstance(namespace, str) and re.fullmatch(r'mcp__[A-Za-z0-9_.-]+', namespace) and not namespace.endswith('__'),
                    f'{path}: the namespace of {access["connector"]} looks like mcp__<name>, with no trailing __')
            source = {**source, 'access': {**access, 'tool_namespace': namespace}}
    return source


def account_param(proof):
    """The query parameter of a proof link that names the account. Adapters written before 2.51 named
    none: theirs is authuser when their pattern asks for it."""
    return (proof or {}).get('account_param') or ('authuser' if 'authuser' in (proof or {}).get('pattern', '') else None)


def names_account(proof, value, account):
    """Whether the proof link names exactly this account."""
    values = parse_qs(urlsplit(value).query).get(account_param(proof), [])
    return bool(values) and all(v.strip().lower() == account.strip().lower() for v in values)


def service_name(source):
    """A service as a reader writes it, for an item without an author: X, Reddit."""
    service = source['service']
    return service.upper() if len(service) <= 2 else service.title()


def display(source):
    """The name a reader knows a source by, where its service is too broad to say it: a connector, or Exa."""
    return source['access'].get('connector') or {'exa': 'Exa', 'agent': 'Web search'}.get(source['access']['type'])


_LOOKS = {}


def looks():
    """How each service's items are named and pictured, from every adapter's `display`: the shipped ones, then
    the reader's own for services the shipped ones do not cover. Read again only when a file changed."""
    paths = sorted((PLUGIN / 'sources').glob('*.json')) + sorted((home() / 'sources').glob('*.json'))
    version = tuple((str(p), p.stat().st_mtime_ns) for p in paths)
    if _LOOKS.get('version') != version:
        found = {}
        for path in paths:
            try:
                source = read_json(path)
                if isinstance(source.get('display'), dict) and isinstance(source.get('service'), str):
                    found.setdefault(source['service'], source['display'])
            except (ValueError, OSError, AttributeError):
                continue
        _LOOKS.update(version=version, found=found)
    return _LOOKS['found']


def look(service):
    return looks().get(service) or {}


def _words(text):
    return '_' + re.sub(r'[^a-z0-9]+', '_', text.lower()).strip('_') + '_'


def connector_tool(connector, tools, name):
    """The pinned tool that `name` stands for, or None.

    One connector carries another namespace in each host: a UUID where a scheduled task runs,
    mcp__claude_ai_Gmail in Claude Code, or mcp__gmail / functions.mcp__gmail in Codex.
    So beside the pinned names in `tools`, a tool counts when it has the same tool name under
    an MCP namespace that names the connector as a word. Any other tool is refused, and every
    item still needs the adapter's proof field."""
    if name in tools:
        return name
    if not isinstance(name, str):
        return None
    normalized = name[len('functions.'):] if name.startswith('functions.') else name  # Codex's names
    if normalized in tools:
        return normalized
    if not connector or not normalized.startswith('mcp__'):
        return None
    namespace, _, tool = normalized[5:].rpartition('__')
    if not namespace or _words(connector) not in _words(namespace):
        return None
    return next((pinned for pinned in tools if pinned.rpartition('__')[2] == tool), None)


def coverage_failures(coverage):
    """Readable gaps from feed URLs and individual treg calls, including saved runs."""
    failures = list(coverage.get('failed') or [])
    for call in coverage.get('failed_calls') or []:
        detail = call.get('error', 'no answer') if isinstance(call, dict) else str(call)
        failures.append(f'Source request failed ({str(detail)[:160]})')
    return failures


def reads_by(source):
    return 'python' if source['access']['type'] in READERS else 'agent'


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
    if isinstance(value, (list, tuple)):
        return list(value)
    return [] if value is None else [value]  # a string, or a number such as a minimum of upvotes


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
        return [{'account': a.lstrip('@').removeprefix('r/')} for a in as_list(value)]  # @handle, r/subreddit
    if per == 'group':
        accounts = following(value) if 'resolve' in template else as_list(value)
        skip = {a.lstrip('@').lower() for a in read_elsewhere}
        accounts = [a.lstrip('@') for a in accounts if a.lstrip('@').lower() not in skip]
        size = template.get('group_size', 10)
        groups = [accounts[i:i + size] for i in range(0, len(accounts), size)]
        return [{'from_accounts': '(' + ' OR '.join('from:' + a for a in g) + ')'} for g in groups]
    return [{'query': q} for q in as_list(value)]


def fetch(source, spec, seen=(), read_elsewhere=(), runner=None, opener=None, now=None, http=None, read_before=True,
          backlog=False, waiting=()):
    """Read one list. Returns entries (unseen, inside the window, at most the list's max), coverage and charge.
    A watch list returns no entries but its search's pages and Exa's answers."""
    require(reads_by(source) == 'python', f'{source["id"]} is read by the agent; hand its items over with ingest')
    kind, value = fetch_kind(spec)
    require(kind in source['fetch'], f'{source["id"]} has no fetch kind {kind}')
    template = source['fetch'][kind]
    got = READERS[source['access']['type']](Read(
        source, spec, kind, value, template, window_hours(source, spec), max_items(spec), seen, read_elsewhere,
        source['access'].get('retry', 1), runner, opener, now, http, read_before, backlog, waiting))
    for entry in got['entries'] + got.get('pages', []):
        entry['via'] = template.get('catalog_id') or source['access']['type']
    return got


# One read of one list, as every reader gets it: what to read, how much of it, and the test doubles.
Read = namedtuple('Read', 'source spec kind value template hours limit seen read_elsewhere retries runner opener now http read_before backlog waiting')


def read_treg(r):
    return treg_source.fetch_calls(r.template, value_sets(r.kind, r.template, r.value, r.read_elsewhere),
                                   service_name(r.source), r.hours, r.limit, r.seen, r.runner, r.now, r.retries)


def read_github(r):
    return github_source.fetch(r.kind, r.value, r.hours, r.limit, r.seen, r.runner, r.now, r.retries)


def read_huggingface(r):
    return hf_papers.fetch(r.value, r.hours, r.limit, r.seen, r.opener, r.now)


def read_exa(r):
    options = {k: r.spec['fetch'][k] for k in contract_api.EXA_EXTRAS if k in r.spec['fetch']}
    return exa_source.fetch(r.kind, r.value, r.hours, r.limit, options, r.seen, r.spec.get('watch'), r.opener, r.now,
                            (lambda payload: r.http(exa_source.SEARCH_URL, exa_source.KEY_ENV, payload)) if r.http else None)


def read_feed(r):
    windowed = any(r.spec['fetch'].get(k) or r.source.get(k) for k in ('window_hours', 'window_days'))
    return read_feeds(r.template, r.value, r.limit, r.seen, r.hours if windowed else None, r.opener, r.now, r.read_before,
                      r.backlog, r.waiting)


# The sources Python reads, by access type. A new one is a module with a fetch, a function above and a line here.
READERS = {'treg': read_treg, 'github': read_github, 'huggingface': read_huggingface, 'exa': read_exa, 'feed': read_feed}


def feed_url(template, value, limit, opener=None):
    """The feed URL for one value: as given, filled into the kind's url_template, or a resolved YouTube channel."""
    if template.get('resolve') == 'youtube_channel':
        value = youtube_channels.channel_id(value, opener)
    if template.get('url_template'):
        return template['url_template'].format(value=quote(str(value), safe=''), max=limit)
    return value


def read_feeds(template, value, limit, seen, hours, opener=None, now=None, read_before=True, backlog=False, waiting=()):
    """Every feed of a list; one that fails is reported in coverage and the others still count."""
    got = {'entries': [], 'charged_micro': 0, 'listed': [], 'coverage': {'calls': 0, 'identified': 0, 'outside_window': 0,
                                                            'unidentified': 0, 'more_available': False, 'failed': []}}
    values = as_list(value)

    def read_one(numbered):
        number, one_value = numbered
        if number and template.get('pause_seconds'):
            sleep(template['pause_seconds'])  # arXiv asks for a pause between calls
        try:
            return feed.fetch_url(feed_url(template, one_value, limit, opener), limit, seen, hours, now, opener,
                                  read_before, backlog, waiting)
        except (ValueError, OSError) as error:
            return error

    # Plain feeds are other sites each, so they are read side by side; a paused or resolved source one after another.
    side_by_side = len(values) > 1 and not template.get('pause_seconds') and not template.get('resolve')
    if side_by_side:
        with ThreadPoolExecutor(FEED_WORKERS) as pool:
            answers = list(pool.map(read_one, enumerate(values)))
    else:
        answers = map(read_one, enumerate(values))
    read = []
    for one_value, one in zip(values, answers):
        if isinstance(one, Exception):
            got['coverage']['failed'].append(f'{one_value}: {one}')
            continue
        if template.get('resolve') == 'youtube_channel':
            for entry in one['entries']:
                video = entry['identifier'].removeprefix('yt:video:')
                if video != entry['identifier']:
                    entry['image'] = f'https://i.ytimg.com/vi/{quote(video, safe="")}/hqdefault.jpg'
        read.append(one['entries'])
        got['listed'] += one['listed']
        for name in ('calls', 'identified', 'outside_window', 'unidentified'):
            got['coverage'][name] += one['coverage'][name]
        got['coverage']['more_available'] |= one['coverage']['more_available']
    require(len(got['coverage']['failed']) < len(values) or not values,
            'no feed of this stream could be read: ' + '; '.join(got['coverage']['failed']))
    got['entries'] = by_turns(read, seen)
    got['coverage']['more_available'] |= len(got['entries']) > limit
    got['entries'] = got['entries'][:limit]
    return got


def by_turns(feeds, seen=()):
    """The entries of several feeds, each entry once: every feed's first, then every feed's second, and so on, the
    newest first within a turn. So a busy feed, or the first one named, cannot use up the stream's limit."""
    keys, order = set(seen), []
    for turn in itertools.zip_longest(*feeds):
        for entry in sorted((e for e in turn if e), key=lambda e: e['published'] or '', reverse=True):
            key = identity.count_key(entry['identifier'])
            if key not in keys:
                keys.add(key)
                order.append(entry)
    return order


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
        task['tool_names'] = list(access['tools'])  # the same tools under this host's own namespace count too
        task['connector'] = access['connector']
        if template.get('args'):
            values = {'objective': spec['fetch'].get('objective', ''), 'query': value,
                      'window_days': round(task['window_hours'] / 24)}
            task['call'] = {'tool': f'{access["tool_namespace"]}__{template["tool"]}', 'tool_name': template['tool'],
                            'args': {k: (values[v[1:-1]] if isinstance(v, str) and v.startswith('{') and v.endswith('}') and v[1:-1] in values
                                         else v.format(**values) if isinstance(v, str) else v) for k, v in template['args'].items()}}
        elif template.get('tool'):
            task['call'] = {'tool': f'{access["tool_namespace"]}__{template["tool"]}', 'tool_name': template['tool'],
                            'query': value}
    if access['type'] == 'agent':
        # The host's own tools: Claude Code and Codex name the same search differently, so `call` names
        # the first and `tools` every name that counts. A query is one call each; an intent leaves the
        # searches to the agent, up to the adapter's max_searches.
        task['tools'] = list(access['tools'])
        task['call'] = {'tool': template['tool']}
        if kind == 'intent':
            task['call'].update(intent=' '.join(str(value).split()), max_searches=template.get('max_searches', 8))
        else:
            task['call']['queries'] = as_list(value)
    if access['type'] in ('connector', 'agent'):
        for extra in ('open_thread', 'open_page'):
            if template.get(extra):
                task['fetch'][extra] = template[extra]
    if access.get('account_check'):
        task['account'] = thread.get('account')
        task['account_check'] = access['account_check']
    return task
