#!/usr/bin/env python3
"""Replay completed feeds locally. Freeze once, rate blind, report from the saved decisions."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import secrets
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as config  # noqa: E402
from common import PLUGIN, digest, read_json, require, state_home, write_json  # noqa: E402
import cross_source  # noqa: E402
import history  # noqa: E402
import ranking  # noqa: E402
import feed_server  # noqa: E402
from views import safe_json  # noqa: E402

METHODS = ('ranked', 'newest', 'rotation')
TOP = 10
GRADES = ('essential', 'worth', 'pass', 'unsure')


def day(state):
    return datetime.fromtimestamp(state['started'], timezone.utc).date().isoformat()


def controls(state, view, seen):
    """Two high scoring misses from public lists. Never resurface inbox rules or hard exclusions."""
    pool = {}
    for key, entry in state['lists'].items():
        section = ranking.section_for(view, key)
        if not section or section.get('layout') == 'box':
            continue
        ident, thread, _ = key.split('.')
        source = state['contracts'][ident]['coverage_threads'][thread]['source']
        if state['sources'][source]['content'] != 'public_posts':
            continue
        for r in entry['records']:
            if r['kept'] or r['key'] in seen or r.get('held') not in ('Weak match', 'Below the cut of its list'):
                continue
            if (r.get('rank') or 0) >= (pool.get(r['key'], {}).get('rank') or 0):
                pool[r['key']] = dict(r, section=section['label'])
    return sorted(pool.values(), key=lambda r: (-(r.get('rank') or 0), r['key']))[:2]


def card(record):
    """Retain a short, consistent original excerpt for both included and held-back items."""
    title = ' '.join((record.get('title') or '').split())
    body = ' '.join((record.get('text') or '').split())
    if title and body.startswith(title):
        body = body[len(title):].lstrip()
    if record.get('updates'):
        upd_titles = '; '.join(' '.join((u.get('title') or '').split())[:100] for u in record['updates'])
        suffix = f' [Updates: {upd_titles}]'
        body = (body[:max(0, 480 - len(suffix))].rstrip() + suffix).strip()
    return {'section': record['section'], 'title': title[:240], 'text': body[:480]}


def replay(case, settings=None, mode=None):
    """Re-score without the original run folders. Preserve the final key tie-break via ordinal."""
    if settings is not None:
        cfg = settings
    elif mode == 'cross_source':
        raw_cfg = case.get('raw_settings') or case['settings']
        cfg = {k: {'feed': ranking.settings(v, mode_override='cross_source')} for k, v in raw_cfg.items()}
    else:
        cfg = case['settings']
    cross_cids = {k for k, v in cfg.items() if (v.get('feed') or {}).get('mode') == 'cross_source'}
    raw_inputs = [
        fields for fields in case['inputs']
        if fields.get('baseline', True) or fields['list'].split('.')[0] in cross_cids
    ]
    records = []
    for i, fields in enumerate(raw_inputs):
        rec = dict(fields, key=i, needs_you=False)
        if fields['list'].split('.')[0] in cross_cids and 'cs_first_found' in fields:
            rec['first_found'] = fields['cs_first_found']
        records.append(rec)
    ranked = ranking.rank(None, records, case['at'], cfg)['ranked']
    return [r['id'] for r in ranked]


def snapshot(states, view, candidate=None):
    """Use only the prefix up to this edition. The live feed reads the same rolling window."""
    state = states[-1]
    now = state['started']
    start = time.perf_counter()
    base_cross = any(ranking.settings(v).get('mode') == 'cross_source' for v in state['contracts'].values())
    use_cross = base_cross or (candidate == 'cross_source')
    base_records, _ = ranking.eligible(state['run']['id'], view, now, state['contracts'], states=states)
    feed = {**ranking.rank(view, base_records, now, state['contracts']), 'last_checked': states[-1]['started'] if states else None}
    posts = feed['ranked']
    orders = {'ranked': posts, 'newest': sorted(posts, key=ranking.tie), 'rotation': ranking.plain(posts, view)}
    cs_records = []
    if candidate == 'cross_source':
        cs_contracts = {k: {**v, 'feed': ranking.settings(v, mode_override='cross_source')}
                        for k, v in state['contracts'].items()}
        cs_records, _ = ranking.eligible(state['run']['id'], view, now, cs_contracts, states=states)
        cs_feed = ranking.rank(view, cs_records, now, cs_contracts)
        orders['cross_source'] = cs_feed['ranked']
    elapsed = round(1000 * (time.perf_counter() - start), 3)
    candidates = {r['key'] for r in posts}
    for m, rows in orders.items():
        if m == 'cross_source':
            continue  # cross_source can collapse duplicates and include below-list-cut public survivors
        require(len(rows) == len(candidates) and {r['key'] for r in rows} == candidates,
                'All three orders must cover the same unique candidates')
    # Keep miss controls anchored to baseline candidates so held sample stays comparable across arms.
    held = controls(state, view, candidates | {r['key'] for r in feed['pinned']})
    # Strip raw identifiers, URLs, proofs, sender fields, contract queries and account details.
    all_records = {}
    for r in held:
        all_records[r['key']] = r
    for r in posts:
        all_records[r['key']] = r
    if candidate == 'cross_source':
        # Prefer cross_source's enriched card (with collapsed update summary) if a key appears in both
        for r in orders['cross_source']:
            if r['key'] not in all_records or r.get('updates'):
                all_records[r['key']] = r
    base_pool = [r for r in base_records if not r.get('needs_you')]
    baseline_keys = {r['key'] for r in base_pool}
    pool_records = {r['key']: r for r in base_pool}
    cs_by_key = {r['key']: r for r in cs_records if not r.get('needs_you')}
    for k, r in cs_by_key.items():
        pool_records.setdefault(k, r)
    keys = {k: digest(k) for k in set(all_records) | set(pool_records)}
    inputs = []
    for r in sorted(pool_records.values(), key=lambda r: r['key']):
        sc = r.get('scores') or {}
        if use_cross:
            row_scores = {'relevance': sc['relevance']} if sc.get('relevance') is not None else {}
        else:
            row_scores = {'relevance': sc['relevance'] if sc.get('relevance') is not None else 1.0}
        if sc.get('evidence') is not None:
            row_scores['evidence'] = sc['evidence']
            if sc.get('evidence_max') is not None:
                row_scores['evidence_max'] = sc['evidence_max']
            if sc.get('evidence_label') is not None:
                row_scores['evidence_label'] = sc['evidence_label']
        item = {'id': keys[r['key']], 'list': r['list'], 'first_found': r['first_found'],
                'published': r.get('published'), 'scores': row_scores,
                'engagement': {'likes': ranking.figure(r)}}
        if use_cross:
            item['baseline'] = r['key'] in baseline_keys
            cs_rec = cs_by_key.get(r['key'])
            if cs_rec is not None and cs_rec['first_found'] != r['first_found']:
                item['cs_first_found'] = cs_rec['first_found']
            # Clustering uses the entire headline. Only the blind card has a display limit.
            item['title'] = r.get('title') or ''
            item['text'] = (r.get('text') or '')[:240]
            item['must_show'] = bool(r.get('must_show'))
            item['primary_domain'] = cross_source.is_primary_domain(r)
            item['publisher'] = digest(cross_source.publisher(r))
            c_url = cross_source.canonical_url(r.get('url'))
            if c_url:
                item['url_group'] = digest(c_url)
            a_key = cross_source.author_key(r)
            if a_key:
                item['author_id'] = digest(a_key)
        inputs.append(item)
    snap = {'day': day(state), 'at': now, 'pinned': len(feed['pinned']),
            'inputs': inputs, 'settings': {k: {'feed': ranking.settings(v)} for k, v in state['contracts'].items()},
            'revisions': {k: v['revision'] for k, v in state['contracts'].items()},
            'charged_micro': state.get('charged_micro'), 'replay_ms': elapsed,
            'orders': {m: [keys[r['key']] for r in rows] for m, rows in orders.items()},
            'held': [keys[r['key']] for r in held],
            'cards': {keys[k]: card(r) for k, r in all_records.items()}}
    if use_cross:
        snap['raw_settings'] = {k: {'feed': dict(v.get('feed') or {})} for k, v in state['contracts'].items()}
    for method in ('ranked', 'cross_source'):
        if method in snap['orders']:
            require(replay(snap, mode=method) == snap['orders'][method],
                    f'Cannot freeze {snap["day"]}: {method} replay differs from the original order')
    return snap


def review_ids(case):
    keys = set(case['held'])
    for order in case['orders'].values():
        keys.update(order[:TOP])
    return sorted(keys, key=lambda k: digest([case['day'], k]))


def freeze(states, view, days, holdout, through=None, candidate=None):
    """Last completed run per UTC day. Reserve whole days and purge overlapping windows."""
    require(days > holdout >= 1, 'Reserve at least one day and leave at least one day to review')
    require(candidate in (None, 'cross_source'), 'Unsupported candidate arm')
    latest = {day(s): i for i, s in enumerate(states) if through is None or day(s) <= through}
    require(len(latest) >= days, f'Only {len(latest)} completed days available. Reduce --days.')
    cases = [snapshot(states[:i+1], view, candidate=candidate) for i in list(latest.values())[-days:]]
    test = cases[-holdout:]
    reserved = set().union(*(set(c['cards']) for c in test))
    review, buffer = [], []
    for case in cases[:-holdout]:
        shown_in_case = set().union(*(set(ids) for ids in case['orders'].values()))
        if reserved.intersection(shown_in_case):
            buffer.append(case['day'])
            continue
        for k in reserved.intersection(case['held']):
            case['held'].remove(k)
            del case['cards'][k]
        review.append(case)
    require(review, 'All earlier candidate windows overlap the holdout. Include more completed days.')
    require(any(c['orders']['ranked'] for c in review), 'No ranked posts in the review days')
    out = {'schema': 'attention-benchmark/2', 'run': states[-1]['run']['id'], 'view': view['id'],
           'buffer': buffer, 'review': review, 'holdout': test}
    if candidate:
        out['methods'] = list(METHODS) + [candidate]
    return out


def check_vote(vote, keys):
    require(isinstance(vote, dict) and set(vote) == {'key', 'grade', 'discovery', 'same_as'},
            'Supply a key, grade, discovery and same_as')
    key = vote['key']
    require(key in keys and vote['grade'] in GRADES, 'Unknown card or grade')
    require(type(vote['discovery']) is bool and
            (not vote['discovery'] or vote['grade'] in ('essential', 'worth')), 'A discovery must be useful')
    require(vote['same_as'] is None or vote['same_as'] in keys[:keys.index(key)],
            'Select an earlier story from this day')


def discounted_gain(ids, groups, votes):
    """DCG at ten. Only the first appearance of each story earns credit."""
    seen = set()
    gain = 0.0
    points = {'essential': 2, 'worth': 1, 'pass': 0}
    for position, key in enumerate(ids, 1):
        if groups[key] not in seen:
            gain += points[votes[key]['grade']] / math.log2(position + 1)
            seen.add(groups[key])
    return round(gain, 4)


def day_report(case, votes):
    keys = review_ids(case)
    order_names = list(case['orders'])
    top = {m: order[:TOP] for m, order in case['orders'].items()}
    graded = {k for k in keys if k in votes and votes[k]['grade'] != 'unsure'}
    essentials = {k for k in graded if votes[k]['grade'] == 'essential'}
    # Links to earlier cards are acyclic. Count extra coverage and missed essentials at the story-group level.
    groups = {}
    for k in keys:
        parent = votes.get(k, {}).get('same_as')
        groups[k] = groups[parent] if parent else k
    essential_groups = {groups[k] for k in essentials}
    lists = {r['id']: r['list'] for r in case['inputs']}
    methods = {}
    for m, ids in top.items():
        rated = graded.intersection(ids)
        covered_groups = {groups[k] for k in rated}
        methods[m] = {'slots': len(ids), 'judged': len(rated),
                      'lists': len({lists[k] for k in ids if k in lists}),
                      'dcg_at_10': discounted_gain(ids, groups, votes) if len(rated) == TOP else None,
                      'worthwhile': sum(votes[k]['grade'] in ('essential', 'worth') for k in rated),
                      'discoveries': sum(votes[k]['discovery'] for k in rated),
                      'repeats': len(rated) - len(covered_groups),
                      'missed_essentials': len(essential_groups.difference(covered_groups))}
    complete = all(k in votes for k in keys)
    comparable = complete and all(row['judged'] == TOP for row in methods.values())
    return {'day': case['day'], 'revisions': case['revisions'], 'candidates': len(case['orders']['ranked']),
            'pinned_outside_ranking': case['pinned'], 'cards': len(keys), 'answered': len(votes),
            'unsure': len(votes) - len(graded), 'held_sample': len(case['held']),
            'held_essentials': len(essentials.intersection(case['held'])),
            'status': 'pending' if not complete else ('complete' if comparable else 'inconclusive'),
            'overlap_with_ranked': {m: len(set(top['ranked']).intersection(top[m])) for m in order_names if m != 'ranked'},
            'replay_ms': case['replay_ms'], 'charged_micro': case['charged_micro'], 'methods': methods}


def report(bundle, split, votes):
    days = [day_report(c, votes.get(c['day'], {})) for c in bundle[split]]
    complete = [d for d in days if d['status'] == 'complete']
    method_names = tuple(bundle.get('methods') or METHODS)
    summary = {}
    for method in method_names:
        total = Counter()
        for d in complete:
            total.update(d['methods'][method])
        summary[method] = dict(total) if complete else None
    comparisons = {}
    for other in [m for m in method_names if m != 'ranked']:
        counts = Counter(win=0, tie=0, loss=0)
        for d in complete:
            delta = d['methods']['ranked']['worthwhile'] - d['methods'][other]['worthwhile']
            counts['win' if delta > 0 else 'loss' if delta < 0 else 'tie'] += 1
        comparisons[other] = dict(counts)
    out = {'run': bundle['run'], 'view': bundle['view'], 'split': split,
           'days': days, 'buffer': bundle['buffer'], 'held_out_days': len(bundle['holdout']),
           'comparable_days': len(complete), 'complete_totals': summary, 'ranked_vs': comparisons,
           'replay_usd': 0, 'pending_days': sum(d['status'] == 'pending' for d in days),
           'inconclusive_days': sum(d['status'] == 'inconclusive' for d in days)}
    if 'cross_source' in method_names:
        cs_vs = {}
        for other in [m for m in method_names if m != 'cross_source']:
            counts = Counter(win=0, tie=0, loss=0)
            for d in complete:
                delta = d['methods']['cross_source']['worthwhile'] - d['methods'][other]['worthwhile']
                counts['win' if delta > 0 else 'loss' if delta < 0 else 'tie'] += 1
            cs_vs[other] = dict(counts)
        out['cross_source_vs'] = cs_vs
    return out


def folder(ident):
    require(re.fullmatch(config.ID_PATTERN, ident), 'Use a short lowercase benchmark ID')
    return state_home() / 'benchmarks' / ident


def save(ident, bundle):
    dest = folder(ident)
    require(not dest.exists(), 'This benchmark already exists. Choose a new ID to keep the original frozen.')
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    write_json(dest / 'snapshot.json', bundle)
    write_json(dest / 'review-report.json', report(bundle, 'review', {}))


class Review:
    """A local evaluation. No live feed labels or card state are read or written."""
    def __init__(self, ident, split='review'):
        self.path = folder(ident)
        self.bundle = read_json(self.path / 'snapshot.json')
        require(self.bundle['schema'] in ('attention-benchmark/1', 'attention-benchmark/2') and split in ('review', 'holdout'),
                'Unknown benchmark format or split')
        self.split = split
        self.days = {c['day']: c for c in self.bundle[split]}
        self.lock = threading.Lock()
        self.votes_file = self.path / (split + '-votes.json')
        self.report_file = self.path / (split + '-report.json')

    def votes(self):
        return read_json(self.votes_file) if self.votes_file.exists() else {}

    def blind(self):
        votes = self.votes()
        return [{'day': d, 'cards': [dict(case['cards'][k], key=k) for k in review_ids(case)],
                 'votes': votes.get(d, {})} for d, case in self.days.items()]

    def judge(self, body):
        require(isinstance(body, dict) and isinstance(body.get('day'), str) and body['day'] in self.days,
                'Choose a review day')
        day_id = body['day']
        vote = body.get('vote')
        check_vote(vote, review_ids(self.days[day_id]))
        with self.lock:
            votes = self.votes()
            votes.setdefault(day_id, {})[vote['key']] = vote
            write_json(self.votes_file, votes)
            result = report(self.bundle, self.split, votes)
            write_json(self.report_file, result)
            return {'answered': sum(d['answered'] for d in result['days'])}

    def results(self):
        result = report(self.bundle, self.split, self.votes())
        require(not result['pending_days'], 'Finish rating the shuffled items to reveal the results')
        return result


def make_server(review, port=0):
    """An isolated review origin with no live feed actions, remote media or rank metadata."""
    token = secrets.token_urlsafe(24)
    template = (PLUGIN / 'interfaces/benchmark/template.html').read_text()

    def page():
        return template.replace('$session', safe_json({'token': token, 'days': review.blind()}))

    handler = feed_server.local_handler(token, page, {'/results': review.results}, {'/judge': review.judge},
                                        policy="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                                               "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
    return ThreadingHTTPServer(('127.0.0.1', port), handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('freeze')
    create.add_argument('--run')
    create.add_argument('--view')
    create.add_argument('--days', type=int)
    create.add_argument('--holdout', type=int)
    create.add_argument('--through', help='last UTC date, YYYY-MM-DD')
    create.add_argument('--fixture', action='store_true', help='use the offline synthetic example')
    create.add_argument('--candidate', choices=['cross_source'], help='include a candidate ranking arm alongside the baseline')
    show = commands.add_parser('report')
    show.add_argument('--holdout', action='store_true', help='report on reserved days')
    serve = commands.add_parser('review')
    serve.add_argument('--holdout', action='store_true', help='explicitly open the reserved split')
    serve.add_argument('--no-browser', action='store_true')
    for command in (create, show, serve):
        command.add_argument('--id', required=True)
    args = parser.parse_args()
    if args.command == 'freeze':
        if args.fixture:
            require(not (args.run or args.view), 'The fixture is independent of installed runs')
            fixture = read_json(PLUGIN / 'evals/feed/fixture.json')
            states, view = fixture['states'], fixture['view']
        else:
            require(args.run and args.view, 'Supply --run and --view or use --fixture')
            run = config.load('run', args.run)
            view = config.load('view', args.view)
            config.check_view_against(view, [config.load('contract', c) for c in run['contracts']])
            states = history.run_states(args.run)
        if args.through:
            datetime.strptime(args.through, '%Y-%m-%d')
        days = args.days if args.days is not None else (len(states) if args.fixture else 8)
        holdout = args.holdout if args.holdout is not None else (1 if args.fixture else 2)
        bundle = freeze(states, view, days, holdout, args.through, candidate=args.candidate)
        save(args.id, bundle)
        print(folder(args.id))
    else:
        review = Review(args.id, 'holdout' if args.holdout else 'review')
        if args.command == 'review':
            return feed_server.run_server(make_server(review), launch=not args.no_browser)
        print(json.dumps(report(review.bundle, review.split, review.votes()), indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(str(exc))
