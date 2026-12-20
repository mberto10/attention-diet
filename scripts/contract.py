#!/usr/bin/env python3
"""Contracts, views, runs and source adapters: locate, validate, install, and change contracts through proposals.

Installed files live in the config home (~/.config/attention-diet):
  contracts/<id>.json   what deserves attention, per coverage thread and list
  views/<id>.json       how kept items are shown
  runs/<id>.json        which contracts and view a scheduled run uses, with its budget
  sources/<id>.json     your own source adapters; the plugin's sources/ folder ships the rest
A contract changes only through prepare (a proposal you look at) and apply (a new revision).
Saved revisions can be inspected with history and reversed cleanly through undo (which prepares a proposal).
"""
import argparse
import copy
from contextlib import contextmanager
from datetime import datetime, timezone
from difflib import SequenceMatcher
import json
import os
from pathlib import Path
import re
import sys
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import PLUGIN, digest, home, nonempty, read_json, require, validate_public_https, write_json, write_private  # noqa: E402
import validation  # noqa: E402

KINDS = {'contract': 'contracts', 'view': 'views', 'run': 'runs', 'source': 'sources'}
ID_PATTERN = r'[a-z0-9][a-z0-9_-]{0,63}'
EXA_EXTRAS = ('domains', 'exclude_domains', 'search_type')
FETCH_EXTRAS = {'max', 'window_hours', 'window_days', 'objective', *EXA_EXTRAS}


def path_for(kind, ident):
    require(kind in KINDS, 'Unknown kind: ' + str(kind))
    require(isinstance(ident, str) and re.fullmatch(ID_PATTERN, ident), f'Invalid {kind} id')
    return home() / KINDS[kind] / (ident + '.json')


def listed(kind):
    folder = home() / KINDS[kind]
    found = {p.stem for p in folder.glob('*.json')} if folder.is_dir() else set()
    if kind == 'source':
        found |= {p.stem for p in (PLUGIN / 'sources').glob('*.json')}
    return sorted(i for i in found if re.fullmatch(ID_PATTERN, i))


def load(kind, ident):
    """The installed document; a source falls back to the adapter the plugin ships."""
    path = path_for(kind, ident)
    if kind == 'source' and not path.is_file():
        path = PLUGIN / 'sources' / (ident + '.json')
    require(path.is_file(), f'{kind.capitalize()} not installed: {ident}')
    return check(kind, read_json(path))


# Validation: the schema for structure, then the references between documents.
def check(kind, document):
    validation.validate(document, kind + '.schema.json')
    return {'contract': check_contract, 'view': check_view, 'run': lambda d: d, 'source': check_source}[kind](document)


def check_source(source):
    for name, spec in source['fetch'].items():
        require(re.fullmatch(ID_PATTERN, name.replace('_', '-')), f'Invalid fetch kind name {name}')
        require(source['access']['type'] != 'treg' or 'catalog_id' in spec, f'Fetch kind {name} names no catalog_id')
    if source['access']['type'] == 'connector':
        check_connector(source)
    return source


# The first verb of a tool's name says what it does: list_drafts reads, draft_reply does not.
READ_VERBS = set('check describe download fetch find get inspect list lookup query read retrieve search show view'.split())
WRITE_VERBS = set('accept add append apply approve archive assign book buy cancel clear close comment complete copy create '
                  'decline delete deploy disable draft duplicate edit enable execute follow forward import insert invite join '
                  'label leave like mark merge move mute patch pause pay pin post publish purchase put react reject remove '
                  'rename reply respond restore run save schedule send set share snooze star start stop submit subscribe '
                  'trash unfollow unlabel unsubscribe untrash update upload upsert write'.split())


