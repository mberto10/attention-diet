#!/usr/bin/env python3
"""Preview what your explicit feedback would change in the whole feed, before anything is applied.

  preview  Replay the feed on historical candidates using explicit marks and comments only (never
           clicks or time spent). Proposes one understandable rule or weight change (or tests
           --file / --proposal), shows entrants, removals, position changes and reasons side by
           side, and evaluates on separate held-out judgments before any approval.
  demo     The publishable before-and-after preview on the starter fixture, with synthetic labels only.

It replays feed settings, removed lists and keep rules over the scores the runs stored; what it
cannot replay it names. Nothing here changes a contract: --prepare writes a proposal, which you
approve with contract.py apply. calibrate.py measures one list; this module replays the feed.
"""
import argparse
import copy
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import calibrate  # noqa: E402
import classify  # noqa: E402
from common import PLUGIN, digest, read_json, require  # noqa: E402
import contract as contract_api  # noqa: E402
import proposals  # noqa: E402
import cross_source  # noqa: E402
import history  # noqa: E402
import ranking  # noqa: E402
import traces  # noqa: E402

CONFIDENT_HOLDOUT_LABELS = 6
ESSENTIAL_WORDS = ('essential', 'must', 'crucial', 'important', 'first-hand', 'deep-dive', 'favorite', 'favourite')
ORIGINALITY_WORDS = ('first-hand', 'firsthand', 'original', 'primary', 'evidence', 'announcement', 'announcements',
                     'press release', 'hype', 'repost', 'echo', 'promotional', 'marketing', 'launch')
NOVELTY_WORDS = ('novel', 'duplicate', 'duplicates', 'repeat', 'repeated', 'repetitive', 'same story', 'redundan')
FRESHNESS_WORDS = ('fresh', 'fresher', 'recent', 'timely', 'stale', 'old', 'newer', 'today')
RELEVANCE_WORDS = ('relevant', 'relevance', 'on-topic', 'off-topic', 'topic', 'match')


def _headline(record):
    text = str(record.get('title') or record.get('line') or record.get('text') or '').strip()
    return ' '.join(text.split())[:140] or '(untitled)'


def _is_essential_label(label):
    """Essential by the reader's own word only. The classifier's score must not decide what it missed."""
    if label.get('label') != 'like':
        return False
    comment = str(label.get('comment') or '').lower()
    return label.get('essential') is True or any(w in comment for w in ESSENTIAL_WORDS)


def _not_simulated(old, new):
    """Paths of a proposed change whose effect the replay cannot show, because it needs new reads or new
    model answers. Feed settings, removed lists and keep rules over stored scores are replayed."""
    def lists(contract):
        return {(t, n): spec for t, thread in (contract.get('coverage_threads') or {}).items()
                for n, spec in (thread.get('lists') or {}).items()}

    before, after = lists(old), lists(new)
    paths = []
    for change in contract_api.differences(old, new):
        path = change['path']
        parts = path.split('/')[1:]
        if parts[0] in ('feed', 'revision', 'note', 'memory'):
            continue
        if parts[0] == 'coverage_threads':
            if change['op'] == 'remove' and (len(parts) == 2 or (len(parts) == 4 and parts[2] == 'lists')):
                continue
            if len(parts) >= 5 and parts[2] == 'lists' and parts[4] == 'keep':
                pair = (parts[1], parts[3])
                if isinstance(before[pair].get('keep'), dict) and isinstance(after[pair].get('keep'), dict):
                    continue
        paths.append(path)
    return paths


def _resimulate_states(states, old_contracts, new_contracts):
    """Drop removed lists and re-apply changed list `keep` rules on a deep copy of historical states,
    without making model calls."""
    changed_rules = {}
    removed = set()
    for cid, new_c in new_contracts.items():
        old_c = old_contracts.get(cid) or {}
        for tid, thread in (new_c.get('coverage_threads') or {}).items():
            old_lists = ((old_c.get('coverage_threads') or {}).get(tid) or {}).get('lists') or {}
            for lname, spec in (thread.get('lists') or {}).items():
                old_spec = old_lists.get(lname) or {}
                if spec.get('keep') != old_spec.get('keep') and spec.get('keep') not in (None, 'every_post'):
                    changed_rules[f'{cid}.{tid}.{lname}'] = spec['keep']
        for tid, thread in (old_c.get('coverage_threads') or {}).items():
            new_lists = ((new_c.get('coverage_threads') or {}).get(tid) or {}).get('lists') or {}
            removed.update(f'{cid}.{tid}.{lname}' for lname in (thread.get('lists') or {}) if lname not in new_lists)
    if not changed_rules and not removed:
        return states
    sim = copy.deepcopy(states)
    for state in sim:
        for list_key in removed:
            (state.get('lists') or {}).pop(list_key, None)
        for list_key, new_rule in changed_rules.items():
            entry = (state.get('lists') or {}).get(list_key)
            if not entry:
                continue
            judged_idx = [i for i, r in enumerate(entry['records'])
                          if not r.get('sorted') and isinstance(r.get('scores'), dict) and r['scores'].get('relevance') is not None]
            if not judged_idx:
                continue
            pairs = []
            for i in judged_idx:
                rec = entry['records'][i]
                sc = dict(rec['scores'])
                sc.setdefault('excluded_by', [])
                sc.setdefault('evidence', None)
                sc.setdefault('best_interest', 'topic')
                if 'rank' not in sc:
                    ev = sc.get('evidence')
                    ev_max = sc.get('evidence_max') or 2
                    sc['rank'] = round(sc['relevance'] + (0.2 * ev / ev_max if ev is not None and ev_max > 0 else 0.0), 3)
                pairs.append((rec, sc))
            decisions = classify.keep(new_rule, pairs)
            for idx, dec in zip(judged_idx, decisions):
                entry['records'][idx]['kept'] = dec['kept']
                entry['records'][idx]['held'] = dec.get('held')
                entry['records'][idx]['reason'] = dec['reason']
    return sim


