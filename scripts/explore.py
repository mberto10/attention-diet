#!/usr/bin/env python3
"""Angles for a feed: a list worth adding, changing or dropping, tried first and applied only when the reader says so.

  context   What an agent needs to think of angles: the run's lists, their usage, the reader's marks,
            and the angles already open or turned down.            --run ID
  trial     Read one list of a contract as the patch would leave it, as a test run: no memory, nothing
            shown, nothing installed. Prints the run folder and what was kept.
            --run ID --input - with {"contract", "patch", "list"}
  propose   Store an angle for the reader to decide.              --run ID --input - (see FIELDS)
  list      The stored angles.                                    --run ID
  add       Apply an angle: its patch goes through a contract proposal, and the view gains or loses
            the list's section.                                   --run ID --angle A [--view V]
  dismiss   Turn an angle down.                                   --run ID --angle A

An angle holds a patch, not a prepared contract, so several can wait side by side: each is prepared
against the contract as it is when the reader adds it. Angles live in the state home under
explore/<run-id>.json. Only explicit signals count: marks, comments and what the reader says.
"""
import argparse
import json
from pathlib import Path
import secrets
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import digest, nonempty, read_json, require, state_home, write_json  # noqa: E402
import adapters  # noqa: E402
import contract as contract_api  # noqa: E402
import pipeline  # noqa: E402
import ranking  # noqa: E402
import traces  # noqa: E402
import usage  # noqa: E402

KINDS = ('add', 'change', 'drop')
FIELDS = ('title', 'why', 'kind', 'contract', 'list', 'patch', 'section', 'facts', 'samples')
FACTS = ('source', 'per_week', 'cost_week_usd', 'trial_kept', 'trial_judged')
MARKS = 200  # the newest marks an agent is shown
KEEP_DAYS = 60  # decided angles are remembered this long, so they are not proposed again


def path(run_id):
    require(isinstance(run_id, str) and run_id and '/' not in run_id and not run_id.startswith('.'), 'Invalid run id')
    return state_home() / 'explore' / (run_id + '.json')


def stored(run_id, now=None):
    now = time.time() if now is None else now
    file = path(run_id)
    angles = read_json(file)['angles'] if file.is_file() else []
    return [a for a in angles if a['status'] == 'open' or a.get('decided', now) > now - KEEP_DAYS * 86400]


def patched(angle):
    """The contract as the angle's patch leaves it, checked, and the installed one it started from."""
    base = contract_api.load('contract', angle['contract'])
    document = contract_api.apply_patch(base, angle['patch'])
    document['revision'] = base['revision'] + 1
    return contract_api.check('contract', document), base


def has_list(contract, key):
    _, thread, name = key.split('.')
    return name in (contract['coverage_threads'].get(thread) or {'lists': {}})['lists']