def writes(tool):
    """Whether a tool's name says it changes something. A name with no known verb is left to the reader's review."""
    words = re.findall(r'[a-z0-9]+', re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', tool).lower())
    verbs = [word for word in words if word in READ_VERBS | WRITE_VERBS]
    joined = {after for before, after in zip(words, words[1:]) if before in {'and', 'or'}}  # get_or_create
    return bool(verbs and verbs[0] in WRITE_VERBS or joined & WRITE_VERBS)


def check_connector(source):
    """A connector adapter names read tools only, calls only those, and can prove where an item came from."""
    ident, access, tools = source['id'], source['access'], source['access']['tools']
    require(tools and all(re.fullmatch(r'[A-Za-z0-9_-]+', t) and not t.startswith('mcp__') for t in tools),
            f'{ident}: access.tools lists bare tool names, without the namespace')
    changing = [t for t in tools if writes(t)]
    require(not changing, f'{ident}: {", ".join(changing)} changes something; a source only reads')
    for name, spec in source['fetch'].items():
        require(spec.get('tool') in tools, f'{ident}: fetch kind {name} names one tool of access.tools')
        for arg, value in (spec.get('args') or {}).items():
            try:
                value.format(objective='', query='', window_days=1) if isinstance(value, str) else None
            except (AttributeError, IndexError, KeyError, ValueError):
                raise ValueError(f'{ident}: fetch.{name}.args.{arg} may use {{query}}, {{objective}} and {{window_days}} only')
    proof = source.get('proof')
    require(proof, f'{ident}: a connector source names a proof field that every item carries')
    try:
        re.compile(proof.get('pattern', '.'))
    except re.error as error:
        raise ValueError(f'{ident}: proof.pattern is not a valid expression: {error}')
    require(any(re.match(re.escape(proof['field']) + r'\b', str(f)) for f in source['item'].get('fields', [])),
            f'{ident}: item.fields names the proof field {proof["field"]}, so the agent hands it over')
    require(not access.get('account_check') or proof.get('account_param') or 'authuser' in proof.get('pattern', ''),
            f'{ident}: account_check needs proof.account_param, the parameter of the proof link that names the account')


def check_contract(contract, sources=None):
    feed_block = contract.get('feed') or {}
    if feed_block.get('mode') != 'cross_source':
        cross_only = set(feed_block) & {'author_decay', 'unknown_relevance', 'candidate_pool', 'max_items', 'cluster_threshold'}
        require(not cross_only, f'feed: {", ".join(sorted(cross_only))} require feed.mode "cross_source"')
    weights = feed_block.get('weights')
    if weights is not None:
        if feed_block.get('mode') == 'cross_source':
            base_weights = {'relevance': 0.35, 'originality': 0.25, 'information_gain': 0.20, 'freshness': 0.15, 'engagement': 0.05}
        else:
            extra = set(weights) - {'relevance', 'freshness', 'engagement'}
            require(not extra, f'feed.weights: {", ".join(sorted(extra))} require feed.mode "cross_source"')
            base_weights = {'relevance': 0.5, 'freshness': 0.3, 'engagement': 0.2}
        require(sum({**base_weights, **weights}.values()) > 0, 'feed.weights: at least one weight must be above 0')
    for cname, clf in contract['classifiers'].items():
        if clf.get('rubric'):
            require(clf.get('evidence') is not False, f'classifier {cname}: rubric cannot be combined with evidence: false')
            labels = [lvl['label'].strip().lower() for lvl in clf['rubric']['levels']]
            require(len(labels) == len(set(labels)), f'classifier {cname}: rubric level labels must be unique')
    for thread_id, thread in contract['coverage_threads'].items():
        source = (sources or {}).get(thread['source']) or load('source', thread['source'])
        kinds = set(source['fetch'])
        lists = thread['lists']
        for name, spec in lists.items():
            where = f'{thread_id}.{name}'
            if 'fetch' in spec and set(spec['fetch']) & set(EXA_EXTRAS):
                require(source['access']['type'] == 'exa', f'{where}: {", ".join(EXA_EXTRAS)} go with an exa source only')
            if 'watch' in spec or 'watch' in spec.get('fetch', {}):
                check_watch(where, spec, source)
                continue
            require('keep' in spec, f'{where}: every list except a watch list has a keep rule')
            classify = spec.get('classify')
            require(classify is None or classify in contract['classifiers'], f'{where}: unknown classifier {classify}')
            require((spec['keep'] == 'every_post') == (classify is None),
                    f'{where}: every_post needs no classifier; every other keep rule names one')
            if isinstance(spec['keep'], dict) and spec['keep'].get('min_evidence') is not None:
                clf = contract['classifiers'][classify]
                evidence_on = clf.get('evidence', bool(clf.get('rubric')) or source['content'] == 'public_posts')
                require(evidence_on, f'{where}: min_evidence requires evidence scoring to be enabled for this source')
                max_level = (len(clf['rubric']['levels']) - 1) if clf.get('rubric') else 2
                require(spec['keep']['min_evidence'] <= max_level,
                        f'{where}: min_evidence ({spec["keep"]["min_evidence"]}) exceeds rubric max level ({max_level})')
            rules = [r['name'] for r in spec.get('sort', [])]
            require(len(rules) == len(set(rules)), f'{where}: sort rule names must be unique')
            if 'fetch' in spec:
                named = set(spec['fetch']) - FETCH_EXTRAS
                require(len(named) == 1 and named <= kinds,
                        f'{where}: fetch names exactly one of {sorted(kinds)} (plus {sorted(FETCH_EXTRAS)})')
                if source['access']['type'] == 'feed' and 'url' in spec['fetch']:
                    raw_urls = spec['fetch']['url']
                    for url in (raw_urls if isinstance(raw_urls, list) else [raw_urls]):
                        validate_public_https(url, allow_invalid=True)
            else:
                for other in spec['from']:
                    require(other in lists and other != name and 'fetch' in lists[other],
                            f'{where}: from names a fetched list of the same thread, not {other}')
                if 'by' in spec:
                    require(spec['pool'] == 'sorted_out', f'{where}: by goes with pool sorted_out')
                    drops = {r['name'] for other in spec['from'] for r in lists[other].get('sort', []) if r['then'] == 'drop'}
                    unknown = sorted(set(spec['by']) - drops)
                    require(not unknown, f'{where}: by names drop rules of its from lists, not {", ".join(unknown)}')
        if source['access'].get('account_check'):
            require(nonempty(thread.get('account')), f'{thread_id}: source {source["id"]} checks an account; set account')
    return contract


def check_watch(where, spec, source):
    """A watch list: an exa source, fetch kind watch, its questions and a noul or choice question to show on."""
    require(source['access']['type'] == 'exa', f'{where}: watch lists read an exa source')
    require('watch' in spec and 'watch' in spec.get('fetch', {}), f'{where}: a watch list has fetch.watch and watch')
    require(not set(spec) & {'keep', 'classify', 'sort'}, f'{where}: a watch list has no keep, classify or sort; it shows on show_at')
    watch = spec['watch']
    gate = watch['questions'].get(watch['show_when'])
    require(gate is not None, f'{where}: show_when names one of its questions, not {watch["show_when"]}')
    require(gate['type'] == 'noul' or (gate['type'] == 'choice' and watch.get('show_on')),
            f'{where}: show_when names a noul question, or a choice question with show_on')
    if watch.get('show_on'):
        require(gate['type'] == 'choice' and set(watch['show_on']) <= set(gate['criteria']),
                f'{where}: show_on names options of the show_when choice')
    size = sum(len(n) + len(json.dumps(q)) for n, q in watch['questions'].items())
    require(size <= 15000, f'{where}: the watch questions are longer than Exa takes (15,000 characters)')


def check_view(view):
    names = [s['from'] for s in view['sections']]
    require(len(names) == len(set(names)), 'A list appears in one section only')
    import interfaces  # noqa: E402  (only needed for views)
    wired = interfaces.wired(view)
    require(wired.get('target') != 'server' or wired['template'] == 'custom',
            'A view with target server needs the feed interface or a custom template')
    if wired['template'] == 'custom' or (view.get('feedback') or {}).get('enabled'):
        import views  # noqa: E402  (only needed for custom templates)
        path = views.template_path(view)
        require(path.is_file(), f'Template not found: {path}')
        missing = views.check_template(view)
        require(not missing, f'Template of view {view["id"]} is missing: ' + ', '.join(missing))
    return view


def check_view_against(view, contracts):
    """Every section names a list (or thread.*) of a contract the run loads."""
    by_id = {c['id']: c for c in contracts}
    for section in view['sections']:
        contract_id, thread, name = section['from'].split('.')
        require(contract_id in by_id, f'View {view["id"]}: {section["from"]} names a contract the run does not load')
        threads = by_id[contract_id]['coverage_threads']
        require(thread in threads and (name == '*' or name in threads[thread]['lists']),
                f'View {view["id"]}: no list {section["from"]}')


# Installation and history.
@contextmanager
def edit_lock():
    """Serialize installs and proposal application, including the stale-base check."""
    import fcntl
    home().mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(home() / '.edit.lock', os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(fd, 'r+b') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError('Another edit is in progress; retry after it completes')
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def history_dir(kind, ident):
    return home() / 'history' / KINDS[kind] / ident


def install_document(kind, document):
    """Caller holds edit_lock. Keeps the replaced version under history/."""
    check(kind, document)
    target = path_for(kind, document['id'])
    changes = []
    if target.exists():
        current = read_json(target)
        if kind == 'contract':
            changes = diff(current, document)
            name = '%d.json' % current['revision']
        else:
            changes = [c for c in differences(current, document)]
            name = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '.json'
        write_json(history_dir(kind, document['id']) / name, current)
    write_json(target, document)
    return {'kind': kind, 'id': document['id'], 'path': str(target), 'revision': document.get('revision'), 'changes': changes}


def log_change(kind, ident, revision, reason, changes, marker=''):
    changelog = history_dir(kind, ident) / 'changelog.md'
    existing = changelog.read_text() if changelog.exists() else ''
    if marker and marker in existing:
        return changelog
    reason = ' '.join(reason.splitlines())
    paths = ', '.join(dict.fromkeys(c['path'] for c in changes))
    label = f'revision {revision}' if revision else 'update'
    line = f'- {datetime.now(timezone.utc).date().isoformat()} · {label}: {reason} ({paths}) {marker}'.rstrip() + '\n'
    write_private(changelog, existing + ('\n' if existing and not existing.endswith('\n') else '') + line)
    return changelog


def install(kind, source_path):
    """File-based installation of a document you wrote or edited by hand."""
    with edit_lock():
        result = install_document(kind, read_json(source_path))
        if result['changes']:
            log_change(kind, result['id'], result['revision'], 'Installed from a file', result['changes'])
        return result


def remove(kind, ident):
    """Archive, never delete. Memory is left where it is."""
    source = path_for(kind, ident)
    require(source.is_file(), f'{kind.capitalize()} not installed: {ident}')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    target = home() / KINDS[kind] / '.removed' / f'{ident}-{stamp}.json'
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    source.rename(target)
    return {'archived_to': str(target), 'memory': 'unchanged'}


def inventory():
    out = {'home': str(home())}
    for kind in KINDS:
        rows = []
        for ident in listed(kind):
            try:
                document = load(kind, ident)
            except (ValueError, OSError) as error:
                rows.append({'id': ident, 'error': str(error)})
                continue
            row = {'id': ident}
            if kind == 'contract':
                row.update(revision=document['revision'], note=document.get('note'),
                           threads={t: {'source': v['source'], 'lists': list(v['lists'])}
                                    for t, v in document['coverage_threads'].items()})
            elif kind == 'view':
                import interfaces  # noqa: E402  (only needed for views)
                row.update(interface=interfaces.name_of(document), target=document.get('target', 'html'))
            elif kind == 'run':
                row.update(contracts=document['contracts'], view=document['view'])
            elif kind == 'source':
                row.update(access=document['access']['type'], fetch=list(document['fetch']))
            rows.append(row)
        out[KINDS[kind]] = rows
    return out


# Comparing and patching contracts.
def pointer_part(value):
    return str(value).replace('~', '~0').replace('/', '~1')


def differences(old, new, path=''):
    """Leaf changes, aligned by value for lists."""
    if type(old) is type(new) and old == new:
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        changes = []
        for key in sorted(set(old) | set(new)):
            location = path + '/' + pointer_part(key)
            if key not in old or key not in new:
                changes.append({'path': location, 'op': 'add' if key not in old else 'remove',
                                'before': old.get(key), 'after': new.get(key)})
            else:
                changes.extend(differences(old[key], new[key], location))
        return changes
    if isinstance(old, list) and isinstance(new, list):
        keys = lambda values: [json.dumps(v, sort_keys=True) for v in values]
        changes = []
        for tag, i, end_i, j, end_j in SequenceMatcher(None, keys(old), keys(new), autojunk=False).get_opcodes():
            paired = min(end_i - i, end_j - j) if tag in ('equal', 'replace') else 0
            for offset in range(paired):
                changes.extend(differences(old[i + offset], new[j + offset], path + '/' + str(j + offset)))
            changes.extend({'path': path + '/' + str(n), 'op': 'remove', 'before': old[n], 'after': None}
                           for n in range(i + paired, end_i))
            changes.extend({'path': path + '/' + str(n), 'op': 'add', 'before': None, 'after': new[n]}
                           for n in range(j + paired, end_j))
        return changes
    return [{'path': path, 'op': 'replace', 'before': old, 'after': new}]


def diff(old, new):
    require(old['id'] == new['id'], 'A revision keeps its contract id')
    require(new['revision'] == old['revision'] + 1, 'A changed contract increments revision by exactly one')
    changes = [c for c in differences(old, new) if c['path'] != '/revision']
    require(changes, 'Revision changed without any other difference')
    return changes


def apply_patch(document, operations):
    """The add/replace/remove subset of JSON Patch; never edit the installed file in place."""
    require(isinstance(operations, list) and operations, 'Supply a nonempty patch array')
    document = copy.deepcopy(document)
    for operation in operations:
        require(isinstance(operation, dict), 'Each patch operation must be an object')
        op, path = operation.get('op'), operation.get('path')
        require(op in {'add', 'replace', 'remove'}, 'Use add, replace or remove')
        require(set(operation) == ({'op', 'path'} if op == 'remove' else {'op', 'path', 'value'}),
                'Patch fields must be op, path and (except for remove) value')
        require(isinstance(path, str) and path.startswith('/') and not re.search(r'~(?![01])', path),
                'Use a JSON Pointer path beginning with /')
        parts = [p.replace('~1', '/').replace('~0', '~') for p in path[1:].split('/')]
        require(parts[0] not in {'id', 'revision', 'schema'}, 'The helper owns id, revision and schema')
        parent = document
        for part in parts[:-1]:
            if isinstance(parent, list):
                require(bool(re.fullmatch(r'0|[1-9][0-9]*', part)) and int(part) < len(parent), 'Missing array path')
                parent = parent[int(part)]
            else:
                require(isinstance(parent, dict) and part in parent, 'Missing parent path: ' + path)
                parent = parent[part]
        key = parts[-1]
        if isinstance(parent, list):
            require(key == '-' and op == 'add' or bool(re.fullmatch(r'0|[1-9][0-9]*', key)), 'Invalid array index')
            index = len(parent) if key == '-' else int(key)
            require(index < len(parent) or op == 'add' and index == len(parent), 'Array index out of range')
            if op == 'remove':
                parent.pop(index)
            elif op == 'add':
                parent.insert(index, copy.deepcopy(operation['value']))
            else:
                parent[index] = copy.deepcopy(operation['value'])
        else:
            require(isinstance(parent, dict), 'Patch parent must be an object or array')
            require(op == 'add' or key in parent, 'Missing field: ' + path)
            if op == 'remove':
                del parent[key]
            else:
                parent[key] = copy.deepcopy(operation['value'])
    return document


def list_keys(contract):
    """Ordered list of every contract.thread.list key in a contract."""
    return [f'{contract["id"]}.{t}.{n}' for t, th in contract['coverage_threads'].items() for n in th['lists']]


def _list_signature(contract, key):
    _, thread_id, name = key.split('.')
    spec = contract['coverage_threads'][thread_id]['lists'][name]
    source = contract['coverage_threads'][thread_id]['source']
    fetch = spec.get('fetch')
    primary_fetch = {k: v for k, v in fetch.items() if k not in FETCH_EXTRAS} if isinstance(fetch, dict) else fetch
    basis = {'source': source, 'fetch': primary_fetch, 'from': spec.get('from'),
             'pool': spec.get('pool'), 'by': spec.get('by')}
    return json.dumps(basis, sort_keys=True)


def _source_section(source_id, name):
    """How the source's adapter says a stream of this name is shown (its `sections`), or nothing."""
    try:
        return (load('source', source_id).get('sections') or {}).get(name) or {}
    except (ValueError, OSError):
        return {}


def _section_label_for(contract, key, override=None):
    if override:
        return override[:60]
    _, thread_id, name = key.split('.')
    thread = contract['coverage_threads'][thread_id]
    if thread['source'] == 'feed':
        catalog_path = PLUGIN / 'presets' / 'catalog.json'
        if catalog_path.is_file():
            entry = read_json(catalog_path).get(name)
            if entry and entry.get('name'):
                return entry['name'][:60]
    named = _source_section(thread['source'], name).get('label')
    if named:
        return named[:60]
    return name.replace('-', ' ').title()[:60]


def _section_for_new_list(contract, key, override=None):
    _, thread_id, name = key.split('.')
    thread = contract['coverage_threads'][thread_id]
    section = {'from': key, 'label': _section_label_for(contract, key, override)}
    layout = _source_section(thread['source'], name).get('layout')
    if layout:
        section['layout'] = layout
    return section


def _view_covers_key(view, key):
    contract_id, thread_id, _ = key.split('.')
    return any(s['from'] in (key, f'{contract_id}.{thread_id}.*') for s in view['sections'])


def plan_view_sync(base, document, only_views=None, section_labels=None):
    """Plan view updates, selective omissions and conflicts when a contract's lists change."""
    contract_id = document['id']
    before_keys = list_keys(base)
    after_keys = list_keys(document)
    if before_keys == after_keys:
        return {'updates': [], 'omissions': [], 'conflicts': []}

    before_set, after_set = set(before_keys), set(after_keys)
    removed = [k for k in before_keys if k not in after_set]
    added = [k for k in after_keys if k not in before_set]

    # Detect unambiguous same-thread renames (symmetric 1-to-1 matching fetch/pool signature).
    removed_by_sig, added_by_sig = {}, {}
    for old_key in removed:
        sig = (old_key.split('.')[1], _list_signature(base, old_key))
        removed_by_sig.setdefault(sig, []).append(old_key)
    for new_key in added:
        sig = (new_key.split('.')[1], _list_signature(document, new_key))
        added_by_sig.setdefault(sig, []).append(new_key)
    renames = {}
    used_added = set()
    for sig, old_group in removed_by_sig.items():
        new_group = added_by_sig.get(sig, [])
        if len(old_group) == 1 and len(new_group) == 1:
            renames[old_group[0]] = new_group[0]
            used_added.add(new_group[0])
    pure_removed = [k for k in removed if k not in renames]
    pure_added = [k for k in added if k not in used_added]
    scope = set(only_views) if only_views is not None else None
    labels = section_labels or {}

    updates, omissions, conflicts = [], [], []
    for view_id in listed('view'):
        try:
            view = load('view', view_id)
        except (ValueError, OSError):
            continue
        mine = [s for s in view['sections'] if s['from'].startswith(contract_id + '.')]
        if not mine:
            continue
        in_scope = scope is None or view_id in scope
        selective = any(not _view_covers_key(view, k) for k in before_keys)
        new_sections = copy.deepcopy(view['sections'])
        actions = []
        view_conflicts = []

        # 1. Renames: preserve custom labels, layouts and order in both full and selective views.
        for old_key, new_key in renames.items():
            for sec in new_sections:
                if sec['from'] == old_key:
                    sec['from'] = new_key
                    actions.append({'op': 'rename', 'from': old_key, 'to': new_key})

        # 2. Thread wildcard removals: if a whole thread vanished, flag wildcard sections.
        for sec in list(new_sections):
            c_id, thread_id, list_name = sec['from'].split('.')
            if c_id == contract_id and list_name == '*' and thread_id not in document['coverage_threads']:
                new_sections.remove(sec)
                view_conflicts.append({
                    'view': view_id, 'list': sec['from'], 'kind': 'removed_thread_wildcard',
                    'reason': f'View {view_id} uses wildcard {sec["from"]} whose thread was removed',
                    'resolvable': in_scope,
                })

        # 3. Pure removals.
        for old_key in pure_removed:
            if any(s['from'] == old_key for s in new_sections):
                new_sections = [s for s in new_sections if s['from'] != old_key]
                if not in_scope:
                    view_conflicts.append({
                        'view': view_id, 'list': old_key, 'kind': 'unscoped_remove',
                        'reason': f'View {view_id} still references removed list {old_key}',
                        'resolvable': False,
                    })
                elif selective:
                    view_conflicts.append({
                        'view': view_id, 'list': old_key, 'kind': 'selective_remove',
                        'reason': f'Selective view {view_id} explicitly includes removed list {old_key}',
                        'resolvable': True,
                    })
                else:
                    actions.append({'op': 'remove', 'list': old_key})

        # 4. Pure additions: auto-add to full/starter views in scope; reveal omission for selective views.
        if in_scope:
            for new_key in pure_added:
                c_id, thread_id, _ = new_key.split('.')
                covered = any(s['from'] in (new_key, f'{c_id}.{thread_id}.*') for s in new_sections)
                if covered:
                    continue
                if selective and scope is None:
                    omissions.append({
                        'view': view_id, 'list': new_key,
                        'reason': f'View {view_id} is selective (omits existing lists); keeping its sections unchanged',
                    })
                else:
                    new_sections.append(_section_for_new_list(document, new_key, labels.get(new_key)))
                    actions.append({'op': 'add', 'list': new_key})

        if not new_sections:
            conflicts.append({
                'view': view_id,
                'list': pure_removed[0] if pure_removed else (view_conflicts[0]['list'] if view_conflicts else contract_id),
                'kind': 'empties_view',
                'reason': f'Removing those lists would leave view {view_id} with no sections',
                'resolvable': False,
            })
            continue

        if view_conflicts:
            for item in view_conflicts:
                item['proposed_sections'] = new_sections
                item['digest'] = digest(view)
                conflicts.append(item)
        elif actions and new_sections != view['sections']:
            updates.append({
                'view': view_id, 'digest': digest(view), 'selective': selective,
                'actions': actions, 'sections': new_sections,
            })
    return {'updates': updates, 'omissions': omissions, 'conflicts': conflicts}


def _contracts_for_view(view, updated_contract):
    ids = dict.fromkeys(s['from'].split('.')[0] for s in view['sections'])
    return [updated_contract if cid == updated_contract['id'] else load('contract', cid) for cid in ids]


# Proposals: the only way skills change a contract.
def proposal_path(proposal_id):
    require(isinstance(proposal_id, str) and bool(re.fullmatch('[a-f0-9]{32}', proposal_id)), 'Invalid proposal ID')
    return home() / 'proposals' / (proposal_id + '.json')


def blank(contract_id):
    base = read_json(PLUGIN / 'templates' / 'contract.json')
    base.update(id=contract_id, revision=1)
    base['memory']['directory'] = '~/.local/state/attention-diet/' + contract_id
    return base


def prepare(payload, contract_id, new=False, expected_digest=None, only_views=None, section_labels=None):
    require(isinstance(payload, dict) and set(payload) == {'reason', 'patch'} and nonempty(payload.get('reason')),
            'Supply reason (the user correction) and patch only')
    require(contract_id, '--id is required')
    if new:
        require(not path_for('contract', contract_id).exists(), 'Contract already exists; use tune')
        require(expected_digest is None, 'A new contract has no base digest')
        base = blank(contract_id)
    else:
        base = load('contract', contract_id)
        require(expected_digest is not None and expected_digest == digest(base),
                'Contract changed or base digest missing; resolve again before preparing')
    document = apply_patch(base, payload['patch'])
    document['revision'] = 1 if new else base['revision'] + 1
    check('contract', document)
    for view_id in only_views or ():
        load('view', view_id)
    require(set(section_labels or {}) <= set(list_keys(document)), 'A label names a list the changed contract has')
    changes = [c for c in differences(base, document) if c['path'] != '/revision'] if new else diff(base, document)
    require(changes, 'No contract change to prepare')
    view_sync = ({'updates': [], 'omissions': [], 'conflicts': []} if new
                 else plan_view_sync(base, document, only_views=only_views, section_labels=section_labels))
    proposal_id = uuid.uuid4().hex
    write_json(proposal_path(proposal_id), {'contract': document, 'base_digest': None if new else digest(base),
                                            'document_digest': digest(document), 'reason': payload['reason'],
                                            'changes': changes, 'view_sync': view_sync,
                                            'only_views': list(only_views) if only_views is not None else None,
                                            'section_labels': section_labels or None})
    result = {'proposal': proposal_id, 'id': document['id'], 'revision': document['revision'],
              'changes': changes, 'installed': False}
    if any(view_sync.values()):
        result['view_sync'] = view_sync
    return result


def apply_proposal(proposal_id, approve_conflicts=False):
    with edit_lock():
        path = proposal_path(proposal_id)
        require(not path.is_symlink(), 'Proposal must be a helper-owned file')
        proposal = read_json(path)
        document = check('contract', proposal['contract'])
        require(digest(document) == proposal['document_digest'], 'Prepared contract changed; prepare again')
        target = path_for('contract', document['id'])
        current = read_json(target) if target.exists() else None
        current_digest = digest(current) if current is not None else None
        recovering = proposal.get('applying') is True and current_digest == proposal['document_digest']
        require(current_digest == proposal['base_digest'] or recovering,
                'Contract changed since preparation; resolve and prepare again')

        # Re-check view synchronization and validate all resulting views before writing anything.
        sync = proposal.get('view_sync') or {'updates': [], 'omissions': [], 'conflicts': []}
        views_to_write = []
        if not recovering and current is not None:
            fresh_sync = plan_view_sync(
                current, document,
                only_views=proposal.get('only_views'),
                section_labels=proposal.get('section_labels'),
            )
            hard = [c for c in fresh_sync['conflicts'] if not c.get('resolvable')]
            require(not hard, '; '.join(c['reason'] for c in hard))
            soft = [c for c in fresh_sync['conflicts'] if c.get('resolvable')]
            if soft and not approve_conflicts:
                reasons = '; '.join(c['reason'] for c in soft)
                raise ValueError(f'View conflict requires approval ({reasons}). Discard or apply with --approve-conflicts.')
            planned_digests = {u['view']: u['digest'] for u in sync.get('updates', [])}
            planned_digests.update({c['view']: c['digest'] for c in sync.get('conflicts', []) if c.get('digest')})
            by_view = {}
            for entry in fresh_sync['updates']:
                by_view[entry['view']] = entry['sections']
            for entry in soft:
                by_view[entry['view']] = entry['proposed_sections']
            # Reject any unreviewed view that appeared or changed between prepare and apply.
            for view_id, sections in by_view.items():
                require(view_id in planned_digests,
                        f'View {view_id} was added or changed since preparation; resolve and prepare again')
                current_view = load('view', view_id)
                require(digest(current_view) == planned_digests[view_id],
                        f'View {view_id} changed since preparation; resolve and prepare again')
                updated_view = dict(current_view, sections=sections)
                check('view', updated_view)
                check_view_against(updated_view, _contracts_for_view(updated_view, document))
                views_to_write.append(updated_view)
            # Also ensure no untouched installed view is left broken by this contract revision.
            written_ids = {v['id'] for v in views_to_write}
            for view_id in listed('view'):
                if view_id in written_ids:
                    continue
                try:
                    existing_view = load('view', view_id)
                except (ValueError, OSError):
                    continue
                if any(s['from'].startswith(document['id'] + '.') for s in existing_view['sections']):
                    check_view_against(existing_view, _contracts_for_view(existing_view, document))

        updated_views = []
        if not recovering:
            proposal['applying'] = True
            proposal['target_views'] = {v['id']: v for v in views_to_write}
            write_json(path, proposal)
            result = install_document('contract', document)
            for updated_view in views_to_write:
                v_res = install_document('view', updated_view)
                log_change('view', updated_view['id'], None, proposal['reason'], v_res['changes'],
                           '<!-- attention-edit:' + proposal_id + ' -->')
                updated_views.append(updated_view['id'])
        else:
            result = {'kind': 'contract', 'id': document['id'], 'path': str(target), 'revision': document['revision']}
            for view_id, updated_view in (proposal.get('target_views') or {}).items():
                current_view = load('view', view_id) if path_for('view', view_id).is_file() else None
                if current_view is None or digest(current_view) != digest(updated_view):
                    v_res = install_document('view', updated_view)
                    log_change('view', view_id, None, proposal['reason'], v_res['changes'],
                               '<!-- attention-edit:' + proposal_id + ' -->')
                    updated_views.append(view_id)
        changelog = log_change('contract', document['id'], document['revision'], proposal['reason'], proposal['changes'],
                               '<!-- attention-edit:' + proposal_id + ' -->')
        path.unlink()
        out = {**result, 'changes': proposal['changes'], 'changelog': str(changelog), 'proposal_removed': True}
        if updated_views:
            out['updated_views'] = updated_views
        return out


def discard_proposal(proposal_id):
    with edit_lock():
        path = proposal_path(proposal_id)
        proposal = read_json(path)
        require(not proposal.get('applying'), 'Application started; retry apply to finish, then prepare an undo if needed')
        path.unlink()
    return {'discarded': proposal_id}


class UndoConflictError(ValueError):
    def __init__(self, message, conflicts):
        super().__init__(message)
        self.conflicts = conflicts


def load_revision(contract_id, revision):
    """Load an exact historical or current revision of a contract."""
    require(isinstance(revision, int) and not isinstance(revision, bool) and revision >= 1,
            'Revision must be a positive integer')
    current = load('contract', contract_id)
    if revision == current['revision']:
        return current
    path = history_dir('contract', contract_id) / f'{revision}.json'
    require(path.is_file() and not path.is_symlink(), f'No saved history for {contract_id} revision {revision}')
    doc = read_json(path)
    require(doc.get('id') == contract_id and doc.get('revision') == revision,
            f'Corrupt history file for {contract_id} revision {revision}')
    return doc


def _changelog_by_revision(contract_id):
    path = history_dir('contract', contract_id) / 'changelog.md'
    if not path.is_file():
        return {}
    entries = {}
    pat = re.compile(r'^- (\d{4}-\d{2}-\d{2}) · revision (\d+): (.*?)(?: \(([^)]*)\))?(?: <!--.*-->)?$')
    for line in path.read_text().splitlines():
        m = pat.match(line.strip())
        if m:
            entries[int(m.group(2))] = {
                'date': m.group(1),
                'reason': m.group(3).strip(),
                'paths': [p.strip() for p in (m.group(4) or '').split(',') if p.strip()],
            }
    return entries


def history(contract_id):
    """List saved revisions of a contract with changelog notes and per-revision diffs."""
    current = load('contract', contract_id)
    hdir = history_dir('contract', contract_id)
    saved = {current['revision']: current}
    if hdir.is_dir():
        for p in hdir.glob('*.json'):
            if p.stem.isdigit() and not p.is_symlink():
                try:
                    doc = read_json(p)
                    rev_num = doc.get('revision')
                    if (doc.get('id') == contract_id and isinstance(rev_num, int)
                            and rev_num == int(p.stem) and rev_num != current['revision']):
                        saved[rev_num] = doc
                except (ValueError, OSError):
                    continue
    notes = _changelog_by_revision(contract_id)
    rows = []
    for rev in sorted(saved):
        entry = {'revision': rev, 'current': rev == current['revision']}
        if rev in notes:
            entry['date'] = notes[rev]['date']
            entry['reason'] = notes[rev]['reason']
            entry['paths'] = notes[rev]['paths']
        if rev >= 2 and (rev - 1) in saved:
            changes = [c for c in differences(saved[rev - 1], saved[rev]) if c['path'] != '/revision']
            entry['changes'] = changes
            entry.setdefault('paths', list(dict.fromkeys(c['path'] for c in changes)))
            try:
                undo_plan = plan_undo(contract_id, rev)
                entry['can_undo'] = bool(undo_plan['can_undo'])
                if undo_plan['conflicts']:
                    entry['undo_conflicts'] = len(undo_plan['conflicts'])
            except ValueError:
                entry['can_undo'] = False
        else:
            entry['can_undo'] = False
        rows.append(entry)
    return {'id': contract_id, 'current_revision': current['revision'], 'digest': digest(current), 'revisions': rows}


def _same_val(a, b):
    return type(a) is type(b) and a == b


def _reverse_merge_list(before, after, current, revision, path):
    """Reverse a list change from `before -> after` onto `current`, preserving unrelated later edits
    or flagging conflicts when touched elements were modified/removed/re-added later."""
    key_of = lambda v: json.dumps(v, sort_keys=True)
    bk, ak = [key_of(v) for v in before], [key_of(v) for v in after]
    opcodes = SequenceMatcher(None, bk, ak, autojunk=False).get_opcodes()
    tags = {t for t, *_ in opcodes}
    out = copy.deepcopy(current)
    conflicts = []

    if tags <= {'equal', 'insert'}:
        # Revision only added elements: remove those exact elements if still present beyond `before`'s count.
        added = [after[j] for tag, _, _, j1, j2 in opcodes if tag == 'insert' for j in range(j1, j2)]
        for item in reversed(added):
            ik = key_of(item)
            matches = [idx for idx, val in enumerate(out) if key_of(val) == ik]
            before_count = sum(key_of(v) == ik for v in before)
            if len(matches) <= before_count:
                conflicts.append({
                    'path': path, 'before': before, 'after': after, 'current': current,
                    'reason': f'Item added in revision {revision} was already modified or removed by a later revision',
                })
                return copy.deepcopy(current), conflicts
            out.pop(matches[-1])
        return out, []

    if tags <= {'equal', 'delete'}:
        # Revision only removed elements: restore them unless re-added by a later revision.
        for tag, i1, i2, _, _ in opcodes:
            if tag != 'delete':
                continue
            removed = before[i1:i2]
            for item in removed:
                ik = key_of(item)
                if sum(key_of(v) == ik for v in out) > sum(key_of(v) == ik for v in after):
                    conflicts.append({
                        'path': path, 'before': before, 'after': after, 'current': current,
                        'reason': f'Item removed in revision {revision} was already re-added by a later revision',
                    })
                    return copy.deepcopy(current), conflicts
            insert_at = min(i1, len(out))
            if i1 > 0:
                prev_k = key_of(before[i1 - 1])
                idxs = [idx for idx, val in enumerate(out) if key_of(val) == prev_k]
                if idxs:
                    insert_at = idxs[0] + 1
            elif i2 < len(before):
                next_k = key_of(before[i2])
                idxs = [idx for idx, val in enumerate(out) if key_of(val) == next_k]
                if idxs:
                    insert_at = idxs[0]
            for offset, item in enumerate(removed):
                out.insert(insert_at + offset, copy.deepcopy(item))
        return out, []

    if tags <= {'equal', 'replace'} and all((i2 - i1) == (j2 - j1) for tag, i1, i2, j1, j2 in opcodes if tag == 'replace'):
        # 1-to-1 element replacements
        for tag, i1, i2, j1, j2 in opcodes:
            if tag != 'replace':
                continue
            for old_v, new_v, pos in zip(before[i1:i2], after[j1:j2], range(j1, j2)):
                nk = key_of(new_v)
                if pos < len(out) and key_of(out[pos]) == nk:
                    out[pos] = copy.deepcopy(old_v)
                else:
                    matches = [idx for idx, val in enumerate(out) if key_of(val) == nk]
                    if len(matches) == 1:
                        out[matches[0]] = copy.deepcopy(old_v)
                    else:
                        conflicts.append({
                            'path': f'{path}/{pos}', 'before': old_v, 'after': new_v,
                            'current': out[pos] if pos < len(out) else None,
                            'reason': f'Element changed in revision {revision} was modified or removed by a later revision',
                        })
                        return copy.deepcopy(current), conflicts
        return out, []

    conflicts.append({
        'path': path, 'before': before, 'after': after, 'current': current,
        'reason': f'List at {path} changed again after revision {revision}; resolve manually',
    })
    return copy.deepcopy(current), conflicts


def reverse_merge(before, after, current, revision, path=''):
    """Three-way reverse merge: undo changes made in `before -> after` against `current` while
    preserving unrelated later edits and reporting any conflicting later edits."""
    if _same_val(before, after):
        return copy.deepcopy(current), []
    if _same_val(current, after):
        return copy.deepcopy(before), []
    if isinstance(before, dict) and isinstance(after, dict) and isinstance(current, dict):
        merged = {}
        conflicts = []
        for key in sorted(set(before) | set(after) | set(current)):
            if path == '' and key == 'revision':
                merged['revision'] = current['revision']
                continue
            loc = path + '/' + pointer_part(key)
            in_b, in_a, in_c = key in before, key in after, key in current
            if in_b == in_a and (not in_b or _same_val(before[key], after[key])):
                if in_c:
                    merged[key] = copy.deepcopy(current[key])
                continue
            if not in_b and in_a:
                # Key was added in `revision`
                if not in_c:
                    conflicts.append({'path': loc, 'before': None, 'after': after[key], 'current': None,
                                      'reason': f'Field {loc} added in revision {revision} was removed by a later revision'})
                elif _same_val(current[key], after[key]):
                    continue  # cleanly remove it
                else:
                    conflicts.append({'path': loc, 'before': None, 'after': after[key], 'current': current[key],
                                      'reason': f'Field {loc} added in revision {revision} was modified by a later revision'})
                    merged[key] = copy.deepcopy(current[key])
            elif in_b and not in_a:
                # Key was removed in `revision`
                if not in_c:
                    merged[key] = copy.deepcopy(before[key])
                else:
                    conflicts.append({'path': loc, 'before': before[key], 'after': None, 'current': current[key],
                                      'reason': f'Field {loc} removed in revision {revision} was re-added by a later revision'})
                    merged[key] = copy.deepcopy(current[key])
            else:
                # Key was modified in `revision`
                if not in_c:
                    conflicts.append({'path': loc, 'before': before[key], 'after': after[key], 'current': None,
                                      'reason': f'Field {loc} changed in revision {revision} was removed by a later revision'})
                else:
                    val, sub = reverse_merge(before[key], after[key], current[key], revision, loc)
                    merged[key] = val
                    conflicts.extend(sub)
        return merged, conflicts
    if isinstance(before, list) and isinstance(after, list) and isinstance(current, list):
        return _reverse_merge_list(before, after, current, revision, path)
    return copy.deepcopy(current), [{
        'path': path, 'before': before, 'after': after, 'current': current,
        'reason': f'Field {path} changed in revision {revision} was modified again by a later revision',
    }]


def patch_from_diff(old, new, path=''):
    """Generate RFC 6902 JSON Patch operations (add/replace/remove) turning `old` into `new`,
    skipping top-level /revision (owned by prepare)."""
    if _same_val(old, new):
        return []
    if isinstance(old, dict) and isinstance(new, dict):
        ops = []
        for key in sorted(set(old) | set(new)):
            if path == '' and key == 'revision':
                continue
            loc = path + '/' + pointer_part(key)
            if key not in new:
                ops.append({'op': 'remove', 'path': loc})
            elif key not in old:
                ops.append({'op': 'add', 'path': loc, 'value': copy.deepcopy(new[key])})
            else:
                ops.extend(patch_from_diff(old[key], new[key], loc))
        return ops
    return [{'op': 'replace', 'path': path, 'value': copy.deepcopy(new)}]


def plan_undo(contract_id, revision, only_views=None, section_labels=None):
    """Inspect a conflict-safe reversal of `revision` without mutating any file or creating a proposal."""
    current = load('contract', contract_id)
    require(isinstance(revision, int) and not isinstance(revision, bool) and 2 <= revision <= current['revision'],
            f'Revision must be between 2 and {current["revision"]} (cannot undo initial revision 1)')
    before_doc = load_revision(contract_id, revision - 1)
    after_doc = load_revision(contract_id, revision)
    merged, conflicts = reverse_merge(before_doc, after_doc, current, revision)
    if conflicts:
        return {'can_undo': False, 'id': contract_id, 'revision': revision,
                'current_revision': current['revision'], 'digest': digest(current),
                'conflicts': conflicts, 'changes': []}
    patch = patch_from_diff(current, merged)
    require(patch, f'Revision {revision} has no remaining changes to undo')
    candidate = apply_patch(current, patch)
    candidate['revision'] = current['revision'] + 1
    try:
        check('contract', candidate)
    except ValueError as err:
        return {
            'can_undo': False, 'id': contract_id, 'revision': revision,
            'current_revision': current['revision'], 'digest': digest(current),
            'conflicts': [{'path': '', 'before': None, 'after': None, 'current': None,
                           'reason': f'Reversing revision {revision} conflicts with a later edit: {err}'}],
            'changes': [],
        }
    changes = diff(current, candidate)
    view_sync = plan_view_sync(current, candidate, only_views=only_views, section_labels=section_labels)
    out = {'can_undo': True, 'id': contract_id, 'revision': revision,
           'current_revision': current['revision'], 'next_revision': candidate['revision'],
           'digest': digest(current), 'conflicts': [], 'changes': changes, 'patch': patch}
    if any(view_sync.values()):
        out['view_sync'] = view_sync
    return out


def prepare_undo(contract_id, revision, expected_digest, reason=None, only_views=None, section_labels=None):
    """Turn a saved revision into a reviewed reversal proposal; refuses stale digests or conflicting later edits."""
    current = load('contract', contract_id)
    require(expected_digest is not None and expected_digest == digest(current),
            'Contract changed or base digest missing; resolve again before preparing undo')
    plan = plan_undo(contract_id, revision, only_views=only_views, section_labels=section_labels)
    if not plan['can_undo']:
        reasons = '; '.join(c['reason'] for c in plan['conflicts'])
        raise UndoConflictError(f'Cannot undo revision {revision} cleanly: {reasons}', plan['conflicts'])
    label = (reason or f'Undo revision {revision}').strip()
    proposal = prepare({'reason': label, 'patch': plan['patch']}, contract_id, new=False,
                       expected_digest=expected_digest, only_views=only_views, section_labels=section_labels)
    proposal['undoes_revision'] = revision
    return proposal


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['list', 'resolve', 'validate', 'install', 'remove', 'prepare', 'apply', 'discard', 'history', 'undo'])
    parser.add_argument('--kind', choices=sorted(KINDS), default='contract')
    parser.add_argument('--id', help='Installed id')
    parser.add_argument('--file', help='A document to validate or install')
    parser.add_argument('--new', action='store_true', help='prepare: start from the blank template; refuse an existing id')
    parser.add_argument('--input', help='prepare: payload JSON file, or - for stdin')
    parser.add_argument('--expected-digest', help='prepare/undo: digest returned by resolve or history')
    parser.add_argument('--view', action='append', default=[],
                        help='prepare: change only these views, also one that shows a selection (repeatable)')
    parser.add_argument('--label', action='append', default=[], metavar='LIST=LABEL',
                        help='prepare: the section label of an added list (repeatable)')
    parser.add_argument('--proposal', help='apply/discard: the id prepare returned')
    parser.add_argument('--revision', type=int, help='undo: historical revision number to reverse')
    parser.add_argument('--reason', help='undo: optional reason for the changelog')
    parser.add_argument('--dry-run', action='store_true', help='undo: inspect reversal changes and conflicts without preparing a proposal')
    parser.add_argument('--approve-conflicts', action='store_true',
                        help='apply: also update selective custom views whose referenced list is being removed')
    args = parser.parse_args()
    try:
        if args.command == 'list':
            result = inventory()
        elif args.command == 'resolve':
            document = check(args.kind, read_json(args.file)) if args.file else load(args.kind, args.id)
            result = {'kind': args.kind, 'id': document['id'], 'document': document, 'digest': digest(document)}
        elif args.command == 'validate':
            require(args.file, '--file is required')
            document = check(args.kind, read_json(args.file))
            result = {'valid': True, 'kind': args.kind, 'id': document['id']}
        elif args.command == 'install':
            require(args.file, '--file is required')
            result = install(args.kind, args.file)
        elif args.command == 'remove':
            result = remove(args.kind, args.id)
        elif args.command == 'prepare':
            require(args.input, '--input is required')
            payload = json.load(sys.stdin) if args.input == '-' else read_json(args.input)
            require(all('=' in pair for pair in args.label), '--label is LIST=LABEL')
            result = prepare(payload, args.id, args.new, args.expected_digest, only_views=args.view or None,
                             section_labels=dict(pair.split('=', 1) for pair in args.label))
        elif args.command == 'apply':
            result = apply_proposal(args.proposal, approve_conflicts=args.approve_conflicts)
        elif args.command == 'history':
            require(args.kind == 'contract', 'history only supports --kind contract')
            require(args.id, '--id is required')
            result = history(args.id)
        elif args.command == 'undo':
            require(args.kind == 'contract', 'undo only supports --kind contract')
            require(args.id, '--id is required')
            require(args.revision is not None, '--revision is required')
            if args.dry_run:
                result = plan_undo(args.id, args.revision)
            else:
                result = prepare_undo(args.id, args.revision, args.expected_digest, reason=args.reason)
        else:
            result = discard_proposal(args.proposal)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except UndoConflictError as error:
        print(json.dumps({'error': str(error), 'conflicts': error.conflicts}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    except (ValueError, OSError, TypeError, KeyError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