def _collect_records_index(states, view, contracts=None):
    """Index every non-excluded item in view's non-box sections across states.
    Only `public_posts` records may enter the held-back review pool (fail-closed)."""
    by_key = {}
    held_pool = {}
    for s_idx, state in enumerate(states):
        run_name = state.get('name') or f'run-{s_idx}'
        started = state.get('started') or 0
        eff_contracts = contracts if contracts is not None else state.get('contracts')
        for list_key, entry in (state.get('lists') or {}).items():
            section = ranking.section_for(view, list_key)
            if not section or section.get('layout') == 'box':
                continue
            content = ranking._source_content(state, eff_contracts, list_key)
            for r in entry.get('records') or []:
                pair = (list_key, r['key'])
                if ranking._is_hard_excluded(r):
                    held_pool.pop(pair, None)
                    continue
                row = dict(r, _state_idx=s_idx, _run=run_name, _started=started, _section=section.get('label'))
                by_key[pair] = row
                if r.get('kept'):
                    held_pool.pop(pair, None)
                elif r.get('held') in ('Below the cut of its list', 'Weak match', 'Low evidence') and content == 'public_posts':
                    held_pool[pair] = row
    return by_key, held_pool


def _collect_explicit_labels(contracts, states, view, explicit_labels=None):
    """Read explicit marks and comments ONLY (from traces.labels or provided fixture labels).
    Never reads clicks, opens, card states, or time spent."""
    by_key, _ = _collect_records_index(states, view, contracts=contracts)
    raw = []
    if explicit_labels is not None:
        latest = {}
        for row in explicit_labels:
            if row.get('label') in ('like', 'dislike', 'clear'):
                latest[(row['list'], row['key'])] = row
        raw = [v for v in latest.values() if v['label'] != 'clear']
    else:
        for contract in contracts.values():
            raw.extend(traces.labels(contract).values())

    run_started_by_name = {s.get('name'): s.get('started', 0) for s in states if s.get('name')}
    matched = []
    for lbl in raw:
        if lbl.get('label') not in ('like', 'dislike'):
            continue
        pair = (lbl.get('list'), lbl.get('key'))
        rec = by_key.get(pair)
        if not rec:
            continue
        run_name = lbl.get('run') if lbl.get('run') in run_started_by_name else rec['_run']
        started = run_started_by_name.get(run_name, rec['_started'])
        matched.append({
            'key': lbl['key'],
            'list': lbl['list'],
            'label': lbl['label'],
            'comment': lbl.get('comment'),
            'at': lbl.get('at'),
            'run': run_name,
            'state_idx': next((i for i, s in enumerate(states) if s.get('name') == run_name), rec['_state_idx']),
            'started': started,
            'essential': _is_essential_label(lbl),
            'title': _headline(rec),
        })
    matched.sort(key=lambda m: (m['started'], calibrate.label_time(m.get('at')), m['list'], m['key']))
    return matched


def _held_back_review_items(held_pool, labels_by_pair, limit=10):
    rows = []
    for pair, rec in held_pool.items():
        lbl = labels_by_pair.get(pair) or {}
        sc = rec.get('scores') or {}
        rows.append({
            'key': rec['key'],
            'list': rec['list'],
            'section': rec.get('_section'),
            'title': _headline(rec),
            'held': rec.get('held'),
            'reason': rec.get('reason'),
            'relevance': sc.get('relevance'),
            'evidence': sc.get('evidence'),
            'label': lbl.get('label'),
            'comment': lbl.get('comment'),
            '_sort': (rec['_started'], sc.get('relevance') if sc.get('relevance') is not None else -1.0),
        })
    rows.sort(key=lambda r: r['_sort'], reverse=True)
    for r in rows:
        r.pop('_sort', None)
    return rows[:limit]


def _edition_orders(states, view, contracts, top, state_indices):
    """Compute ranking.order per requested state index (prefix up to that run)."""
    orders = {}
    for idx in sorted(set(state_indices)):
        prefix = states[:idx + 1]
        state = prefix[-1]
        run_id = (state.get('run') or {}).get('id') or 'run'
        orders[idx] = ranking.order(run_id, view, state['started'], contracts, states=prefix)['ranked']
    return orders


