#!/usr/bin/env python3
"""The feed's order: the kept records of a run definition's last days as one ranked list.

  top   Print the first items of the feed as text, once by the score and once by the plain order
        "newest run first, lists taking turns", to compare the two.

It reads the run folders that already exist (~/.local/state/attention-diet/runs/*/state.json) and
counts only finished runs of the named definition that are not test runs. Sections come from the
installed view. Each record is scored from three inputs between 0 and 1:

  relevance   the classifier's relevance; 1 for a record kept by a sort rule or an every_post list
  freshness   1 when a run first found the item, falling linearly to 0 at freshness_hours
  engagement  the record's place among the kept records of its own list by upvotes or stars:
              the best gets 1, the worst 1/n; 0.5 without a figure or alone in its list

The weighted sum is multiplied by repeat_decay once for every higher-scored item of the same list
that was first found on the same day. The weights, freshness_hours, repeat_decay and the window in
days come from the `feed` block of the record's own contract; DEFAULTS apply to what it leaves out.

Records of a section with layout "box" are not ranked: they are pinned above the ranked posts,
newest first, for PIN_DAYS days whatever the window; the feed server takes out the ones that are
done, dismissed or snoozed. No model call, no network, and nothing here reads labels, card states
or clicks.
"""
import argparse
from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import read_json, state_home  # noqa: E402
import contract as contract_api  # noqa: E402

DEFAULTS = {'weights': {'relevance': 0.5, 'freshness': 0.3, 'engagement': 0.2},
            'freshness_hours': 72, 'repeat_decay': 0.85, 'days': 3}
PIN_DAYS = 14  # how long an item of a box section stays pinned, whatever the window


def run_states(run_id):
    """The finished, non-test run folders of one run definition, oldest first."""
    states = []
    for path in sorted((state_home() / 'runs').glob('*/state.json')):
        try:
            state = read_json(path)
        except (ValueError, OSError):
            continue
        finished = state.get('rendered') or state.get('refresh') == 'done'  # a scheduled run, or a completed Refresh
        if (state.get('run') or {}).get('id') == run_id and finished and not state.get('test'):
            states.append(dict(state, name=path.parent.name))
    return sorted(states, key=lambda s: (s['started'], s['name']))


def settings(contract):
    """A contract's feed block over the defaults."""
    block = (contract or {}).get('feed') or {}
    return {**DEFAULTS, **block, 'weights': {**DEFAULTS['weights'], **block.get('weights', {})}}


def section_for(view, list_key):
    """The view section that shows a list, named itself or by its thread (contract.thread.*), or None."""
    contract_id, thread, _ = list_key.split('.')
    for section in view['sections']:
        if section['from'] in (list_key, f'{contract_id}.{thread}.*'):
            return section
    return None


def kept(states, view, since, pinned_since):
    """Each kept record of the view's lists once: taken from the newest run, first found in the oldest.
    `since` maps a contract id to the start of its window; a box section's records count from `pinned_since`."""
    found, records = {}, {}
    for state in states:
        for key, entry in state['lists'].items():
            section = section_for(view, key)
            if not section:
                continue
            for record in entry['records']:
                if record['kept']:
                    found.setdefault(record['key'], state['started'])
                    box = section.get('layout') == 'box'
                    if state['started'] >= (pinned_since if box else since[key.split('.')[0]]):
                        records[record['key']] = dict(
                            record, run=state['name'], line=(state.get('lines') or {}).get(record['key']),
                            section=section.get('label'), needs_you=box,
                            first_found=found[record['key']])
    return list(records.values())


