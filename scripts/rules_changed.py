"""What a changed rule means for stories that were already judged.

A rule the reader agreed to counts for the feed as it is now, not only for what comes next: the next check asks
the new wording about the stories the feed still shows, and takes out the ones it no longer keeps. One the reader
rated up stays. Undoing the change brings them back the same way. Nothing is judged again while the rules are the same.
`effect` shows the same thing before the reader agrees.

A question that was already put to the same model about the same item is never put again: a second answer differs a
little, and would move stories the change has nothing to do with. So only changed wording is asked, what `effect` showed
is what happens, and an undo puts back exactly what was there.
"""
import copy

import classify
import contract as contract_api
import history
import pipeline
import ranking
import traces
from common import digest, read_json, state_home, write_json

REMEMBERED = 20000  # answers to changed wording kept for the check after a preview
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
                if by and not record.get('watch') and record.get('held') not in ('No answer', 'Shown before'):
                    out.setdefault(key, {})[record['key']] = (record, by)
    return out


def answers_path():
    return state_home() / 'feed' / 'answers.json'


def answered_before(state, key, records):
    """{one question about one item, to one model: the number it answered}, from the finished runs."""
    wanted, out = {r['key'] for r in records}, {}
    content = state['sources'][pipeline.thread_of(state, key)['source']]['content']
    for past in history.run_states(state['run']['id']):
        entry = past['lists'].get(key)
        by = entry and rule(past['contracts'][entry['contract']], key)
        if not by or not by['classifier']:
            continue
        asked = classify.questions(by['classifier'], content)
        for record in entry['records']:
            answers = record.get('answers')
            if record['key'] in wanted and isinstance(answers, dict) and record.get('model') == by['classifier']['model']:
                sent = classify.body(classify.route(record['model'])[2], record, asked)
                out.update({digest([sent['model'], sent['state'], q]): answers[n] for n, q in sent['questions'].items() if n in answers})
    return out


def remembering(known, fresh, http=None, models=()):
    """The decisions call that asks only what `known` does not answer, and notes in `fresh` what one of these
    models answered; an answer by another model counts for nothing."""
    asked_for = {classify.route(m)[2]: m for m in models}
    def call(url, key_env, sent):
        ids = {n: digest([sent['model'], sent['state'], q]) for n, q in sent['questions'].items()}
        have = {n: {'type': q['type'], q['type']: known[ids[n]]} for n, q in sent['questions'].items() if ids[n] in known}
        rest = {n: q for n, q in sent['questions'].items() if n not in have}
        if not rest:
            return {'model': sent['model'].lstrip('~'), 'answers': have, 'usage': {'cost': 0, 'input_tokens': 0}}
        reply = (http or classify.post_json)(url, key_env, {**sent, 'questions': rest})
        got = reply.get('answers') if isinstance(reply.get('answers'), dict) else {}
        right = classify.serves(asked_for.get(sent['model'], sent['model']), str(reply.get('model') or ''))
        for name, q in rest.items() if right else ():
            answer = got.get(name)
            if isinstance(answer, dict) and type(answer.get(q['type'])) in (int, float):
                fresh[ids[name]] = answer[q['type']]
        return {**reply, 'answers': {**got, **have}}
    return call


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
    stored, fresh = read_json(answers_path()) if answers_path().is_file() else {}, {}
    by = contract['classifiers'].get(spec.get('classify'))
    models = [m for m in (by['model'], classify.fallback_of(by)) if m] if by else []
    known = {**stored, **answered_before(state, key, records)}
    pipeline.decide(alone, key, [{k: r.get(k) for k in pipeline.ITEM_FIELDS} for r in records], remembering(known, fresh, http, models), now)
    if fresh:
        write_json(answers_path(), dict(list({**stored, **fresh}.items())[-REMEMBERED:]))
    state['charged_micro'] = alone['charged_micro']
    return [r for r in entry['records'] if r.get('held') != 'No answer']


def compares(by):
    """A `top` rule compares the items of one check, so what it held back cannot be judged on its own."""
    return isinstance(by['keep'], dict) and 'top' in by['keep']


def held_before(state, states):
    """Items such a rule held back before it changed: worth asking again when a source still has them."""
    out = set()
    for key, items in judged(state['run']['id'], state['view'], state['contracts'], state['started'], states).items():
        now_by = rule(state['contracts'][key.split('.')[0]], key)
        if now_by and compares(now_by):
            out |= {k for k, (r, by) in items.items() if not r['kept'] and not r.get('withdrawn') and by != now_by}
    return out


def apply(state, view=None, http=None, now=None):
    """Ask the changed rules about what this feed judged lately, and note on the state what leaves, comes or stays.
    Every item asked gets a record, so the same rules never ask twice."""
    contracts, moment = state['contracts'], state['started']
    left = []
    for key, items in judged(state['run']['id'], view or state['view'], contracts, moment).items():
        entry, now_by = state['lists'].get(key), rule(contracts[key.split('.')[0]], key)
        if not entry or not now_by:
            continue
        have = {r['key'] for r in entry['records']}
        rows = [r for k, (r, by) in items.items() if by != now_by and k not in have
                and (r['kept'] or r.get('withdrawn') or not compares(now_by))]
        if not rows or pipeline.over_budget(state, now):
            continue
        liked = rated_up(contracts[key.split('.')[0]], key)
        before = {r['key']: r for r in rows}
        for record in ask(state, key, rows, http, now):
            was = before[record['key']]
            if was['kept'] and record['key'] in liked and not record['kept']:
                record.update(kept=True, held=None, reason='You rated it up, so it stays')
            if was['kept'] and record['kept']:
                record['stays'] = True  # in the feed already: nothing new
            elif was['kept'] or was.get('withdrawn') and not record['kept']:
                record['withdrawn'] = True
                left += [named(was)] if was['kept'] else []
            entry['records'].append({**record, 'asked_again': True})
    if left:
        state['left_feed'] = left
        state['notices'].append(f'{len(left)} {"story" if len(left) == 1 else "stories"} left the feed: your changed rules no longer keep them')


def named(record):
    return {'title': record.get('title') or (record.get('text') or '')[:100], 'url': record.get('url')}


def rated_up(contract, key):
    return {k for (_, k), row in traces.labels(contract, key).items() if row['label'] == 'like'}


def effect(run, contract_id, document, http=None, now=None):
    """What a changed contract would do to the stories of the feed's window. Changes nothing."""
    state = pipeline.new_state(None, [contract_id], test=True, now=now, drafts={contract_id: document})
    state['run'] = run
    state['budget'] = run.get('budget') or state['budget']
    view = contract_api.load('view', run['view'])
    if view.get('target') != 'server' and contract_api.path_for('view', run['id'] + '-feed').is_file():
        view = contract_api.load('view', run['id'] + '-feed')
    old = contract_api.load('contract', contract_id)
    leave, appear, looked, notes = [], [], 0, []

    def row(record, key):
        return {**named(record), 'list': key, 'reason': record['reason']}

    for key, items in judged(run['id'], view, {contract_id: old}, state['started']).items():
        new_by = rule(document, key)
        rows = [r for r, _ in reversed(list(items.values()))]
        if new_by is None:
            leave += [row({**r, 'reason': 'The stream is removed'}, key) for r in rows if r['kept']]
            continue
        if new_by == rule(old, key):
            continue
        if compares(new_by):
            rows = [r for r in rows if r['kept']]
            notes.append(f'{key} keeps only the best of each check: try it with `trial` to see what it would add')
        rows = rows[:ASKED]
        looked += len(rows)
        was = {r['key']: r['kept'] for r in rows}
        liked = rated_up(old, key)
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