def _score_labels_on_orders(labels, orders_by_idx, top):
    """Evaluate a set of explicit labels against edition orders."""
    if not labels:
        return {'count': 0, 'likes': 0, 'dislikes': 0, 'top_n_agreement': None, 'pairwise': None,
                'worthwhile_in_top': 0, 'disliked_in_top': 0, 'ranks': {}}
    ranks = {}
    hits = 0
    worth_in_top = 0
    disliked_in_top = 0
    by_idx = {}
    for m in labels:
        ranked = orders_by_idx.get(m['state_idx']) or []
        pos = next((i for i, r in enumerate(ranked, 1) if r['key'] == m['key']), None)
        ranks[(m['list'], m['key'])] = pos
        in_top = pos is not None and pos <= top
        if m['label'] == 'like':
            if in_top:
                hits += 1
                worth_in_top += 1
        else:
            if not in_top:
                hits += 1
            else:
                disliked_in_top += 1
        by_idx.setdefault(m['state_idx'], []).append((m, pos))

    # Pairwise concordance within each edition: fraction of (like, dislike) pairs where like ranks above dislike
    pair_total, pair_wins = 0, 0
    for group in by_idx.values():
        likes = [(m, pos) for m, pos in group if m['label'] == 'like']
        dislikes = [(m, pos) for m, pos in group if m['label'] == 'dislike']
        for _, lp in likes:
            for _, dp in dislikes:
                pair_total += 1
                l_val = lp if lp is not None else 10**9
                d_val = dp if dp is not None else 10**9
                if l_val < d_val:
                    pair_wins += 1
    likes_n = sum(1 for m in labels if m['label'] == 'like')
    return {
        'count': len(labels),
        'likes': likes_n,
        'dislikes': len(labels) - likes_n,
        'top_n_agreement': round(hits / len(labels), 3),
        'pairwise': round(pair_wins / pair_total, 3) if pair_total else None,
        'worthwhile_in_top': worth_in_top,
        'disliked_in_top': disliked_in_top,
        'ranks': ranks,
    }


def _intent_tags(instruction, labels):
    blob = ' '.join(filter(None, [instruction or ''] + [m.get('comment') or '' for m in labels])).lower()
    tags = set()
    if any(w in blob for w in ORIGINALITY_WORDS):
        tags.add('originality')
    if any(w in blob for w in NOVELTY_WORDS):
        tags.add('novelty')
    if any(w in blob for w in FRESHNESS_WORDS):
        tags.add('freshness')
    if any(w in blob for w in RELEVANCE_WORDS):
        tags.add('relevance')
    return tags


def _candidate_proposals(contracts, train_labels, states, instruction=None):
    """Build a small, transparent set of single-change candidates for whole-feed tuning."""
    # Focus on the primary contract represented in train labels (or first contract)
    counts = {}
    for m in train_labels:
        cid = m['list'].split('.')[0]
        counts[cid] = counts.get(cid, 0) + 1
    target_cid = max(counts, key=counts.get) if counts else next(iter(contracts))
    base = contracts[target_cid]
    current_feed = base.get('feed') or {}
    current_mode = current_feed.get('mode') or 'legacy'
    candidates = []

    def add_feed_candidate(cid_tag, summary, new_feed, intents):
        doc = copy.deepcopy(base)
        doc['feed'] = {**current_feed, **new_feed}
        # Strip legacy-incompatible keys if staying legacy
        if doc['feed'].get('mode') != 'cross_source':
            for k in ('author_decay', 'unknown_relevance', 'candidate_pool', 'max_items', 'cluster_threshold'):
                doc['feed'].pop(k, None)
        patch = proposals.patch_from_diff(base, doc)
        if not patch:
            return
        if base.get('schema'):
            try:
                cand = copy.deepcopy(doc)
                cand['revision'] = base['revision'] + 1
                contract_api.check('contract', cand)
            except ValueError:
                return
        candidates.append({
            'id': cid_tag, 'contract_id': target_cid, 'summary': summary,
            'contracts': {**contracts, target_cid: doc}, 'patch': patch, 'intents': set(intents),
        })

    if current_mode != 'cross_source':
        add_feed_candidate(
            'enable-cross-source',
            'Enable cross-source personal-value ranking (balances relevance, originality, information gain and freshness)',
            {'mode': 'cross_source', 'weights': {'relevance': 0.35, 'originality': 0.25, 'information_gain': 0.20, 'freshness': 0.15, 'engagement': 0.05}},
            {'originality', 'novelty', 'relevance'},
        )
    add_feed_candidate(
        'favor-first-hand',
        'Favor first-hand originality (0.45) and relevance (0.30) in cross-source ranking, dropping engagement weight (0.00)',
        {'mode': 'cross_source', 'weights': {'relevance': 0.30, 'originality': 0.45, 'information_gain': 0.15, 'freshness': 0.10, 'engagement': 0.0}},
        {'originality'},
    )
    add_feed_candidate(
        'favor-relevance',
        'Prioritize topic relevance (0.50) and originality (0.25) in cross-source ranking, dropping engagement weight (0.00)',
        {'mode': 'cross_source', 'weights': {'relevance': 0.50, 'originality': 0.25, 'information_gain': 0.15, 'freshness': 0.10, 'engagement': 0.0}},
        {'relevance'},
    )
    add_feed_candidate(
        'favor-novelty',
        'Boost information gain (0.35) to surface novel stories and reduce repetitive coverage',
        {'mode': 'cross_source', 'weights': {'relevance': 0.30, 'originality': 0.25, 'information_gain': 0.35, 'freshness': 0.10, 'engagement': 0.0}},
        {'novelty'},
    )
    add_feed_candidate(
        'favor-freshness',
        'Increase freshness weight (0.30) in cross-source ranking to surface recent updates faster',
        {'mode': 'cross_source', 'weights': {'relevance': 0.30, 'originality': 0.25, 'information_gain': 0.15, 'freshness': 0.30, 'engagement': 0.0}},
        {'freshness'},
    )
    if current_mode != 'cross_source':
        add_feed_candidate(
            'legacy-relevance',
            'Shift legacy feed weights toward relevance (0.70) and away from engagement (0.05)',
            {'weights': {'relevance': 0.70, 'freshness': 0.25, 'engagement': 0.05}},
            {'relevance'},
        )

    # Single-list min_evidence candidate when train dislikes cluster on a judged list with low evidence
    disliked_by_list = {}
    for m in train_labels:
        if m['label'] == 'dislike':
            disliked_by_list[m['list']] = disliked_by_list.get(m['list'], 0) + 1
    for list_key, d_count in sorted(disliked_by_list.items(), key=lambda kv: -kv[1])[:2]:
        cid, tid, lname = list_key.split('.')
        if cid != target_cid:
            continue
        spec = ((base.get('coverage_threads') or {}).get(tid) or {}).get('lists', {}).get(lname)
        if not spec or not spec.get('classify') or not isinstance(spec.get('keep'), dict):
            continue
        clf = (base.get('classifiers') or {}).get(spec['classify']) or {}
        if clf.get('evidence') is False:
            continue
        max_ev = (len(clf['rubric']['levels']) - 1) if clf.get('rubric') else 2
        floors = [e for e in calibrate.evidence_grid(max_ev) if e is not None and e >= 1.0]
        for floor in floors:
            if floor > max_ev or spec['keep'].get('min_evidence') == floor:
                continue
            doc = copy.deepcopy(base)
            doc['coverage_threads'][tid]['lists'][lname]['keep']['min_evidence'] = floor
            patch = proposals.patch_from_diff(base, doc)
            if not patch:
                continue
            if base.get('schema'):
                try:
                    cand = copy.deepcopy(doc)
                    cand['revision'] = base['revision'] + 1
                    contract_api.check('contract', cand)
                except ValueError:
                    continue
            candidates.append({
                'id': f'min-evidence-{lname}-{floor}',
                'contract_id': target_cid,
                'summary': f'Require min_evidence {floor:g} on {list_key} to filter announcements and echoes',
                'contracts': {**contracts, target_cid: doc},
                'patch': patch,
                'intents': {'originality'},
            })
    return candidates


