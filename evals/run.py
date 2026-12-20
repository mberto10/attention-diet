"""Offline evaluation by default. See evals/README.md for supervised trials and live model checks."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

import quality
import workflows


def revision():
    try:
        return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=quality.HERE, text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def evaluator_digest():
    paths = [quality.HERE / name for name in ('run.py', 'quality.py', 'workflows.py')]
    paths.append(workflows.ROOT / 'tests/fixtures/feed-rss.xml')
    return quality.digest({p.name: p.read_text() for p in paths})


def offline():
    ranking = quality.replay()
    rules = [quality.classifiers(split=s) for s in ('dev', 'check')]
    trials = workflows.smoke()
    failures = []
    for edition in ranking['editions']:
        failures.extend(edition['day'] + '/' + name for name in edition['changed_orders'])
    if not ranking['pins_match']:
        failures.append('pinned items')
    for kind, ids in ranking['events']['new_errors'].items():
        failures.extend(kind + '/' + i for i in ids)
    for result in rules:
        failures.extend(r['id'] for r in result['cases'] if r['actual'] != r['expected'])
    failures.extend(r['host'] + '/' + r['case'] for r in trials if not r['passed'])
    return dict(mode='offline', ranking=ranking, classifiers=rules, reference_workflows=trials,
                failures=failures, passed=not failures)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command')
    prepare = commands.add_parser('prepare', help='create a fresh offline trial and print the agent prompt')
    prepare.add_argument('case', choices=workflows.TASKS)
    prepare.add_argument('--host', required=True, choices=workflows.TOOLS)
    grade = commands.add_parser('grade', help='check the resulting files after a supervised trial')
    for command in (prepare, grade):
        command.add_argument('--dir', type=Path, required=True)
    model = commands.add_parser('model', help='send synthetic text to a decision model (may incur charges)')
    model.add_argument('--live-model', required=True)
    model.add_argument('--budget-usd', required=True, type=float, help='stop after recorded spend reaches this amount')
    model.add_argument('--split', choices=['dev', 'check'], default='dev')
    args = parser.parse_args()
    if args.command == 'prepare':
        print(workflows.prepare(args.dir, args.case, args.host))
        return 0
    if args.command == 'grade':
        result = workflows.grade(args.dir)
        ok = result['passed']
    elif args.command == 'model':
        result = quality.classifiers(args.live_model, args.budget_usd, args.split)
        result['complete'] = ok = not any(r['error'] for r in result['cases'])
    else:
        result = offline()
        ok = result['passed']
    print(json.dumps(dict(schema=1, head=revision(), evaluator_digest=evaluator_digest(), **result),
                     indent=2, allow_nan=False))
    return 0 if ok else 1


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