def checked(run, row):
    """One angle as an agent hands it over: only the known fields, and a patch that does what its kind says."""
    require(isinstance(row, dict) and set(row) <= set(FIELDS), 'An angle has only: ' + ', '.join(FIELDS))
    require(nonempty(row.get('title')) and len(row['title']) <= 80, 'title: up to 80 characters')
    require(nonempty(row.get('why')) and len(row['why']) <= 300, 'why: up to 300 characters, from the reader\'s marks or words')
    require(row.get('kind') in KINDS, 'kind is one of ' + ', '.join(KINDS))
    require(row.get('contract') in run['contracts'], 'contract names a contract of this run')
    key = row.get('list')
    require(isinstance(key, str) and len(key.split('.')) == 3 and key.split('.')[0] == row['contract'],
            'list is contract.thread.list, the list this angle adds, changes or drops')
    document, base = patched(row)
    before, after = has_list(base, key), has_list(document, key)
    require((before, after) == {'add': (False, True), 'change': (True, True), 'drop': (True, False)}[row['kind']],
            f'The patch does not {row["kind"]} {key}')
    section = row.get('section')
    require(section is None or (row['kind'] == 'add' and nonempty(section) and len(section) <= 40),
            'section: the label of the new list in the feed, up to 40 characters, for kind add only')
    facts = row.get('facts') or {}
    require(isinstance(facts, dict) and set(facts) <= set(FACTS), 'facts has only: ' + ', '.join(FACTS))
    require(all(isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0 for k, v in facts.items() if k != 'source')
            and isinstance(facts.get('source', ''), str), 'facts: source is text, the others are numbers')
    samples = row.get('samples') or []
    require(isinstance(samples, list) and len(samples) <= 5 and all(
        isinstance(s, dict) and set(s) <= {'title', 'url'} and nonempty(s.get('title'))
        and (s.get('url') is None or str(s['url']).startswith('https://')) for s in samples),
        'samples: up to 5 of {title, url}, an https url or none')
    return {'title': row['title'].strip(), 'why': ' '.join(row['why'].split()), 'kind': row['kind'], 'contract': row['contract'],
            'list': key, 'patch': row['patch'], 'section': section.strip() if section else None, 'facts': facts,
            'samples': [{'title': ' '.join(s['title'].split())[:160], 'url': s.get('url')} for s in samples]}


def propose(run_id, row, now=None):
    now = time.time() if now is None else now
    angle = checked(contract_api.load('run', run_id), row)
    angles = stored(run_id, now)
    require(not any(a['status'] == 'open' and a['list'] == angle['list'] and a['kind'] == angle['kind'] for a in angles),
            f'An open angle already wants to {angle["kind"]} {angle["list"]}; dismiss it first')
    angle.update(id=secrets.token_hex(6), status='open', created=now)
    write_json(path(run_id), {'angles': angles + [angle]})
    return public(angle)


def public(angle):
    """What a page or an agent reads of an angle: not the patch."""
    return {k: angle.get(k) for k in ('id', 'title', 'why', 'kind', 'list', 'section', 'facts', 'samples', 'status', 'created')}


def listing(run_id, now=None):
    return {'run': run_id, 'angles': [public(a) for a in stored(run_id, now)]}


def decide(run_id, angle_id, status, now=None):
    now = time.time() if now is None else now
    angles = stored(run_id, now)
    angle = next((a for a in angles if a['id'] == angle_id), None)
    require(angle and angle['status'] == 'open', 'No open angle ' + str(angle_id))
    angle.update(status=status, decided=now)
    return angles, angle


def dismiss(run_id, angle_id, now=None):
    angles, angle = decide(run_id, angle_id, 'dismissed', now)
    write_json(path(run_id), {'angles': angles})
    return public(angle)


def add(run_id, angle_id, view_ids=(), now=None):
    """Apply an open angle. The contract changes through a proposal, as every change does; then each
    named view gains a section for an added list, or loses the section of a dropped one."""
    run = contract_api.load('run', run_id)
    angles, angle = decide(run_id, angle_id, 'added', now)
    base = contract_api.load('contract', angle['contract'])
    prepared = contract_api.prepare({'reason': 'Explore: ' + angle['title'], 'patch': angle['patch']}, angle['contract'],
                                    expected_digest=digest(base))
    applied = contract_api.apply_proposal(prepared['proposal'])
    changed = []
    for view_id in dict.fromkeys([run['view'], *view_ids]):
        view = contract_api.load('view', view_id)
        sections = view['sections']
        if angle['kind'] == 'add' and not ranking.section_for(view, angle['list']):
            label = angle['section'] or angle['list'].split('.')[2].replace('-', ' ').capitalize()
            sections = sections + [{'from': angle['list'], 'label': label}]
        elif angle['kind'] == 'drop':
            sections = [s for s in sections if s['from'] != angle['list']]
        if sections == view['sections']:
            continue
        with contract_api.edit_lock():
            result = contract_api.install_document('view', dict(view, sections=sections))
            contract_api.log_change('view', view_id, None, 'Explore: ' + angle['title'], result['changes'])
        changed.append(view_id)
    write_json(path(run_id), {'angles': angles})
    return {**public(angle), 'revision': applied['revision'], 'views': changed}


