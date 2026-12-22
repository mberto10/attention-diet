#!/usr/bin/env python3
"""A contract in plain words: per coverage thread and list, what is read, how it is judged and what is kept."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
import classify  # noqa: E402
from common import read_json  # noqa: E402
import contract as contract_api  # noqa: E402


def keep_words(rule):
    if rule == 'every_post':
        return 'every new item'
    ev = f', evidence at least {rule["min_evidence"]:g}' if rule.get('min_evidence') is not None else ''
    if 'threshold' in rule:
        return f'items scoring at least {rule["threshold"]:g}{ev}'
    floor = f', none below {rule["min"]:g}' if rule.get('min') else ''
    by = ' by upvotes' if rule.get('rank_by') == 'upvotes' else ''
    if 'top_share' in rule:
        return f'the best {round(rule["top_share"] * 100)}%{by}{floor}{ev}'
    return f'the best {rule["top"]}{by}{floor}{ev}'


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


def window_words(fetch):
    if fetch.get('window_hours'):
        return f'last {fetch["window_hours"]:g} hours'
    if fetch.get('window_days'):
        return f'last {fetch["window_days"]:g} days'
    return None


def outline(run, view, contracts, states, now=None, days=14):
    """What a page needs to draw a run's contracts: each list with what it reads, its sort rules, its
    classifier, its keep rule and the section it reaches, with the counts of the last days and how many a sort rule decided; and each
    classifier once. Lists that share a classifier follow each other."""
    import ranking  # noqa: E402  (sibling modules)
    import usage  # noqa: E402
    counts = {row['list']: row for row in usage.report(run, view, contracts, states, now, days)['lists']}
    lists, judges = [], {}
    for ident, contract in contracts.items():
        for thread_id, thread in contract['coverage_threads'].items():
            source = adapters.load(thread['source'])
            agent = adapters.reads_by(source) == 'agent'
            for name, spec in thread['lists'].items():
                key = f'{ident}.{thread_id}.{name}'
                watch = spec.get('watch')
                judge = f'{ident}/{spec["classify"]}' if spec.get('classify') else None
                if judge and judge not in judges:
                    classifier = contract['classifiers'][spec['classify']]
                    row = {'id': judge, 'name': spec['classify'], 'model': classifier.get('model'),
                           'interests': [i['focus'] for i in classifier['interests']],
                           'exclude': list(classifier.get('exclude') or [])}
                    if classifier.get('rubric'):
                        row['rubric'] = {
                            'instruction': classifier['rubric']['instruction'],
                            'levels': [lvl['label'] for lvl in classifier['rubric']['levels']],
                        }
                    judges[judge] = row
                section = ranking.section_for(view, key)
                count = counts.get(key) or {}
                reads = f'watches "{spec["fetch"]["watch"]}" with {len(watch["questions"])} question(s)' if watch else fetch_words(spec)
                lists.append({
                    'list': key, 'contract': ident, 'name': name, 'service': source['service'], 'label': adapters.display(source),
                    'from': list(spec.get('from') or []), 'agent': agent,
                    'reader': (adapters.display(source) or source['access']['type']) if agent else None,
                    'reads': reads, 'window': window_words(spec.get('fetch') or {}),
                    'rules': [{'name': r['name'], 'then': r['then'], 'says': sort_words(r)} for r in spec.get('sort', [])],
                    'judge': judge, 'editable': not watch,
                    'keep': f'one line when {watch["show_when"]} reaches {watch["show_at"]:g}' if watch else keep_words(spec['keep']),
                    'threshold': None if watch or not isinstance(spec['keep'], dict) else spec['keep'].get('threshold', spec['keep'].get('min')),
                    'section': section['label'] if section else None,
                    'judged': count.get('judged', 0), 'kept': count.get('kept', 0),
                    'ruled': count.get('ruled', 0), 'ruled_kept': count.get('ruled_kept', 0), 'status': count.get('status')})
    first = {}
    for position, row in enumerate(lists):
        first.setdefault(row['judge'] or row['list'], position)
    lists.sort(key=lambda row: first[row['judge'] or row['list']])
    return {'run': run['id'], 'days': days, 'budget_usd': (run.get('budget') or {}).get('usd'),
            'contracts': [{'id': c['id'], 'revision': c['revision'], 'note': c.get('note')} for c in contracts.values()],
            'lists': lists, 'judges': list(judges.values())}


def describe(contract):
    lines = [f'# {contract["id"]} · revision {contract["revision"]}']
    if contract.get('note'):
        lines.append(contract['note'])
    for thread_id, thread in contract['coverage_threads'].items():
        source = adapters.load(thread['source'])
        reader = 'read by the agent through ' + (adapters.display(source) or source['access']['type']) \
            if adapters.reads_by(source) == 'agent' else f'read through {source["access"]["type"]}'
        lines += ['', f'## {thread_id} · {source["id"]}, {reader}']
        for name, spec in thread['lists'].items():
            if 'watch' in spec:
                watch = spec['watch']
                on = f' on {" or ".join(watch["show_on"])}' if watch.get('show_on') else ''
                lines.append(f'- **{name}**: watches "{spec["fetch"]["watch"]}" with {len(watch["questions"])} question(s); '
                             f'shows one line when {watch["show_when"]}{on} reaches {watch["show_at"]:g} and a page is new')
                continue
            judge = f', classified by {spec["classify"]}' if spec.get('classify') else ''
            sort = ''.join(f'; {rule["then"]}s {sort_words(rule)} ({rule["name"]})' for rule in spec.get('sort', []))
            rest = ', the rest' if sort else ''
            lines.append(f'- **{name}**: {fetch_words(spec)}{sort}{rest}{judge}; keeps {keep_words(spec["keep"])}')
    used = {spec['classify'] for thread in contract['coverage_threads'].values() for spec in thread['lists'].values()
            if spec.get('classify')}
    lines += ['', '## Classifiers']
    if not used:
        lines.append('None in use: no model filters this feed. Every new item is shown unless a sort rule drops it.')
    for name, c in contract['classifiers'].items():
        if name not in used:
            continue
        rubric_note = ''
        if c.get('rubric'):
            lvl_names = ', '.join(f'{i}:{lvl["label"]}' for i, lvl in enumerate(c['rubric']['levels']))
            rubric_note = f' Rubric ({c["rubric"]["instruction"]}): {lvl_names}.'
        models = c['model'] + (f', else {classify.fallback_of(c)}' if classify.fallback_of(c) else '')
        lines.append(f'- **{name}** ({models}): ' + '; '.join(i['focus'] for i in c['interests'])
                     + (' Not: ' + '; '.join(c['exclude']) if c.get('exclude') else '') + rubric_note)
    if contract.get('feed'):
        import ranking  # noqa: E402  (a sibling module)
        feed = ranking.settings(contract)
        total = sum(feed['weights'].values())
        shares = ', '.join(f'{name} {round(100 * value / total)}%' for name, value in feed['weights'].items())
        if feed.get('mode') == 'cross_source':
            cap = f', capped at {feed["max_items"]} stories' if feed.get('max_items') else ''
            lines += ['', '## Feed',
                      f'Cross-source mode shows the last {feed["days"]} days (pool up to {feed["candidate_pool"]}{cap}) '
                      f'and orders by {shares}. Unknown relevance uses neutral {feed["unknown_relevance"]:g}. '
                      f'Freshness falls to 0 {feed["freshness_hours"]:g} hours after publication (or discovery if undated); '
                      f'repeated items of one stream decay ×{feed["repeat_decay"]:g} and repeated authors decay ×{feed["author_decay"]:g}.']
        else:
            lines += ['', '## Feed', f'The feed shows the last {feed["days"]} days and orders by {shares}. Freshness falls to 0 '
                      f'{feed["freshness_hours"]:g} hours after a run first found the item; each further item of one stream or about one interest found '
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
