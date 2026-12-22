"""What a changed rule means for stories that were already judged.

A rule the reader agreed to counts for the feed as it is now, not only for what comes next: the next check asks
the new wording about the stories the feed still shows, and takes out the ones it no longer keeps. One the reader
rated up stays. Undoing the change brings them back the same way. Nothing is judged again while the rules are the same.
`effect` shows the same thing before the reader agrees.
"""
import copy

import contract as contract_api
import history
import pipeline
import ranking
import traces

ASKED = 300  # stories a preview of a change looks at, the newest first


def rule(contract, key):
    """What decides about an item of this list, without what it reads. None for a list the contract does not have."""
    _, thread, name = key.split('.')
    spec = (contract['coverage_threads'].get(thread) or {'lists': {}})['lists'].get(name)
    if spec is None or 'watch' in spec:
        return None
    return {'keep': spec['keep'], 'sort': spec.get('sort'), 'classifier': contract['classifiers'].get(spec.get('classify'))}


def judged(run_id, view, contracts, now, states=None):
    """{list: {key: (record, rule it was judged by)}}: the newest decision about each item of the feed's window."""
    out = {}
    for past in history.run_states(run_id) if states is None else states:
        for key, entry in past['lists'].items():
            contract = contracts.get(entry['contract'])
            if not contract or not ranking.section_for(view, key):
                continue
            if past['started'] < now - ranking.settings(contract)['days'] * 86400:
                continue
            by = rule(past['contracts'][entry['contract']], key)
            for record in entry['records']:
                if by and not record.get('watch') and record.get('held') != 'No answer':
                    out.setdefault(key, {})[record['key']] = (record, by)
    return out


def ask(state, key, records, http=None, now=None):
    """The same items judged by the state's contract. A `top` rule compares the items of one check, so here only its
    minimum counts. Charges the state."""
    contract = copy.deepcopy(state['contracts'][key.split('.')[0]])
    _, thread, name = key.split('.')
    spec = contract['coverage_threads'][thread]['lists'][name]
    if isinstance(spec['keep'], dict) and 'top' in spec['keep']:
        spec['keep']['top'] = len(records)
    entry = {'contract': contract['id'], 'thread': thread, 'list': name, 'records': []}
    alone = {**state, 'contracts': {**state['contracts'], contract['id']: contract}, 'lists': {key: entry}, 'shown_stories': []}
    pipeline.decide(alone, key, [{k: r.get(k) for k in pipeline.ITEM_FIELDS} for r in records], http, now)
    state['charged_micro'] = alone['charged_micro']
    return [r for r in entry['records'] if r.get('held') != 'No answer']


def held_before(state, states):
    """Items a rule held back that has changed since: worth asking again when a source still has them."""
    out = set()
    for key, items in judged(state['run']['id'], state['view'], state['contracts'], state['started'], states).items():
        now_by = rule(state['contracts'][key.split('.')[0]], key)
        out |= {k for k, (r, by) in items.items() if not r['kept'] and not r.get('withdrawn') and by != now_by}
    return out


def apply(state, view=None, http=None, now=None):
    """Ask the changed rules about what the feed shows, and note on the state what leaves and what comes back."""
    contracts, moment = state['contracts'], state['started']
    left = 0
    for key, items in judged(state['run']['id'], view or state['view'], contracts, moment).items():
        entry, now_by = state['lists'].get(key), rule(contracts[key.split('.')[0]], key)
        if not entry or not now_by:
            continue
        have = {r['key'] for r in entry['records']}
        rows = [r for k, (r, by) in items.items() if (r['kept'] or r.get('withdrawn')) and by != now_by and k not in have]
        if not rows or pipeline.over_budget(state, now):
            continue
        liked = {k for (_, k), row in traces.labels(contracts[key.split('.')[0]], key).items() if row['label'] == 'like'}
        before = {r['key']: r for r in rows}
        for record in ask(state, key, rows, http, now):
            if record['key'] in liked and not record['kept']:
                continue
            if not record['kept']:
                record['withdrawn'] = True
                left += bool(before[record['key']]['kept'])
            entry['records'].append({**record, 'asked_again': True})
    if left:
        state['notices'].append(f'{left} {"story" if left == 1 else "stories"} left the feed: your changed rules no longer keep them')


def effect(run, contract_id, document, http=None, now=None):
    """What a changed contract would do to the stories of the feed's window. Changes nothing."""
    state = pipeline.new_state(None, [contract_id], test=True, now=now, drafts={contract_id: document})
    state['budget'] = run.get('budget') or state['budget']
    view = contract_api.load('view', run['view'])
    if view.get('target') != 'server' and contract_api.path_for('view', run['id'] + '-feed').is_file():
        view = contract_api.load('view', run['id'] + '-feed')
    old = contract_api.load('contract', contract_id)
    leave, appear, looked, notes = [], [], 0, []

    def row(record, key):
        return {'title': record.get('title') or (record.get('text') or '')[:100], 'url': record.get('url'), 'list': key, 'reason': record['reason']}

    for key, items in judged(run['id'], view, {contract_id: old}, state['started']).items():
        new_by = rule(document, key)
        rows = [r for r, _ in reversed(list(items.values()))]
        if new_by is None:
            leave += [row({**r, 'reason': 'The stream is removed'}, key) for r in rows if r['kept']]
            continue
        if new_by == rule(old, key):
            continue
        if isinstance(new_by['keep'], dict) and 'top' in new_by['keep']:
            rows = [r for r in rows if r['kept']]
            notes.append(f'{key} keeps only the best of each check: try it with `trial` to see what it would add')
        rows = rows[:ASKED]
        looked += len(rows)
        was = {r['key']: r['kept'] for r in rows}
        liked = {k for (_, k), mark in traces.labels(old, key).items() if mark['label'] == 'like'}
        for record in ask(state, key, rows, http, now) if rows else ():
            if was[record['key']] and not record['kept'] and record['key'] not in liked:
                leave.append(row(record, key))
            elif record['kept'] and not was[record['key']]:
                appear.append(row(record, key))
    before = {i for i in contract_lists(old)}
    added = [i for i in contract_lists(document) if i not in before]
    if added:
        notes.append('New streams have nothing to compare yet: run `trial` for ' + ', '.join(added))
    return {'looked_at': looked, 'would_leave': leave, 'would_appear': appear, 'charged_usd': round(state['charged_micro'] / 1_000_000, 6),
            'notes': notes + state['notices']}


def contract_lists(contract):
    return [f'{contract["id"]}.{t}.{n}' for t, spec in contract['coverage_threads'].items() for n in spec['lists']]
