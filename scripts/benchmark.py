#!/usr/bin/env python3
"""Replay completed feeds locally. Freeze once, rate blind, report from the saved decisions."""
import argparse
from collections import Counter
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contract as config  # noqa: E402
from common import PLUGIN, digest, read_json, require, state_home, write_json  # noqa: E402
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
    return {'section': record['section'], 'title': title[:240], 'text': body[:480]}


def replay(case, settings=None):
    """Re-score without the original run folders. Preserve the final key tie-break via ordinal."""
    records = [dict(fields, key=i, needs_you=False) for i, fields in enumerate(case['inputs'])]
    ranked = ranking.rank(None, records, case['at'], settings or case['settings'])['ranked']
    return [r['id'] for r in ranked]


def snapshot(states, view):
    """Use only the prefix up to this edition. The live feed reads the same rolling window."""
    state = states[-1]
    now = state['started']
    start = time.perf_counter()
    feed = ranking.order(state['run']['id'], view, now, state['contracts'], states=states)
    posts = feed['ranked']
    orders = {'ranked': posts, 'newest': sorted(posts, key=ranking.tie), 'rotation': ranking.plain(posts, view)}
    elapsed = round(1000 * (time.perf_counter() - start), 3)
    candidates = {r['key'] for r in posts}
    for rows in orders.values():
        require(len(rows) == len(candidates) and {r['key'] for r in rows} == candidates,
                'All three orders must cover the same unique candidates')
    held = controls(state, view, candidates | {r['key'] for r in feed['pinned']})
    # Strip raw identifiers, URLs, proofs, sender fields, contract queries and account details.
    keys = {r['key']: digest(r['key']) for r in posts + held}
    inputs = [{'id': keys[r['key']], 'list': r['list'], 'first_found': r['first_found'],
               'published': r.get('published'), 'scores': {'relevance': (r.get('scores') or {}).get('relevance', 1.0)},
               'engagement': {'likes': ranking.figure(r)}} for r in sorted(posts, key=lambda r: r['key'])]
    return {'day': day(state), 'at': now, 'pinned': len(feed['pinned']),
            'inputs': inputs, 'settings': {k: {'feed': ranking.settings(v)} for k, v in state['contracts'].items()},
            'revisions': {k: v['revision'] for k, v in state['contracts'].items()},
            'charged_micro': state.get('charged_micro'), 'replay_ms': elapsed,
            'orders': {m: [keys[r['key']] for r in rows] for m, rows in orders.items()},
            'held': [keys[r['key']] for r in held],
            'cards': {keys[r['key']]: card(r) for r in posts + held}}


def review_ids(case):
    keys = set(case['held'])
    for order in case['orders'].values():
        keys.update(order[:TOP])
    return sorted(keys, key=lambda k: digest([case['day'], k]))


def freeze(states, view, days, holdout, through=None):
    """Last completed run per UTC day. Reserve whole days and purge overlapping windows."""
    require(days > holdout >= 1, 'Reserve at least one day and leave at least one day to review')
    latest = {day(s): i for i, s in enumerate(states) if through is None or day(s) <= through}
    require(len(latest) >= days, f'Only {len(latest)} completed days available. Reduce --days.')
    cases = [snapshot(states[:i+1], view) for i in list(latest.values())[-days:]]
    test = cases[-holdout:]
    reserved = set().union(*(set(c['cards']) for c in test))
    review, buffer = [], []
    for case in cases[:-holdout]:
        if reserved.intersection(case['orders']['ranked']):
            buffer.append(case['day'])
            continue
        for k in reserved.intersection(case['held']):
            case['held'].remove(k)
            del case['cards'][k]
        review.append(case)
    require(review, 'All earlier candidate windows overlap the holdout. Include more completed days.')
    require(any(c['orders']['ranked'] for c in review), 'No ranked posts in the review days')
    return {'schema': 'attention-benchmark/1', 'run': states[-1]['run']['id'], 'view': view['id'],
            'buffer': buffer, 'review': review, 'holdout': test}


