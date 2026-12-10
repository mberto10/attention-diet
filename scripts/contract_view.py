#!/usr/bin/env python3
"""A contract in plain words: per coverage thread and list, what is read, how it is judged and what is kept."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
from common import read_json  # noqa: E402
import contract as contract_api  # noqa: E402


def keep_words(rule):
    if rule == 'every_post':
        return 'every new item'
    if 'threshold' in rule:
        return f'items scoring at least {rule["threshold"]:g}'
    floor = f', none below {rule["min"]:g}' if rule.get('min') else ''
    by = ' by upvotes' if rule.get('rank_by') == 'upvotes' else ''
    if 'top_share' in rule:
        return f'the best {round(rule["top_share"] * 100)}%{by}{floor}'
    return f'the best {rule["top"]}{by}{floor}'


def sort_words(rule):
    return 'items whose ' + ' and '.join(f'{field} has ' + ' or '.join(f'"{w}"' for w in words)
                                         for field, words in rule['match'].items())


def fetch_words(spec):
    if 'from' in spec:
        if spec['pool'] == 'sorted_out':
            rules = f' with {" or ".join(spec["by"])}' if spec.get('by') else ''
            return 'what ' + ' and '.join(spec['from']) + f' sorted out{rules}'
        return 'what ' + ' and '.join(spec['from']) + ' fetched but did not keep'
    kind, value = adapters.fetch_kind(spec)
    values = adapters.as_list(value)
    shown = ', '.join(str(v) for v in values[:3]) + (f' and {len(values) - 3} more' if len(values) > 3 else '')
    return f'{kind.replace("_", " ")}: {shown} (up to {spec["fetch"].get("max", adapters.DEFAULT_MAX)})'


def describe(contract):
    lines = [f'# {contract["id"]} · revision {contract["revision"]}']
    if contract.get('note'):
        lines.append(contract['note'])
    for thread_id, thread in contract['coverage_threads'].items():
        source = adapters.load(thread['source'])
        reader = 'read by the agent through ' + source['access'].get('connector', source['access']['type']) \
            if adapters.reads_by(source) == 'agent' else f'read through {source["access"]["type"]}'
        lines += ['', f'## {thread_id} · {source["id"]}, {reader}']
        for name, spec in thread['lists'].items():
            if 'watch' in spec:
                watch = spec['watch']
                on = f' on {" or ".join(watch["show_on"])}' if watch.get('show_on') else ''
                lines.append(f'- **{name}**: watches "{spec["fetch"]["watch"]}" with {len(watch["questions"])} question(s); '
                             f'shows one line when {watch["show_when"]}{on} reaches {watch["show_at"]:g} and a page is new')
                continue
            judge = f', judged by {spec["classify"]}' if spec.get('classify') else ''
            sort = ''.join(f'; {rule["then"]}s {sort_words(rule)} ({rule["name"]})' for rule in spec.get('sort', []))
            rest = ', the rest' if sort else ''
            lines.append(f'- **{name}**: {fetch_words(spec)}{sort}{rest}{judge}; keeps {keep_words(spec["keep"])}')
    lines += ['', '## Classifiers']
    for name, c in contract['classifiers'].items():
        lines.append(f'- **{name}** ({c["model"]}): ' + '; '.join(i['focus'] for i in c['interests'])
                     + (' Not: ' + '; '.join(c['exclude']) if c.get('exclude') else ''))
    if contract.get('feed'):
        import ranking  # noqa: E402  (a sibling module)
        feed = ranking.settings(contract)
        total = sum(feed['weights'].values())
        shares = ', '.join(f'{name} {round(100 * value / total)}%' for name, value in feed['weights'].items())
        lines += ['', '## Feed', f'The feed shows the last {feed["days"]} days and orders by {shares}. Freshness falls to 0 '
                  f'{feed["freshness_hours"]:g} hours after a run first found the item; each further item of one list found '
                  f'the same day counts {feed["repeat_decay"]:g} times the one before.']
    mirror = contract['memory'].get('mirror')
    lines += ['', f'Shown items are remembered in {contract["memory"]["directory"]}'
              + (f' and mirrored to Supermemory space {mirror["space"]}.' if mirror else '.')]
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--id')
    parser.add_argument('--file')
    args = parser.parse_args()
    try:
        document = contract_api.check('contract', read_json(args.file)) if args.file else contract_api.load('contract', args.id)
        print(describe(document))
    except (ValueError, OSError, KeyError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
