#!/usr/bin/env python3
"""The feed's order: the kept records of a run definition's last days as one ranked list.

  top   Print the first items of the feed as text, once by the score and once by the plain order
        "newest run first, lists taking turns", to compare the two.

It reads the run folders that already exist, through history.py, and counts only finished runs of
the named definition that are not test runs. Sections come from the
installed view.

Two ranking modes are supported per contract (`feed.mode`):

- `legacy` (default): scores each kept record from relevance (1 when unscored), discovery freshness
  and within-list engagement, decaying repeated items of the same list, or about the same interest, found the same day.
- `cross_source` (opt-in): cross_source.py orders a bounded pool across sources, groups coverage of
  one story and explains the leading factors.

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
import history  # noqa: E402
import contract as contract_api  # noqa: E402

DEFAULTS = {'mode': 'legacy', 'weights': {'relevance': 0.5, 'freshness': 0.3, 'engagement': 0.2},
            'freshness_hours': 72, 'repeat_decay': 0.85, 'days': 3}
CROSS_SOURCE_DEFAULTS = {
    'mode': 'cross_source',
    'weights': {
        'relevance': 0.35,
        'originality': 0.25,
        'information_gain': 0.20,
        'freshness': 0.15,
        'engagement': 0.05,
    },
    'freshness_hours': 72,
    'repeat_decay': 0.85,
    'author_decay': 0.85,
    'unknown_relevance': 0.5,
    'candidate_pool': 100,
    'max_items': None,
    'cluster_threshold': 0.55,
    'days': 3,
}
PIN_DAYS = 14  # how long an item of a box section stays pinned, whatever the window

def settings(contract, mode_override=None):
    """A contract's feed block over the defaults for its mode.
    When `mode_override` forces `cross_source` on a contract whose saved block was `legacy`,
    do not overlay legacy-only weights onto cross-source defaults."""
    block = (contract or {}).get('feed') or {}
    saved_mode = block.get('mode') or 'legacy'
    mode = mode_override or saved_mode
    base = CROSS_SOURCE_DEFAULTS if mode == 'cross_source' else DEFAULTS
    merged = {**base, **block, 'mode': mode}
    if mode == saved_mode:
        merged['weights'] = {**base['weights'], **block.get('weights', {})}
    else:
        merged['weights'] = dict(base['weights'])
    return merged


def section_for(view, list_key):
    """The view section that shows a list, named itself or by its thread (contract.thread.*), or None."""
    contract_id, thread, _ = list_key.split('.')
    for section in view['sections']:
        if section['from'] in (list_key, f'{contract_id}.{thread}.*'):
            return section
    return None


def _is_hard_excluded(record):
    if record.get('held') == 'Excluded':
        return True
    scores = record.get('scores') or {}
    return bool(scores.get('excluded_by'))


def _is_must_show(record):
    """Explicit sort-rule keeps (and explicitly tagged must_show records) survive caps and pools."""
    return bool(record.get('must_show')) or (bool(record.get('sorted')) and bool(record.get('kept')))


def _source_content(state, contracts, key):
    cid, thread_id, _ = key.split('.')
    c_doc = (contracts or {}).get(cid) or (state.get('contracts') or {}).get(cid) or {}
    thread = (c_doc.get('coverage_threads') or {}).get(thread_id) or {}
    source_id = thread.get('source')
    if not source_id:
        return None
    src = (state.get('sources') or {}).get(source_id)
    if src:
        return src.get('content')
    try:
        return contract_api.load('source', source_id).get('content')
    except (ValueError, OSError):
        return None


def kept(states, view, since, pinned_since, cross_contracts=(), contracts=None):
    """Each eligible record of the view's lists once: taken from the newest run, first found in the oldest.
    For contracts in `cross_contracts`, also gathers `public_posts` records held only by their per-list cut
    (`Below the cut of its list`) so lists compete fairly before the final cut; hard exclusions, private
    rejects, weak matches, low-evidence rejects and unanswered items never enter the pool."""
    cross_set = set(cross_contracts)
    found, records = {}, {}
    for state in states:
        for key, entry in state['lists'].items():
            section = section_for(view, key)
            if not section:
                continue
            box = section.get('layout') == 'box'
            cid = key.split('.')[0]
            in_window = state['started'] >= (pinned_since if box else since[cid])
            can_rescue = cid in cross_set and not box and _source_content(state, contracts, key) == 'public_posts'
            for record in entry['records']:
                if record.get('withdrawn'):  # shown before, and no longer kept by the reader's changed rules
                    if records.get(record['key'], {}).get('list') == record['list']:
                        del records[record['key']]
                    continue
                if _is_hard_excluded(record):
                    if records.get(record['key'], {}).get('rescued'):
                        del records[record['key']]  # promoted from an earlier run, excluded by this newer one
                    continue
                is_kept = bool(record.get('kept'))
                rescued = (not is_kept) and can_rescue and record.get('held') == 'Below the cut of its list'
                if not (is_kept or rescued):
                    continue
                found.setdefault(record['key'], max(state['started'], entry.get('checked_at') or 0))
                if not in_window:
                    continue
                # Never let a later borderline (kept=False) record overwrite an already-kept record
                prev = records.get(record['key'])
                if prev and prev.get('kept') and not is_kept:
                    continue
                row = dict(
                    record, run=state['name'], line=(state.get('lines') or {}).get(record['key']) or (prev or {}).get('line'),
                    section=section.get('label'), needs_you=box,
                    first_found=found[record['key']],
                    must_show=_is_must_show(record),
                )
                if prev and prev.get('same_as'):
                    row.setdefault('same_as', prev['same_as'])  # asked again by changed rules: still the same event
                if rescued:
                    row['rescued'] = True
                    row['reason'] = f'Promoted into cross-source pool ({record.get("reason") or "below per-stream cut"})'
                records[record['key']] = row
    return list(records.values())


def figure(record):
    """The votes classify.upvotes reads, or None when the source reports none."""
    engagement_map = record.get('engagement') or {}
    value = engagement_map.get('likes')
    value = engagement_map.get('stars') if value is None else value
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def moment(record):
    published = record.get('published')
    if not published:
        return None
    try:
        parsed = datetime.fromisoformat(str(published).replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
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


def rank(view, records, now, contracts=None, fold=True):
    """{'pinned': [...], 'ranked': [...]} of records that carry section, needs_you and first_found.
    With `fold`, several reports of one event are one record with `alternatives` (same_event.py).
    `contracts` maps a contract id to its contract; each record is scored with its own contract's feed block."""
    own = {c: settings((contracts or {}).get(c)) for c in {r['list'].split('.')[0] for r in records}}
    pinned = sorted((r for r in records if r['needs_you']), key=lambda r: (-r['first_found'], tie(r)))
    posts = [r for r in records if not r['needs_you']]
    if any(m.get('mode') == 'cross_source' for m in own.values()):
        cross_own = {c: settings((contracts or {}).get(c), mode_override='cross_source') for c in own}
        import cross_source  # noqa: E402  (a sibling module that reads this one)
        return {'pinned': pinned, 'ranked': cross_source.rank(posts, now, cross_own)}

    places = engagement(posts)
    for record in posts:
        mine = own[record['list'].split('.')[0]]
        age_hours = max(0.0, now - record['first_found']) / 3600
        parts = {'relevance': (record.get('scores') or {}).get('relevance', 1.0),
                 'freshness': max(0.0, 1 - age_hours / mine['freshness_hours']),
                 'engagement': places[record['key']]}
        record['parts'] = {k: round(v, 3) for k, v in parts.items()}
        record['score'] = sum(mine['weights'][k] * parts[k] for k in parts)
    if fold:
        import same_event  # noqa: E402  (a sibling module that reads this one)
        posts = same_event.fold(posts)
    repeats = {}
    for record in sorted(posts, key=lambda r: (-r['score'], tie(r))):
        day = datetime.fromtimestamp(record['first_found'], timezone.utc).date()
        contract_id, about = record['list'].split('.')[0], (record.get('scores') or {}).get('best_interest')
        turns = [(record['list'], day)] + ([(contract_id, about, day)] if about else [])  # neither one site nor one subject fills the top
        seen = max(repeats.get(turn, 0) for turn in turns)
        for turn in turns:
            repeats[turn] = repeats.get(turn, 0) + 1
        record['score'] = round(record['score'] * own[record['list'].split('.')[0]]['repeat_decay'] ** seen, 4)
    return {'pinned': pinned, 'ranked': sorted(posts, key=lambda r: (-r['score'], tie(r)))}