def check_vote(vote, keys):
    require(isinstance(vote, dict) and set(vote) == {'key', 'grade', 'discovery', 'same_as'},
            'Supply a key, grade, discovery and same_as')
    key = vote['key']
    require(key in keys and vote['grade'] in GRADES, 'Unknown card or grade')
    require(type(vote['discovery']) is bool and
            (not vote['discovery'] or vote['grade'] in ('essential', 'worth')), 'A discovery must be useful')
    require(vote['same_as'] is None or vote['same_as'] in keys[:keys.index(key)],
            'Select an earlier story from this day')


def day_report(case, votes):
    keys = review_ids(case)
    top = {m: order[:TOP] for m, order in case['orders'].items()}
    graded = {k for k in keys if k in votes and votes[k]['grade'] != 'unsure'}
    essentials = {k for k in graded if votes[k]['grade'] == 'essential'}
    # Links to earlier cards are acyclic. Count extra coverage only within each method's ten.
    groups = {}
    for k in keys:
        parent = votes.get(k, {}).get('same_as')
        groups[k] = groups[parent] if parent else k
    lists = {r['id']: r['list'] for r in case['inputs']}
    methods = {}
    for m, ids in top.items():
        rated = graded.intersection(ids)
        methods[m] = {'slots': len(ids), 'judged': len(rated),
                      'lists': len({lists[k] for k in ids}),
                      'worthwhile': sum(votes[k]['grade'] in ('essential', 'worth') for k in rated),
                      'discoveries': sum(votes[k]['discovery'] for k in rated),
                      'repeats': len(rated) - len({groups[k] for k in rated}),
                      'missed_essentials': len(essentials.difference(ids))}
    complete = all(k in votes for k in keys)
    comparable = complete and all(row['judged'] == TOP for row in methods.values())
    return {'day': case['day'], 'revisions': case['revisions'], 'candidates': len(case['orders']['ranked']),
            'pinned_outside_ranking': case['pinned'], 'cards': len(keys), 'answered': len(votes),
            'unsure': len(votes) - len(graded), 'held_sample': len(case['held']),
            'held_essentials': len(essentials.intersection(case['held'])),
            'status': 'pending' if not complete else ('complete' if comparable else 'inconclusive'),
            'overlap_with_ranked': {m: len(set(top['ranked']).intersection(top[m])) for m in METHODS[1:]},
            'replay_ms': case['replay_ms'], 'charged_micro': case['charged_micro'], 'methods': methods}


def report(bundle, split, votes):
    days = [day_report(c, votes.get(c['day'], {})) for c in bundle[split]]
    complete = [d for d in days if d['status'] == 'complete']
    summary = {}
    for method in METHODS:
        total = Counter()
        for d in complete:
            total.update(d['methods'][method])
        summary[method] = dict(total) if complete else None
    comparisons = {}
    for other in METHODS[1:]:
        counts = Counter(win=0, tie=0, loss=0)
        for d in complete:
            delta = d['methods']['ranked']['worthwhile'] - d['methods'][other]['worthwhile']
            counts['win' if delta > 0 else 'loss' if delta < 0 else 'tie'] += 1
        comparisons[other] = dict(counts)
    return {'run': bundle['run'], 'view': bundle['view'], 'split': split,
            'days': days, 'buffer': bundle['buffer'], 'held_out_days': len(bundle['holdout']),
            'comparable_days': len(complete), 'complete_totals': summary, 'ranked_vs': comparisons,
            'replay_usd': 0, 'pending_days': sum(d['status'] == 'pending' for d in days),
            'inconclusive_days': sum(d['status'] == 'inconclusive' for d in days)}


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
        require(self.bundle['schema'] == 'attention-benchmark/1' and split in ('review', 'holdout'),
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
            states = ranking.run_states(args.run)
        if args.through:
            datetime.strptime(args.through, '%Y-%m-%d')
        days = args.days if args.days is not None else (len(states) if args.fixture else 8)
        holdout = args.holdout if args.holdout is not None else (1 if args.fixture else 2)
        bundle = freeze(states, view, days, holdout, args.through)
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