def _why_summary(record, fallback='Ranked by feed score'):
    factors = record.get('why_factors') or []
    if factors:
        return '; '.join(factors)
    parts = record.get('parts') or {}
    if parts:
        bits = [f'{k}={v:.2f}' for k, v in parts.items()]
        return ', '.join(bits)
    return record.get('reason') or fallback


def _removal_reason(rec_before, after_ranked, after_pos, sim_states):
    if after_pos is not None:
        return f'Moved down to #{after_pos} as stronger items ranked higher'
    if not any(rec_before['list'] in (st.get('lists') or {}) for st in sim_states):
        return 'Its list is removed'
    # Check if collapsed into another story (either in alternatives or via identical canonical URL)
    ug = cross_source.url_group(rec_before)
    for r in after_ranked:
        if any(alt.get('key') == rec_before['key'] for alt in (r.get('alternatives') or [])):
            return f'Collapsed as duplicate coverage into "{_headline(r)}"'
        if ug and ug == cross_source.url_group(r) and r['key'] != rec_before['key']:
            return f'Collapsed as duplicate link into "{_headline(r)}"'
    # Check if filtered out by a stricter keep rule in the record's own resimulated run (or newest matching run)
    rec_run = rec_before.get('run')
    ordered_states = ([s for s in sim_states if s.get('name') == rec_run] +
                      [s for s in reversed(sim_states) if s.get('name') != rec_run])
    for st in ordered_states:
        for r in ((st.get('lists') or {}).get(rec_before['list']) or {}).get('records') or []:
            if r['key'] == rec_before['key']:
                if not r.get('kept'):
                    return f'Filtered out ({r.get("held") or r.get("reason") or "below new keep rule"})'
                return 'Dropped outside the candidate cut'
    return 'Dropped outside the candidate cut'


def _replay_side_by_side(before_ranked, after_ranked, labels_by_pair, sim_states, top):
    before_pos = {r['key']: (i, r) for i, r in enumerate(before_ranked, 1)}
    after_pos = {r['key']: (i, r) for i, r in enumerate(after_ranked, 1)}
    before_top = before_ranked[:top]
    after_top = after_ranked[:top]
    before_top_keys = {r['key'] for r in before_top}
    after_top_keys = {r['key'] for r in after_top}

    def fmt_row(rank_num, r):
        lbl = labels_by_pair.get((r['list'], r['key'])) or {}
        return {
            'rank': rank_num,
            'key': r['key'],
            'list': r['list'],
            'section': r.get('section'),
            'title': _headline(r),
            'score': r.get('score'),
            'why': _why_summary(r),
            'label': lbl.get('label'),
            'comment': lbl.get('comment'),
        }

    entrants, removals, movers = [], [], []
    unchanged = 0
    for i, r in enumerate(after_top, 1):
        lbl = labels_by_pair.get((r['list'], r['key'])) or {}
        b_info = before_pos.get(r['key'])
        if r['key'] not in before_top_keys:
            b_rank = b_info[0] if b_info else None
            why = _why_summary(r)
            if r.get('rescued'):
                why = f'Promoted from held-back pool; {why}'
            entrants.append({
                'key': r['key'], 'list': r['list'], 'section': r.get('section'), 'title': _headline(r),
                'before_rank': b_rank, 'after_rank': i,
                'score_before': b_info[1].get('score') if b_info else None, 'score_after': r.get('score'),
                'reason': why, 'label': lbl.get('label'), 'comment': lbl.get('comment'),
            })
        else:
            b_rank = b_info[0]
            if b_rank != i:
                movers.append({
                    'key': r['key'], 'list': r['list'], 'section': r.get('section'), 'title': _headline(r),
                    'before_rank': b_rank, 'after_rank': i, 'delta': b_rank - i,
                    'score_before': b_info[1].get('score'), 'score_after': r.get('score'),
                    'reason': _why_summary(r), 'label': lbl.get('label'), 'comment': lbl.get('comment'),
                })
            else:
                unchanged += 1

    for i, r in enumerate(before_top, 1):
        if r['key'] not in after_top_keys:
            lbl = labels_by_pair.get((r['list'], r['key'])) or {}
            a_info = after_pos.get(r['key'])
            a_rank = a_info[0] if a_info else None
            removals.append({
                'key': r['key'], 'list': r['list'], 'section': r.get('section'), 'title': _headline(r),
                'before_rank': i, 'after_rank': a_rank,
                'score_before': r.get('score'), 'score_after': a_info[1].get('score') if a_info else None,
                'reason': _removal_reason(r, after_ranked, a_rank, sim_states),
                'label': lbl.get('label'), 'comment': lbl.get('comment'),
            })

    return {
        'top': top,
        'before_order': [fmt_row(i, r) for i, r in enumerate(before_top, 1)],
        'after_order': [fmt_row(i, r) for i, r in enumerate(after_top, 1)],
        'entrants': entrants,
        'removals': removals,
        'movers': movers,
        'unchanged': unchanged,
    }


