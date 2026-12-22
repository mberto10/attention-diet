"""Keep views in step with a contract: when a change adds, removes or renames streams, plan what each
installed view that shows the contract needs, so a new stream gets a section and a removed one leaves none
behind. It only plans: proposals.py shows the plan with the change and installs both together.
"""
import copy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import PLUGIN, digest, read_json  # noqa: E402
import contract as contract_api  # noqa: E402


def list_keys(contract):
    """Ordered list of every contract.thread.list key in a contract."""
    return [f'{contract["id"]}.{t}.{n}' for t, th in contract['coverage_threads'].items() for n in th['lists']]


def _list_signature(contract, key):
    _, thread_id, name = key.split('.')
    spec = contract['coverage_threads'][thread_id]['lists'][name]
    source = contract['coverage_threads'][thread_id]['source']
    fetch = spec.get('fetch')
    primary_fetch = {k: v for k, v in fetch.items() if k not in contract_api.FETCH_EXTRAS} if isinstance(fetch, dict) else fetch
    basis = {'source': source, 'fetch': primary_fetch, 'from': spec.get('from'),
             'pool': spec.get('pool'), 'by': spec.get('by')}
    return json.dumps(basis, sort_keys=True)


def source_section(source_id, name):
    """How the source's adapter says a stream of this name is shown (its `sections`), or nothing."""
    try:
        return (contract_api.load('source', source_id).get('sections') or {}).get(name) or {}
    except (ValueError, OSError):
        return {}


def plain_label(source_id, name):
    """A stream's name for the reader when nobody gave it one."""
    named = source_section(source_id, name)
    return named['label'] if named.get('label') and not named.get('layout') else name.replace('-', ' ').title()


def catalog_entry(thread, name):
    """The catalog's entry for a stream, when the stream reads that address: another feed may have the same short name."""
    if thread['source'] != 'feed':
        return {}
    path = PLUGIN / 'presets' / 'catalog.json'
    entry = read_json(path).get(name) if path.is_file() else None
    return entry if entry and (thread['lists'][name].get('fetch') or {}).get('url') == entry['url'] else {}


def _section_label_for(contract, key, override=None):
    if override:
        return override[:60]
    _, thread_id, name = key.split('.')
    thread = contract['coverage_threads'][thread_id]
    if catalog_entry(thread, name).get('name'):
        return catalog_entry(thread, name)['name'][:60]
    named = source_section(thread['source'], name).get('label')
    if named:
        return named[:60]
    return name.replace('-', ' ').title()[:60]


def _section_for_new_list(contract, key, override=None):
    _, thread_id, name = key.split('.')
    thread = contract['coverage_threads'][thread_id]
    section = {'from': key, 'label': _section_label_for(contract, key, override)}
    layout = source_section(thread['source'], name).get('layout')
    if layout:
        section['layout'] = layout
    return section


def _view_covers_key(view, key):
    contract_id, thread_id, _ = key.split('.')
    return any(s['from'] in (key, f'{contract_id}.{thread_id}.*') for s in view['sections'])


def earlier_section(view, key):
    """How this view showed a stream before it was removed: its section, and the sections that stood before it."""
    for row in reversed(contract_api.versions('view', view['id'])['versions']):
        try:
            sections = read_json(contract_api.history_dir('view', view['id']) / (row['version'] + '.json'))['sections']
        except (ValueError, OSError, KeyError):
            continue
        for i, section in enumerate(sections):
            if section['from'] == key:
                return section, [s['from'] for s in sections[:i]]
    return None, []


def plan_view_sync(base, document, only_views=None, section_labels=None, restore=False):
    """Plan view updates, selective omissions and conflicts when a contract's lists change. `restore`: an undo, so a
    stream that comes back is shown again as it was, in its old place."""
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
    for view_id in contract_api.listed('view'):
        try:
            view = contract_api.load('view', view_id)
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
                was, before = earlier_section(view, new_key) if restore else (None, [])
                if was:
                    here = [s['from'] for s in new_sections]
                    place = next((here.index(k) + 1 for k in reversed(before) if k in here), 0)
                    new_sections.insert(place, dict(was, **({'label': labels[new_key][:60]} if labels.get(new_key) else {})))
                    actions.append({'op': 'add', 'list': new_key})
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


def contracts_for_view(view, updated_contract):
    ids = dict.fromkeys(s['from'].split('.')[0] for s in view['sections'])
    return [updated_contract if cid == updated_contract['id'] else contract_api.load('contract', cid) for cid in ids]
