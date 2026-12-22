#!/usr/bin/env python3
"""What the explore skill needs to widen a contract with the reader: what is there, and a stream tried first.

  context   The run's lists, the classifiers' interests, their usage and the reader's marks.   --run ID
  effect    What a patch would do to the feed as it is: the stories that would leave, and the held ones that
            would appear. Asks the decision model about the recent items again; installs nothing.
            --run ID --input - with {"contract", "patch"}
  trial     Read one list of a contract as a patch would leave it, as a test run: no memory, nothing
            shown, nothing installed. Prints the run folder and what was kept.
            --run ID --input - with {"contract", "patch", "list"}

Nothing here changes a contract: a stream the reader agrees to goes through contract.py prepare and
apply. Only explicit signals count: marks, comments and what the reader says.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import digest, require  # noqa: E402
import adapters  # noqa: E402
import contract as contract_api  # noqa: E402
import pipeline  # noqa: E402
import rules_changed  # noqa: E402
import traces  # noqa: E402
import usage  # noqa: E402

MARKS = 200  # the newest marks an agent is shown


def patched(contract_id, patch):
    """The contract as the patch leaves it, checked."""
    base = contract_api.load('contract', contract_id)
    document = contract_api.apply_patch(base, patch)
    document['revision'] = base['revision'] + 1
    return contract_api.check('contract', document)


def has_list(contract, key):
    _, thread, name = key.split('.')
    return name in (contract['coverage_threads'].get(thread) or {'lists': {}})['lists']


def trial(run_id, row, runner=None, opener=None, http=None, now=None):
    """A test run of one list of the patched contract, inside the run's budget. Lists only an agent
    reads come back as agent_tasks: hand their items to pipeline.py ingest with the printed dir."""
    run = contract_api.load('run', run_id)
    require(isinstance(row, dict) and set(row) == {'contract', 'patch', 'list'}, 'Supply contract, patch and list')
    require(row['contract'] in run['contracts'], 'contract names a contract of this run')
    document = patched(row['contract'], row['patch'])
    require(isinstance(row['list'], str) and len(row['list'].split('.')) == 3 and has_list(document, row['list']),
            'list names a list the patched contract has')
    state = pipeline.new_state(None, [row['contract']], test=True, only=row['list'], now=now, drafts={row['contract']: document})
    state['budget'] = run.get('budget') or state['budget']
    pipeline.collect(state, runner, opener, http, now)
    pipeline.save(state)
    kept = [{'title': r.get('title'), 'url': r.get('url'), 'text': (r.get('text') or '')[:300], 'reason': r['reason']}
            for r in pipeline.kept_records(state)]
    return {**pipeline.summary(state), 'kept': kept}


def effect(run_id, row, http=None, now=None):
    run = contract_api.load('run', run_id)
    require(isinstance(row, dict) and set(row) == {'contract', 'patch'}, 'Supply contract and patch')
    require(row['contract'] in run['contracts'], 'contract names a contract of this run')
    return rules_changed.effect(run, row['contract'], patched(row['contract'], row['patch']), http, now)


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
            'lists': lists, 'usage': usage.for_run(run_id, now=now), 'marks': marks[:MARKS]}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['context', 'effect', 'trial'])
    parser.add_argument('--run', required=True, help='an installed run id')
    parser.add_argument('--input', help='effect, trial: a JSON file, or - for stdin')
    args = parser.parse_args()
    try:
        if args.command == 'context':
            result = context(args.run)
        else:
            require(args.input, '--input is required')
            row = pipeline.read_input(args.input)
            result = effect(args.run, row) if args.command == 'effect' else trial(args.run, row)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