def _evaluate_holdout(holdout_labels, before_orders, after_orders, top):
    before_m = _score_labels_on_orders(holdout_labels, before_orders, top)
    after_m = _score_labels_on_orders(holdout_labels, after_orders, top)
    liked_keys = {(m['list'], m['key']) for m in holdout_labels if m['label'] == 'like'}
    regressions = []
    missed_essentials = []
    missed_likes = []

    def non_liked_above(order, target_key):
        count = 0
        for r in order:
            if r['key'] == target_key:
                break
            if (r['list'], r['key']) not in liked_keys:
                count += 1
        return count

    for m in holdout_labels:
        pair = (m['list'], m['key'])
        b_rank = before_m['ranks'].get(pair)
        a_rank = after_m['ranks'].get(pair)
        b_in = b_rank is not None and b_rank <= top
        a_in = a_rank is not None and a_rank <= top
        if m['label'] == 'like':
            if b_in and not a_in:
                regressions.append({
                    'kind': 'liked_dropped', 'key': m['key'], 'list': m['list'], 'title': m['title'],
                    'before_rank': b_rank, 'after_rank': a_rank, 'comment': m.get('comment'),
                })
            elif b_in and a_in and a_rank > b_rank:
                b_ord = before_orders.get(m['state_idx']) or []
                a_ord = after_orders.get(m['state_idx']) or []
                if non_liked_above(a_ord, m['key']) > non_liked_above(b_ord, m['key']):
                    regressions.append({
                        'kind': 'liked_demoted', 'key': m['key'], 'list': m['list'], 'title': m['title'],
                        'before_rank': b_rank, 'after_rank': a_rank, 'comment': m.get('comment'),
                    })
            if not a_in:
                row = {'key': m['key'], 'list': m['list'], 'title': m['title'],
                       'before_rank': b_rank, 'after_rank': a_rank, 'essential': bool(m.get('essential')),
                       'comment': m.get('comment')}
                missed_likes.append(row)
                if m.get('essential'):
                    missed_essentials.append(row)
        else:
            if not b_in and a_in:
                regressions.append({
                    'kind': 'disliked_entered', 'key': m['key'], 'list': m['list'], 'title': m['title'],
                    'before_rank': b_rank, 'after_rank': a_rank, 'comment': m.get('comment'),
                })
            elif b_in and a_in and a_rank < b_rank:
                regressions.append({
                    'kind': 'disliked_promoted', 'key': m['key'], 'list': m['list'], 'title': m['title'],
                    'before_rank': b_rank, 'after_rank': a_rank, 'comment': m.get('comment'),
                })
    return {
        'holdout_count': after_m['count'],
        'holdout_likes': after_m['likes'],
        'holdout_dislikes': after_m['dislikes'],
        'top_n_agreement_before': before_m['top_n_agreement'],
        'top_n_agreement_after': after_m['top_n_agreement'],
        'pairwise_before': before_m['pairwise'],
        'pairwise_after': after_m['pairwise'],
        'worthwhile_in_top_before': before_m['worthwhile_in_top'],
        'worthwhile_in_top_after': after_m['worthwhile_in_top'],
        'disliked_in_top_before': before_m['disliked_in_top'],
        'disliked_in_top_after': after_m['disliked_in_top'],
        'regressions': regressions,
        'missed_essentials': missed_essentials,
        'missed_likes': missed_likes,
    }


