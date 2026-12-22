#!/usr/bin/env python3
"""Contracts, views, runs and source adapters: locate, validate, install, and change contracts through proposals.

Installed files live in the config home (~/.config/attention-diet):
  contracts/<id>.json   what deserves attention, per coverage thread and list
  views/<id>.json       how kept items are shown
  runs/<id>.json        which contracts and view a scheduled run uses, with its budget
  sources/<id>.json     your own source adapters; the plugin's sources/ folder ships the rest
A contract changes only through prepare (a proposal you look at) and apply (a new revision).
Saved revisions can be inspected with history and reversed cleanly through undo (which prepares a proposal).
A view, run or source changes through install: validate shows what an install would change, history lists
the versions it replaced, and undo puts one back.
"""
import argparse
import copy
from difflib import SequenceMatcher
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys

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
    if source['access']['type'] in ('connector', 'agent'):
        check_connector(source)
    return source


# The agent's own read tools, by host: Claude Code's, then Codex's. An `agent` source names only these.
BUILTIN_TOOLS = ('WebSearch', 'WebFetch', 'web_search')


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
    """A connector or built-in (`agent`) adapter names read tools only, calls only those, and can prove where an item came from."""
    ident, access, tools = source['id'], source['access'], source['access']['tools']
    require(tools and all(re.fullmatch(r'[A-Za-z0-9_-]+', t) and not t.startswith('mcp__') for t in tools),
            f'{ident}: access.tools lists bare tool names, without the namespace')
    changing = [t for t in tools if writes(t)]
    require(not changing, f'{ident}: {", ".join(changing)} changes something; a source only reads')
    other = [t for t in tools if access['type'] == 'agent' and t not in BUILTIN_TOOLS]
    require(not other, f'{ident}: {", ".join(other)} is not a built-in read tool ({", ".join(BUILTIN_TOOLS)})')
    for name, spec in source['fetch'].items():
        require(spec.get('tool') in tools, f'{ident}: fetch kind {name} names one tool of access.tools')
        for arg, value in (spec.get('args') or {}).items():
            try:
                value.format(objective='', query='', window_days=1) if isinstance(value, str) else None
            except (AttributeError, IndexError, KeyError, ValueError):
                raise ValueError(f'{ident}: fetch.{name}.args.{arg} may use {{query}}, {{objective}} and {{window_days}} only')
    proof = source.get('proof')
    require(proof, f'{ident}: an agent-read source names a proof field that every item carries')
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


def check_view_installed(view):
    """The same against the installed contracts; one that is not installed yet is left to the run."""
    installed = set(listed('contract'))
    mine = [s for s in view['sections'] if s['from'].split('.')[0] in installed]
    check_view_against({**view, 'sections': mine},
                       [load('contract', c) for c in dict.fromkeys(s['from'].split('.')[0] for s in mine)])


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
            if not changes:
                return {'kind': kind, 'id': document['id'], 'path': str(target), 'revision': None, 'changes': []}
            name = _version_name(history_dir(kind, document['id']))
        write_json(history_dir(kind, document['id']) / name, current)
    write_json(target, document)
    return {'kind': kind, 'id': document['id'], 'path': str(target), 'revision': document.get('revision'), 'changes': changes}


def _version_name(folder):
    """The time a version was replaced, to the second; a second one in that second gets a number."""
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    name, n = stamp + '.json', 1
    while (folder / name).exists():
        name, n = '%s-%d.json' % (stamp, n), n + 1
    return name


def versions(kind, ident):
    """The versions of a view, run or source that an install replaced, oldest first, and what each change did.
    A contract has numbered revisions instead (proposals.history)."""
    require(kind != 'contract', 'A contract has revisions: use history without --kind')
    current = load(kind, ident)
    folder = history_dir(kind, ident)
    saved = []
    for path in sorted(folder.glob('*.json'), key=lambda p: p.stem) if folder.is_dir() else []:
        if path.is_symlink() or not re.fullmatch(r'\d{8}T\d{6}Z(-\d+)?', path.stem):
            continue
        try:
            document = read_json(path)
        except (ValueError, OSError):
            continue
        if isinstance(document, dict) and document.get('id') == ident:
            saved.append((path.stem, document))
    rows = []
    for i, (stamp, document) in enumerate(saved):
        after = saved[i + 1][1] if i + 1 < len(saved) else current
        rows.append({'version': stamp, 'replaced': stamp[:16], 'changes': differences(document, after)})
    return {'kind': kind, 'id': ident, 'digest': digest(current), 'versions': rows}