def eligible(run_id, view, now, contracts=None, states=None):
    """Gather the pre-ranking eligible records (pinned + rankable candidates) for `view` at `now`."""
    cfg = {s['from'].split('.')[0]: settings((contracts or {}).get(s['from'].split('.')[0])) for s in view['sections']}
    days = {c: m['days'] for c, m in cfg.items()}
    cross_contracts = {c for c, m in cfg.items() if m.get('mode') == 'cross_source'}
    if states is None:
        states = history.run_states(run_id)
    records = kept(states, view, {c: now - d * 86400 for c, d in days.items()}, now - PIN_DAYS * 86400,
                   cross_contracts=cross_contracts, contracts=contracts)
    return records, states


def order(run_id, view, now, contracts=None, states=None, fold=True):
    """The feed at `now`: rank() over the eligible records of the run definition's window, plus
    'last_checked', the start of the newest run. Each item is its record plus run, line, section,
    needs_you, first_found and, when ranked, score and parts."""
    records, states = eligible(run_id, view, now, contracts, states=states)
    return {**rank(view, records, now, contracts, fold), 'last_checked': states[-1]['started'] if states else None}


def one_run(view, records, run, now, contracts=None):
    """One run's kept records in the feed's order, for a page that shows a single run (an Artifact)."""
    mine = []
    for record in records:
        if _is_hard_excluded(record):
            continue
        section = section_for(view, record['list'])
        if section:
            mine.append(dict(record, run=run, section=section.get('label'), needs_you=section.get('layout') == 'box',
                             first_found=now, must_show=_is_must_show(record)))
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
    extra = f'  [{", ".join(record["why_factors"])}]' if record.get('why_factors') else ''
    return f'{n:>2}. {record["score"]:.3f}  {(record.get("section") or "")[:16]:<16}  {age:>3.0f}h  {title}{extra}'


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