def preview(run_id=None, view_id=None, *, proposed=None, instruction=None, top=10,
                 include_held=True, holdout_share=0.3, states=None, view=None,
                 contracts=None, explicit_labels=None, prepare_proposal=False):
    """Preview how explicit marks and comments would change the whole feed before applying anything.
    Reads explicit marks/comments only (never clicks or time spent). Evaluates on separate held-out
    judgments and never modifies installed contracts."""
    if states is None:
        require(run_id, '--run is required')
        run = contract_api.load('run', run_id)
        view = view or contract_api.load('view', view_id or run['view'])
        contracts = contracts or {cid: contract_api.load('contract', cid) for cid in run['contracts']}
        states = history.run_states(run_id)
    else:
        require(view is not None, 'view is required with explicit states')
        contracts = contracts or states[-1].get('contracts') or {}
    require(states, 'No completed runs found to replay')
    require(top >= 1, '--top must be at least 1')

    _, held_pool = _collect_records_index(states, view, contracts=contracts)
    matched = _collect_explicit_labels(contracts, states, view, explicit_labels=explicit_labels)
    labels_by_pair = {(m['list'], m['key']): m for m in matched}
    train_labels, holdout_labels, split_by = calibrate.split_labels(matched, holdout_share=holdout_share)

    likes_n = sum(1 for m in matched if m['label'] == 'like')
    dislikes_n = len(matched) - likes_n
    reasons = []
    if len(matched) < calibrate.MIN_FEED_LABELS:
        reasons.append(f'Only {len(matched)} explicit label(s) matched the run history (need at least {calibrate.MIN_FEED_LABELS}).')
    if likes_n < calibrate.MIN_PER_SIDE:
        reasons.append(f'Only {likes_n} like(s) recorded (need at least {calibrate.MIN_PER_SIDE} to compare against dislikes).')
    if dislikes_n < calibrate.MIN_PER_SIDE:
        reasons.append(f'Only {dislikes_n} dislike(s) recorded (need at least {calibrate.MIN_PER_SIDE} to avoid one-sided tuning).')
    if len(holdout_labels) < calibrate.MIN_HOLDOUT_LABELS:
        reasons.append(f'Only {len(holdout_labels)} separate held-out label(s) available (need at least {calibrate.MIN_HOLDOUT_LABELS}).')
    sufficient = not reasons

    holdout_runs = len({m['run'] for m in holdout_labels})
    if not sufficient:
        unc_level = 'high'
        unc_note = 'Too little explicit feedback to recommend a change reliably. ' + ' '.join(reasons)
    elif len(holdout_labels) < CONFIDENT_HOLDOUT_LABELS or split_by != 'runs' or holdout_runs < 2:
        unc_level = 'moderate' if len(holdout_labels) >= 4 else 'high'
        unc_note = (f'Limited held-out check ({len(holdout_labels)} label(s) across '
                    f'{holdout_runs} run(s), split by {split_by}); confirm across another day before locking in.')
    else:
        unc_level = 'low'
        unc_note = f'Evaluated on {len(holdout_labels)} separate held-out labels across {holdout_runs} later run(s).'

    evidence = {
        'source': 'explicit_marks_and_comments_only',
        'uses_clicks_or_dwell': False,
        'total_labels': len(matched),
        'likes': likes_n,
        'dislikes': dislikes_n,
        'comments': sum(1 for m in matched if m.get('comment')),
        'train_count': len(train_labels),
        'holdout_count': len(holdout_labels),
        'split_by': split_by,
        'sufficient': sufficient,
        'reasons': reasons,
    }
    held_review = _held_back_review_items(held_pool, labels_by_pair) if include_held else []

    out = {
        'run': run_id or (states[-1].get('run') or {}).get('id'),
        'view': view['id'],
        'instruction': instruction,
        'evidence': evidence,
        'uncertainty': {'level': unc_level, 'split_by': split_by, 'train_count': len(train_labels),
                        'holdout_count': len(holdout_labels), 'holdout_runs': holdout_runs, 'note': unc_note},
        'held_back_review': held_review,
        'applied': False,
    }

    # Choose the single candidate change (explicit --file/--proposal OR train-only proposal selection)
    chosen = None
    if proposed is not None:
        cid = proposed['id']
        require(cid in contracts, f'Proposed contract {cid} is not part of this run')
        patch = proposals.patch_from_diff(contracts[cid], proposed)
        require(patch, 'Proposed contract has no differences from the installed contract')
        chosen = {
            'id': 'explicit-proposal',
            'contract_id': cid,
            'summary': f'Explicit proposed change to {cid} ({len(patch)} patch op(s))',
            'contracts': {**contracts, cid: proposed},
            'patch': patch,
        }
    elif sufficient:
        train_indices = sorted({m['state_idx'] for m in train_labels})
        base_train_orders = _edition_orders(states, view, contracts, top, train_indices)
        base_train = _score_labels_on_orders(train_labels, base_train_orders, top)
        explicit_intents = _intent_tags(instruction, []) if (instruction and instruction.strip()) else set()
        all_intents = _intent_tags(instruction, train_labels)
        latest_idx = len(states) - 1
        base_latest = _edition_orders(states, view, contracts, top, [latest_idx])[latest_idx]
        scored_cands = []
        for cand in _candidate_proposals(contracts, train_labels, states, instruction=instruction):
            sim_states = _resimulate_states(states, contracts, cand['contracts'])
            cand_orders = _edition_orders(sim_states, view, cand['contracts'], top, train_indices)
            metrics = _score_labels_on_orders(train_labels, cand_orders, top)
            intent_hit = 1 if (all_intents and (all_intents & cand['intents'])) else 0
            explicit_hit = 1 if (explicit_intents and (explicit_intents & cand['intents'])) else 0
            ag = metrics['top_n_agreement'] or 0.0
            pw = metrics['pairwise'] if metrics['pairwise'] is not None else ag
            base_ag = base_train['top_n_agreement'] or 0.0
            base_pw = base_train['pairwise'] if base_train['pairwise'] is not None else base_ag
            gain = (ag - base_ag) + 0.5 * (pw - base_pw)
            scored_cands.append((gain, explicit_hit, intent_hit, ag, pw, -len(cand['patch']), cand, metrics, sim_states))
        scored_cands.sort(key=lambda t: (round(t[0], 4), t[1], t[2], round(t[3], 4), round(t[4], 4), t[5]), reverse=True)
        for best_gain, best_explicit, _, _, _, _, best_cand, best_train, best_sim in scored_cands:
            if best_gain > 0:
                chosen = best_cand
                chosen['train_before'] = {'top_n_agreement': base_train['top_n_agreement'], 'pairwise': base_train['pairwise']}
                chosen['train_after'] = {'top_n_agreement': best_train['top_n_agreement'], 'pairwise': best_train['pairwise']}
                break
            if best_explicit and best_gain >= 0:
                after_latest = _edition_orders(best_sim, view, best_cand['contracts'], top, [latest_idx])[latest_idx]
                preview_diff = _replay_side_by_side(base_latest, after_latest, labels_by_pair, best_sim, top)
                if preview_diff['entrants'] or preview_diff['removals'] or preview_diff['movers']:
                    chosen = best_cand
                    chosen['train_before'] = {'top_n_agreement': base_train['top_n_agreement'], 'pairwise': base_train['pairwise']}
                    chosen['train_after'] = {'top_n_agreement': best_train['top_n_agreement'], 'pairwise': best_train['pairwise']}
                    break

    if chosen is None:
        out['recommendation'] = 'collect_more_feedback' if not sufficient else 'keep_current'
        out['proposed_change'] = None
        out['diff'] = None
        out['holdout'] = None
        if sufficient:
            out['note'] = 'No single rule or weight change improved agreement on the training labels.'
        return out

    # Replay exact same historical candidates before vs after
    latest_idx = len(states) - 1
    eval_indices = sorted({latest_idx} | {m['state_idx'] for m in holdout_labels})
    sim_states = _resimulate_states(states, contracts, chosen['contracts'])
    before_orders = _edition_orders(states, view, contracts, top, eval_indices)
    after_orders = _edition_orders(sim_states, view, chosen['contracts'], top, eval_indices)

    diff_view = _replay_side_by_side(before_orders[latest_idx], after_orders[latest_idx], labels_by_pair, sim_states, top)
    holdout_eval = _evaluate_holdout(holdout_labels, before_orders, after_orders, top)

    reason_text = (f'From {len(matched)} explicit labels'
                   + (f' ("{instruction}")' if instruction else '')
                   + f': {chosen["summary"]}')
    not_simulated = _not_simulated(contracts[chosen['contract_id']], chosen['contracts'][chosen['contract_id']])
    if not_simulated:
        rec_status = 'incomplete_preview'
    elif not sufficient:
        rec_status = 'insufficient_evidence_preview_only'
    elif holdout_eval['regressions'] or holdout_eval['missed_essentials']:
        rec_status = 'caution_holdout_regression'
    else:
        rec_status = 'review_before_approval'
    out['recommendation'] = rec_status
    out['proposed_change'] = {
        'id': chosen['id'],
        'contract_id': chosen['contract_id'],
        'summary': chosen['summary'],
        'reason': reason_text,
        'patch': chosen['patch'],
        'not_simulated': not_simulated,
        **({'train_before': chosen['train_before'], 'train_after': chosen['train_after']} if 'train_before' in chosen else {}),
    }
    out['diff'] = diff_view
    out['holdout'] = holdout_eval

    if prepare_proposal:
        require(sufficient or proposed is not None, 'Cannot prepare a proposal with insufficient evidence')
        cid = chosen['contract_id']
        installed = contract_api.load('contract', cid)
        out['proposal'] = proposals.prepare(
            {'reason': reason_text, 'patch': chosen['patch']},
            cid, new=False, expected_digest=digest(installed),
        )
    return out