def restore(kind, ident, version=None, dry_run=False, reason=None):
    """Put back a version an install replaced: the last one, or the one named. The version it replaces is
    kept like any other, so an undo can itself be undone."""
    with edit_lock():
        rows = versions(kind, ident)['versions']
        require(rows, f'No earlier version of {kind} {ident} is kept')
        version = version or rows[-1]['version']
        require(any(row['version'] == version for row in rows), f'No version {version} of {kind} {ident}')
        document = check(kind, read_json(history_dir(kind, ident) / (version + '.json')))
        if kind == 'view':
            check_view_installed(document)
        changes = differences(load(kind, ident), document)
        if dry_run or not changes:
            return {'kind': kind, 'id': ident, 'version': version, 'restored': False, 'changes': changes}
        result = install_document(kind, document)
        log_change(kind, ident, None, reason or f'Restored the version of {version}', result['changes'])
        return {'kind': kind, 'id': ident, 'version': version, 'restored': True, 'changes': result['changes']}


def preview(kind, document):
    """What installing this document would change. Writes nothing."""
    check(kind, document)
    target = path_for(kind, document['id'])
    if not target.exists():
        return {'installed': False, 'changes': []}
    current = read_json(target)
    return {'installed': True, 'changes': diff(current, document) if kind == 'contract' else differences(current, document)}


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
        document = check(kind, read_json(source_path))
        if kind == 'view':
            check_view_installed(document)
        result = install_document(kind, document)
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
    parser.add_argument('--version', help='undo: the version of a view, run or source to put back (default: the last one replaced)')
    parser.add_argument('--reason', help='undo: optional reason for the changelog')
    parser.add_argument('--dry-run', action='store_true', help='undo: show the changes and conflicts without preparing a proposal or restoring anything')
    parser.add_argument('--approve-conflicts', action='store_true',
                        help='apply: also update selective custom views whose referenced list is being removed')
    args = parser.parse_args()
    import proposals  # noqa: E402  (a sibling module that reads this one)
    try:
        require(all('=' in pair for pair in args.label), '--label is LIST=LABEL')
        labels = dict(pair.split('=', 1) for pair in args.label)
        if args.command == 'list':
            result = inventory()
        elif args.command == 'resolve':
            document = check(args.kind, read_json(args.file)) if args.file else load(args.kind, args.id)
            result = {'kind': args.kind, 'id': document['id'], 'document': document, 'digest': digest(document)}
        elif args.command == 'validate':
            require(args.file, '--file is required')
            document = check(args.kind, read_json(args.file))
            result = {'valid': True, 'kind': args.kind, 'id': document['id'], **preview(args.kind, document)}
        elif args.command == 'install':
            require(args.file, '--file is required')
            result = install(args.kind, args.file)
        elif args.command == 'remove':
            result = remove(args.kind, args.id)
        elif args.command == 'prepare':
            require(args.input, '--input is required')
            payload = json.load(sys.stdin) if args.input == '-' else read_json(args.input)
            result = proposals.prepare(payload, args.id, args.new, args.expected_digest, only_views=args.view or None,
                             section_labels=labels)
        elif args.command == 'apply':
            result = proposals.apply_proposal(args.proposal, approve_conflicts=args.approve_conflicts)
        elif args.command == 'history':
            require(args.id, '--id is required')
            result = proposals.history(args.id) if args.kind == 'contract' else versions(args.kind, args.id)
        elif args.command == 'undo':
            require(args.id, '--id is required')
            if args.kind != 'contract':
                require(args.revision is None, '--revision is for a contract; a view, run or source takes --version')
                result = restore(args.kind, args.id, args.version, dry_run=args.dry_run, reason=args.reason)
            else:
                require(args.version is None, '--version is for a view, run or source; a contract takes --revision')
                require(args.revision is not None, '--revision is required')
                if args.dry_run:
                    result = proposals.plan_undo(args.id, args.revision, only_views=args.view or None, section_labels=labels)
                else:
                    result = proposals.prepare_undo(args.id, args.revision, args.expected_digest, reason=args.reason,
                                                    only_views=args.view or None, section_labels=labels)
        else:
            result = proposals.discard_proposal(args.proposal)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except proposals.UndoConflictError as error:
        print(json.dumps({'error': str(error), 'conflicts': error.conflicts}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1
    except (ValueError, OSError, TypeError, KeyError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