def figure(record):
    """The votes classify.upvotes reads, or None when the source reports none."""
    engagement = record.get('engagement') or {}
    value = engagement.get('likes')
    value = engagement.get('stars') if value is None else value
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def moment(record):
    try:
        return datetime.fromisoformat(str(record.get('published')).replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def tie(record):
    """Newer first, undated last, then by key."""
    published = moment(record)
    return (published is None, -(published or 0), record['key'])


def engagement(records):
    """{key: 0..1} by each record's place among the records of its own list."""
    by_list, out = {}, {}
    for record in records:
        by_list.setdefault(record['list'], []).append(record)
    for group in by_list.values():
        figures = [f for f in map(figure, group) if f is not None]
        for record in group:
            mine = figure(record)
            if mine is None or len(figures) < 2:
                out[record['key']] = 0.5
            else:
                place = 1 + sum(f > mine for f in figures)
                out[record['key']] = (len(figures) - place + 1) / len(figures)
    return out


def rank(view, records, now, contracts=None):
    """{'pinned': [...], 'ranked': [...]} of records that carry section, needs_you and first_found.
    `contracts` maps a contract id to its contract; each record is scored with its own contract's feed block."""
    own = {c: settings((contracts or {}).get(c)) for c in {r['list'].split('.')[0] for r in records}}
    pinned = sorted((r for r in records if r['needs_you']), key=lambda r: (-r['first_found'], tie(r)))
    posts = [r for r in records if not r['needs_you']]
    places = engagement(posts)
    for record in posts:
        mine = own[record['list'].split('.')[0]]
        age_hours = max(0.0, now - record['first_found']) / 3600
        parts = {'relevance': (record.get('scores') or {}).get('relevance', 1.0),
                 'freshness': max(0.0, 1 - age_hours / mine['freshness_hours']),
                 'engagement': places[record['key']]}
        record['parts'] = {k: round(v, 3) for k, v in parts.items()}
        record['score'] = sum(mine['weights'][k] * parts[k] for k in parts)
    repeats = {}
    for record in sorted(posts, key=lambda r: (-r['score'], tie(r))):
        day = datetime.fromtimestamp(record['first_found'], timezone.utc).date()
        seen = repeats.get((record['list'], day), 0)
        repeats[(record['list'], day)] = seen + 1
        record['score'] = round(record['score'] * own[record['list'].split('.')[0]]['repeat_decay'] ** seen, 4)
    return {'pinned': pinned, 'ranked': sorted(posts, key=lambda r: (-r['score'], tie(r)))}


def order(run_id, view, now, contracts=None, states=None):
    """The feed at `now`: rank() over the kept records of the run definition's window, plus
    'last_checked', the start of the newest run. Each item is its record plus run, line, section,
    needs_you, first_found and, when ranked, score and parts."""
    days = {s['from'].split('.')[0]: settings((contracts or {}).get(s['from'].split('.')[0]))['days'] for s in view['sections']}
    if states is None:
        states = run_states(run_id)
    records = kept(states, view, {c: now - d * 86400 for c, d in days.items()}, now - PIN_DAYS * 86400)
    return {**rank(view, records, now, contracts), 'last_checked': states[-1]['started'] if states else None}


def one_run(view, records, run, now, contracts=None):
    """One run's kept records in the feed's order, for a page that shows a single run (an Artifact)."""
    mine = []
    for record in records:
        section = section_for(view, record['list'])
        if section:
            mine.append(dict(record, run=run, section=section.get('label'), needs_you=section.get('layout') == 'box',
                             first_found=now))
    return {**rank(view, mine, now, contracts), 'last_checked': now}


def plain(posts, view):
    """Newest run first. Rotate actual lists in view order, keeping their internal order."""
    sections = {section['from']: i for i, section in enumerate(view['sections'])}
    def position(name):
        section = section_for(view, name)
        return (sections[section['from']], name)

    lists = sorted({r['list'] for r in posts}, key=position)
    out = []
    for run in sorted({r['run'] for r in posts}, reverse=True):
        queues = [deque(r for r in posts if r['run'] == run and r['list'] == name) for name in lists]
        while any(queues):
            out.extend(queue.popleft() for queue in queues if queue)
    return out


def row(n, record, now):
    age = max(0, now - record['first_found']) / 3600
    title = record.get('line') or record.get('title') or (record.get('text') or '')[:120]
    return f'{n:>2}. {record["score"]:.3f}  {(record.get("section") or "")[:16]:<16}  {age:>3.0f}h  {title}'


def top(run_id, view_id=None, count=20, now=None):
    now = time.time() if now is None else now
    run = contract_api.load('run', run_id)
    view = contract_api.load('view', view_id or run['view'])
    feed = order(run_id, view, now, {c: contract_api.load('contract', c) for c in run['contracts']})
    out = [f'{len(feed["ranked"])} posts in the window, {len(feed["pinned"])} pinned on top (not ranked).', '',
           'By the score:']
    out += [row(n, r, now) for n, r in enumerate(feed['ranked'][:count], 1)]
    out += ['', 'Newest run first, lists taking turns:']
    out += [row(n, r, now) for n, r in enumerate(plain(feed['ranked'], view)[:count], 1)]
    return '\n'.join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['top'])
    parser.add_argument('--run', required=True, help='an installed run id')
    parser.add_argument('--view', help='an installed view id; its sections name the feed\'s lists (default: the run\'s view)')
    parser.add_argument('--count', type=int, default=20, help='how many items of each order to print')
    args = parser.parse_args()
    try:
        print(top(args.run, args.view, args.count))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