def markdown(preview):
    """Render a publishable markdown before-and-after summary from a preview() result."""
    lines = ['# Feed Feedback Preview']
    if preview.get('instruction'):
        lines.append(f'> Reader request: "{preview["instruction"]}"')
    ev = preview['evidence']
    lines += [
        '',
        '## Explicit Feedback Summary',
        f'- **Input**: {ev["total_labels"]} explicit labels ({ev["likes"]} likes, {ev["dislikes"]} dislikes, {ev["comments"]} comments). Uses clicks or dwell time: **no**.',
        f'- **Split**: {ev["train_count"]} train / {ev["holdout_count"]} separate held-out ({ev["split_by"]}).',
        f'- **Uncertainty**: **{preview["uncertainty"]["level"]}** — {preview["uncertainty"]["note"]}',
    ]
    if preview.get('held_back_review'):
        lines.append(f'- **Held-back items surfaced for optional review**: {len(preview["held_back_review"])}')
        for hb in preview['held_back_review'][:5]:
            tag = f' (`{hb["label"]}`)' if hb.get('label') else ''
            lines.append(f'  - {hb["title"]}{tag} — {hb.get("held") or hb.get("reason") or "held back"}')
    prop = preview.get('proposed_change')
    if not prop:
        lines += ['', f'## Recommendation: `{preview["recommendation"]}`']
        if ev.get('reasons'):
            lines += [f'- {r}' for r in ev['reasons']]
        elif preview.get('note'):
            lines.append(preview['note'])
        return '\n'.join(lines) + '\n'

    lines += [
        '',
        '## Proposed Change (Not Applied)',
        f'- **Contract**: `{prop["contract_id"]}`',
        f'- **Change**: {prop["summary"]}',
    ]
    if prop.get('not_simulated'):
        lines.append('- **Not shown below**: this replay cannot simulate ' + ', '.join(f'`{p}`' for p in prop['not_simulated'])
                     + '. These need new reads or model answers, so the comparison and held-out figures leave them out.')
    d = preview['diff']
    fmt_cell = lambda s: str(s).replace('|', '\\|')
    lines += ['', f'## Side-by-Side Feed Replay (Top {d["top"]})', '', '| Slot | Before | After |', '| ---: | --- | --- |']
    for i in range(max(len(d['before_order']), len(d['after_order']))):
        b = d['before_order'][i] if i < len(d['before_order']) else None
        a = d['after_order'][i] if i < len(d['after_order']) else None
        b_txt = f'{fmt_cell(b["title"])} (`{b["label"]}`)' if b and b.get('label') else (fmt_cell(b['title']) if b else '—')
        a_txt = f'{fmt_cell(a["title"])} (`{a["label"]}`)' if a and a.get('label') else (fmt_cell(a['title']) if a else '—')
        lines.append(f'| {i + 1} | {b_txt} | {a_txt} |')

    lines += ['', '### Entrants']
    if d['entrants']:
        for e in d['entrants']:
            prev = f'was #{e["before_rank"]}' if e['before_rank'] else 'newly promoted'
            lines.append(f'- **#{e["after_rank"]}** ({prev}): {e["title"]} — {e["reason"]}')
    else:
        lines.append('- None')

    lines += ['', '### Removals']
    if d['removals']:
        for r in d['removals']:
            nxt = f'now #{r["after_rank"]}' if r['after_rank'] else 'removed from feed'
            lines.append(f'- **was #{r["before_rank"]}** ({nxt}): {r["title"]} — {r["reason"]}')
    else:
        lines.append('- None')

    lines += ['', '### Position Changes']
    if d['movers']:
        for m in d['movers']:
            arrow = f'+{m["delta"]}' if m['delta'] > 0 else str(m['delta'])
            lines.append(f'- **#{m["before_rank"]} -> #{m["after_rank"]}** ({arrow}): {m["title"]} — {m["reason"]}')
    else:
        lines.append('- None')

    h = preview['holdout']
    fmt_m = lambda v: 'n/a' if v is None else str(v)
    lines += [
        '',
        '## Separate Held-Out Evaluation',
        f'- **Top-{d["top"]} agreement**: {fmt_m(h["top_n_agreement_before"])} -> **{fmt_m(h["top_n_agreement_after"])}**',
        f'- **Pairwise concordance (likes above dislikes)**: {fmt_m(h["pairwise_before"])} -> **{fmt_m(h["pairwise_after"])}**',
        f'- **Worthwhile in top {d["top"]}**: {h["worthwhile_in_top_before"]} -> **{h["worthwhile_in_top_after"]}** '
        f'(disliked in top {d["top"]}: {h["disliked_in_top_before"]} -> **{h["disliked_in_top_after"]}**)',
        f'- **Held-out regressions**: {len(h["regressions"])}',
        f'- **Missed essentials (held-out)**: {len(h["missed_essentials"])}',
    ]
    for reg in h['regressions']:
        lines.append(f'  - Regression (`{reg["kind"]}`): {reg["title"]} (#{reg["before_rank"]} -> #{reg["after_rank"]})')
    for miss in h['missed_essentials']:
        lines.append(f'  - Missed essential: {miss["title"]} (after rank: {miss["after_rank"]})')
    lines += [
        '',
        '## Approval & Rollback',
        '- Nothing has been modified (`applied: false`).',
    ]
    pending = preview.get('proposal')
    if pending and pending.get('proposal'):
        pid = pending['proposal']
        lines += [
            f'- **Pending proposal created**: `{pid}` (not yet installed).',
            f'- To approve: `contract.py apply --proposal {pid}`',
            f'- To reject (zero side effects): `contract.py discard --proposal {pid}`',
        ]
    else:
        lines.append('- To prepare for approval: re-run with `--prepare`, then run `contract.py apply --proposal <id>` (or `contract.py discard --proposal <id>` to reject).')
    lines.append('- To undo after applying: run `contract.py undo --id <contract> --revision <rev> --expected-digest <digest>` and approve the reversal proposal.')
    return '\n'.join(lines) + '\n'


