#!/usr/bin/env python3
"""What a run definition read, judged, kept and paid for over its last days, per list.

  usage.py --run ID [--view VIEW] [--days 14]

It reads the finished run folders only: no source, no model, no contract change. Beside what a list
judged and kept it says how its source did: `unavailable` counts the runs that could not read it, and
`quiet` marks a list with at least three complete reads, no gaps and no items in the period. And how its decision model did: `fallback` counts the items a second model answered,
`unanswered` those no model answered (held, and asked again by the next run). A list's cost is
what its source and its decision calls charged; run folders written before 2.25 hold the run's
total only, so `cost_since` says from when the per-list figures count.
"""
import argparse
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
import contract as contract_api  # noqa: E402
import history  # noqa: E402
import ranking  # noqa: E402

DAYS = 14
QUIET_RUNS = 3  # fewer reads say nothing about a source


def usd(micro):
    return round(micro / 1_000_000, 6)


def list_status(entry):
    if entry['status'] == 'done':
        return 'partial' if entry.get('errors') or adapters.coverage_failures(entry.get('coverage') or {}) else 'checked'
    return 'skipped' if entry['status'] == 'skipped' else 'failed'


def report(run, view, contracts, states, now=None, days=DAYS):
    """`states` is history.run_states: every finished run and Refresh of the run definition, oldest first."""
    now = time.time() if now is None else now
    window = [s for s in states if s['started'] > now - days * 86400]
    rows = {}
    for ident, contract in contracts.items():
        for thread, spec in contract['coverage_threads'].items():
            source = contract_api.load('source', spec['source'])
            for name in spec['lists']:
                key = f'{ident}.{thread}.{name}'
                section = ranking.section_for(view, key) if view else None
                label = f'{thread} / {name}' if not section else \
                    section['label'] if section['from'] == key else section['label'] + ' / ' + name
                rows[key] = {'list': key, 'name': label, 'source': spec['source'], 'service': source['service'],
                             'label': adapters.display(source),
                             'agent': adapters.reads_by(source) == 'agent', 'runs': 0, 'calls': 0, 'judged': 0, 'kept': 0,
                             'ruled': 0, 'ruled_kept': 0,  # of these, what a sort rule decided without a model
                             'fallback': 0, 'unanswered': 0,  # of the rest: a second model answered, or none did
                             'reads': 0, 'read': 0, 'partial': 0, 'unavailable': 0, 'quiet': False,  # how the source itself did
                             'charged_usd': None, 'status': None, 'checked': None}
    charged = {}
    cost_since = None
    for state in window:
        for key, entry in state['lists'].items():
            row = rows.get(key)
            if not row:
                continue  # a list the contract no longer has
            if state.get('refresh') and row['agent'] and entry['status'] == 'skipped':
                continue  # a Refresh without an agent leaves these streams alone: not a read that failed
            row['runs'] += 1
            row['calls'] += (entry.get('coverage') or {}).get('calls') or 0
            row['judged'] += len(entry['records'])
            row['kept'] += sum(1 for r in entry['records'] if r.get('kept'))
            ruled = [r for r in entry['records'] if r.get('sorted')]
            row['ruled'] += len(ruled)
            row['ruled_kept'] += sum(1 for r in ruled if r.get('kept'))
            asked = [r for r in entry['records'] if r.get('classifier') and not r.get('sorted')]
            row['fallback'] += sum(1 for r in asked if r.get('fallback'))
            row['unanswered'] += sum(1 for r in asked if not r.get('scores'))
            row['status'] = list_status(entry)
            coverage = entry.get('coverage') or {}
            row['reads'] += row['status'] in ('checked', 'partial')
            row['read'] += coverage.get('identified') or coverage.get('handed_over') or len(entry['records'])
            row['unavailable'] += row['status'] == 'failed'
            row['partial'] += row['status'] == 'partial'
            if row['status'] == 'checked':
                row['checked'] = entry.get('checked_at', state['started'])
            if 'charged_micro' in entry:
                charged[key] = charged.get(key, 0) + entry['charged_micro']
                cost_since = state['started'] if cost_since is None else cost_since
    for row in rows.values():  # read every time, never an item: a dead address, a query nothing matches
        row['quiet'] = row['reads'] >= QUIET_RUNS and row['reads'] == row['runs'] and not row['read'] and not row['partial']
    for key, micro in charged.items():
        rows[key]['charged_usd'] = usd(micro)
    latest = window[-1]['lists'] if window else {}
    return {'run': run['id'], 'days': days,
            'runs': sum(1 for s in window if not s.get('refresh')),
            'refreshes': sum(1 for s in window if s.get('refresh')),
            'charged_usd': usd(sum(s.get('charged_micro') or 0 for s in window)),
            'budget_usd': (run.get('budget') or {}).get('usd'),
            'judged': sum(r['judged'] for r in rows.values()), 'kept': sum(r['kept'] for r in rows.values()),
            'fallback': sum(r['fallback'] for r in rows.values()), 'unanswered': sum(r['unanswered'] for r in rows.values()),
            'quiet': sorted(r['name'] for r in rows.values() if r['quiet']),
            'unavailable': sorted(r['name'] for r in rows.values() if r['unavailable'] and not r['reads']),
            'lists_read': sum(1 for e in latest.values() if list_status(e) == 'checked'), 'lists_total': len(latest),
            'cost_since': cost_since,
            'lists': sorted(rows.values(), key=lambda r: (-r['judged'], r['name']))}


def for_run(run_id, view_id=None, now=None, days=DAYS):
    run = contract_api.load('run', run_id)
    view = contract_api.load('view', view_id or run['view'])
    contracts = {c: contract_api.load('contract', c) for c in run['contracts']}
    return report(run, view, contracts, history.run_states(run_id), now, days)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--run', required=True, help='an installed run id')
    parser.add_argument('--view', help='an installed view id, for the list names (default: the run\'s view)')
    parser.add_argument('--days', type=int, default=DAYS)
    args = parser.parse_args()
    try:
        print(json.dumps(for_run(args.run, args.view, days=args.days), ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