def trial(run_id, row, runner=None, opener=None, http=None, now=None):
    """A test run of one list of the patched contract, inside the run's budget. Lists only an agent
    reads come back as agent_tasks: hand their items to pipeline.py ingest with the printed dir."""
    run = contract_api.load('run', run_id)
    require(isinstance(row, dict) and set(row) == {'contract', 'patch', 'list'}, 'Supply contract, patch and list')
    require(row['contract'] in run['contracts'], 'contract names a contract of this run')
    document, _ = patched(row)
    require(isinstance(row['list'], str) and len(row['list'].split('.')) == 3 and has_list(document, row['list']),
            'list names a list the patched contract has')
    state = pipeline.new_state(None, [row['contract']], test=True, only=row['list'], now=now, drafts={row['contract']: document})
    state['budget'] = run.get('budget') or state['budget']
    pipeline.collect(state, runner, opener, http, now)
    pipeline.save(state)
    kept = [{'title': r.get('title'), 'url': r.get('url'), 'text': (r.get('text') or '')[:300], 'reason': r['reason']}
            for r in pipeline.kept_records(state)]
    return {**pipeline.summary(state), 'kept': kept}


def context(run_id, now=None):
    run = contract_api.load('run', run_id)
    contracts = {c: contract_api.load('contract', c) for c in run['contracts']}
    lists, marks = [], []
    for ident, contract in contracts.items():
        for thread, spec in contract['coverage_threads'].items():
            source = contract_api.load('source', spec['source'])
            for name, rule in spec['lists'].items():
                lists.append({'list': f'{ident}.{thread}.{name}', 'source': spec['source'], 'service': source['service'],
                              'agent': adapters.reads_by(source) == 'agent',
                              **{k: rule[k] for k in ('fetch', 'from', 'watch', 'classify', 'keep') if k in rule}})
        titles = {(t['list'], t['key']): t for t in traces.load(contract)} if traces.enabled(contract) else {}
        for (list_key, key), row in traces.labels(contract).items():
            trace = titles.get((list_key, key)) or {}
            marks.append({'at': row['at'], 'list': list_key, 'label': row['label'], 'comment': row.get('comment'),
                          'title': trace.get('title'), 'text': (trace.get('text') or '')[:200], 'url': trace.get('url'),
                          'kept': trace.get('kept')})
    marks.sort(key=lambda m: m['at'], reverse=True)
    return {'run': run_id, 'budget': run.get('budget'),
            'contracts': {i: {'digest': digest(c), 'classifiers': {n: {k: v[k] for k in ('interests', 'exclude') if k in v}
                                                                   for n, v in c['classifiers'].items()}}
                          for i, c in contracts.items()},
            'lists': lists, 'usage': usage.for_run(run_id, now=now), 'marks': marks[:MARKS],
            'angles': [public(a) for a in stored(run_id, now)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['context', 'trial', 'propose', 'list', 'add', 'dismiss'])
    parser.add_argument('--run', required=True, help='an installed run id')
    parser.add_argument('--angle', help='add, dismiss: the angle id')
    parser.add_argument('--view', action='append', default=[], help='add: another view to change with the run\'s own (repeatable)')
    parser.add_argument('--input', help='trial, propose: a JSON file, or - for stdin')
    args = parser.parse_args()
    try:
        if args.command == 'context':
            result = context(args.run)
        elif args.command == 'list':
            result = listing(args.run)
        elif args.command in ('trial', 'propose'):
            require(args.input, '--input is required')
            result = (trial if args.command == 'trial' else propose)(args.run, pipeline.read_input(args.input))
        else:
            require(args.angle, '--angle is required')
            result = add(args.run, args.angle, args.view) if args.command == 'add' else dismiss(args.run, args.angle)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