def demo(fixture_path=None):
    """Run the publishable starter-fixture feedback preview with zero private traces or credentials."""
    path = Path(fixture_path) if fixture_path else (PLUGIN / 'evals' / 'feed' / 'feedback-demo.json')
    data = read_json(path)
    return preview(
        run_id=data['run'],
        view=data['view'],
        states=data['states'],
        contracts=data['contracts'],
        explicit_labels=data['labels'],
        instruction=data.get('instruction'),
        top=data.get('top', 6),
        include_held=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['preview', 'demo'])
    parser.add_argument('--run', help='preview: installed run id')
    parser.add_argument('--view', help='preview: installed view id (default: the run\'s view)')
    parser.add_argument('--file', help='preview: a proposed contract file')
    parser.add_argument('--proposal', help='preview: a proposal id from contract.py prepare')
    parser.add_argument('--instruction', help='preview: optional reader goal, e.g. "more first-hand work, fewer announcements"')
    parser.add_argument('--top', type=int, default=10, help='preview: top-N feed slots to compare (default: 10)')
    parser.add_argument('--no-held', action='store_true', help='preview: omit optional held-back items review')
    parser.add_argument('--prepare', action='store_true', help='preview: prepare a pending proposal for approval (never applies)')
    parser.add_argument('--markdown', action='store_true', help='render a markdown side-by-side report')
    args = parser.parse_args()
    try:
        if args.command == 'demo':
            result = demo()
        else:
            result = preview(args.run, args.view, proposed=calibrate.proposed_contract(args), instruction=args.instruction,
                             top=args.top, include_held=not args.no_held, prepare_proposal=args.prepare)
        print(markdown(result) if args.markdown else json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
