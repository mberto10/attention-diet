#!/usr/bin/env python3
"""Measure a list against your labels, and test a change before it is applied.

  report   Per list: how often the current decisions agree with your labels, which items it got
           wrong, how each question scored liked versus disliked items, your comments, and the keep
           rules that would agree best, computed from the stored answers (no model call).
  rejudge  Ask the decision model again about traced items with the current or a proposed contract
           (--file or --proposal) and show agreement before and after, and every item that flips.

A like means "this should be kept", a dislike "this should not". Agreement is the share of
labelled items whose decision matches. Nothing here changes a contract: a better rule or wording
becomes a proposal through contract.py prepare, which you approve.
"""
import argparse
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
import classify  # noqa: E402
from common import read_json, require  # noqa: E402
import contract as contract_api  # noqa: E402
import traces  # noqa: E402

FEW_LABELS = 20


def judged_rows(contract, list_key):
    """Traces the decision model decided; items a sort rule decided are not the model's to answer for."""
    return [r for r in traces.load(contract, list_key) if not r.get('sorted')]


def list_spec(contract, list_key):
    contract_id, thread, name = list_key.split('.')
    require(contract_id == contract['id'] and thread in contract['coverage_threads']
            and name in contract['coverage_threads'][thread]['lists'], f'No list {list_key} in {contract["id"]}')
    return contract['coverage_threads'][thread]['lists'][name]


def rescore(row, versions, exclude_at=None):
    """Scores from a trace's stored answers, with the questions as they were asked."""
    snapshot = versions.get(row.get('classifier_version') or '')
    if not snapshot or not row.get('answers'):
        return None
    asked = classify.questions(snapshot['classifier'], snapshot['content'])
    at = exclude_at if exclude_at is not None else snapshot['classifier'].get('exclude_at', classify.EXCLUDE_AT)
    return classify.scores(row['answers'], asked, at)


def simulate(rows, rule, scored):
    """Kept or not per (run, key), applying the rule per run as a real run would."""
    out = {}
    for run, group in itertools.groupby(sorted(range(len(rows)), key=lambda i: rows[i]['run']), key=lambda i: rows[i]['run']):
        group = list(group)
        decisions = classify.keep(rule, [(rows[i], scored[i]) for i in group])
        for i, decision in zip(group, decisions):
            out[(run, rows[i]['key'])] = decision['kept']
    return out


def label_run(label, rows):
    """The run a label refers to; the latest traced run of the item when the label names none."""
    runs = [r['run'] for r in rows if r['key'] == label['key']]
    return label['run'] if label.get('run') in runs else (runs[-1] if runs else None)


def agreement(labels, rows, predicted):
    pairs = [(label, predicted.get((label_run(label, rows), label['key']))) for label in labels]
    pairs = [(label, kept) for label, kept in pairs if kept is not None]
    if not pairs:
        return None, []
    hits = [label for label, kept in pairs if kept == (label['label'] == 'like')]
    return round(len(hits) / len(pairs), 3), pairs


def evidence_grid(max_level):
    """Valid candidate min_evidence thresholds for a rubric with levels 0..max_level."""
    if max_level is None or max_level < 1:
        return [None]
    if max_level == 1:
        return [None, 0.5, 1.0]
    if max_level == 2:
        return [None, 0.5, 1.0, 1.5]
    steps = [float(i) for i in range(1, int(max_level) + 1)]
    return [None] + sorted(set(steps + [round(max_level - 0.5, 1)]))


def candidates(rule, max_evidence=2):
    """Keep rules of the same family as the list's rule, with and without a valid evidence floor."""
    evidence = evidence_grid(max_evidence)
    if rule == 'every_post':
        return []
    if 'threshold' in rule:
        base = [{'threshold': t / 100} for t in range(30, 100, 5)]
    elif 'top_share' in rule:
        base = [{'top_share': s, **({'min': m} if m else {})} for s in (0.1, 0.15, 0.2, 0.3, 0.4, 0.5) for m in (0, 0.4, 0.5, 0.6, 0.7)]
    else:
        base = [{'top': n, **({'min': m} if m else {})} for n in range(1, 11) for m in (0, 0.4, 0.5, 0.6, 0.7)]
    by = {'rank_by': rule['rank_by']} if rule.get('rank_by') else {}  # keep how the list ranks
    return [{**b, **by, **({'min_evidence': e} if e is not None else {})} for b in base for e in evidence]


def report(contract, list_key):
    spec = list_spec(contract, list_key)
    rows = judged_rows(contract, list_key)
    labelled = list(traces.labels(contract, list_key).values())
    versions = traces.classifier_versions(contract)
    stored = {(r['run'], r['key']): r['kept'] for r in rows}
    current, pairs = agreement(labelled, rows, stored)
    by_key = {}
    for r in rows:
        by_key[r['key']] = r
    wrong = []
    for label, kept in pairs:
        if kept != (label['label'] == 'like'):
            r = by_key[label['key']]
            wrong.append({'key': label['key'], 'label': label['label'], 'kept': kept, 'comment': label.get('comment'),
                          'text': (r.get('title') or r.get('text') or '')[:160], 'scores': r.get('scores'), 'reason': r['reason']})
    questions = {}
    for label, _ in pairs:
        s = rescore(by_key[label['key']], versions)
        snapshot = versions.get(by_key[label['key']].get('classifier_version') or '')
        if not s or not snapshot:
            continue
        for q in classify.questions(snapshot['classifier'], snapshot['content']):
            value = s['answers'].get(q['name'])
            if value is not None:
                questions.setdefault(q['ref'], {'like': [], 'dislike': []})[label['label']].append(value)
    question_means = {ref: {k: (round(sum(v) / len(v), 2) if v else None) for k, v in sides.items()}
                      for ref, sides in questions.items()}
    best = []
    if spec.get('classify') and labelled:
        scored = [rescore(r, versions) for r in rows]
        clf = contract['classifiers'][spec['classify']]
        thread = contract['coverage_threads'][list_key.split('.')[1]]
        src_content = adapters.load(thread['source'])['content']
        ev_on = clf.get('evidence', bool(clf.get('rubric')) or src_content == 'public_posts')
        max_ev = ((len(clf['rubric']['levels']) - 1) if clf.get('rubric') else 2) if ev_on else None
        for rule in candidates(spec['keep'], max_evidence=max_ev):
            value, _ = agreement(labelled, rows, simulate(rows, rule, scored))
            if value is not None:
                best.append({'keep': rule, 'agreement': value})
        best.sort(key=lambda c: (-c['agreement'], len(json.dumps(c['keep']))))
        best = best[:3]
    likes = sum(1 for label in labelled if label['label'] == 'like')
    return {'list': list_key, 'keep': spec.get('keep'), 'classifier': spec.get('classify'),
            'traced_items': len({r['key'] for r in rows}), 'runs': len({r['run'] for r in rows}),
            'labels': {'like': likes, 'dislike': len(labelled) - likes}, 'few_labels': len(labelled) < FEW_LABELS,
            'agreement_now': current, 'wrong': wrong, 'question_means': question_means,
            'comments': [{'label': label['label'], 'comment': label['comment']} for label in labelled if label.get('comment')],
            'better_keep_rules': [c for c in best if current is None or c['agreement'] > current]}


def rejudge(contract, list_key, proposed=None, all_items=False, limit=100, http=None):
    """Ask the model again with the current or a proposed contract; compare with the stored decisions."""
    target = proposed or contract
    spec = list_spec(target, list_key)
    require(spec.get('classify'), 'This list keeps every post; there is nothing to judge')
    rows = judged_rows(contract, list_key)
    labelled = list(traces.labels(contract, list_key).values())
    runs = sorted({r['run'] for r in rows} if all_items else {label_run(label, rows) for label in labelled} - {None},
                  reverse=True)
    require(runs, 'No labelled items in this list yet; label some or pass --all')
    chosen, picked = [], set()
    for run in runs:  # whole runs, newest first, so top_share and top see the cohort they saw then
        group = [r for r in rows if r['run'] == run]
        if chosen and len(chosen) + len(group) > limit:
            break
        chosen += group
        picked.add(run)
    content = adapters.load(target['coverage_threads'][list_key.split('.')[1]]['source'])['content']
    classifier = target['classifiers'][spec['classify']]
    entries = [{'identifier': r['identifier'] or r['key'], 'url': r.get('url'), 'title': r.get('title'),
                'author': r.get('author'), 'published': r.get('published'), 'text': r.get('text')} for r in chosen]
    judged, charged, errors = classify.judge(classifier, content, entries, http)
    after = simulate(chosen, spec['keep'], [s for _, s in judged])
    before = {(r['run'], r['key']): r['kept'] for r in chosen}
    in_scope = [label for label in labelled if label_run(label, chosen) in picked]
    was, _ = agreement(in_scope, chosen, before)
    now, _ = agreement(in_scope, chosen, after)
    labels_by_key = {label['key']: label['label'] for label in in_scope}
    flips = [{'run': r['run'], 'key': r['key'], 'text': (r.get('title') or r.get('text') or '')[:160],
              'before': before[(r['run'], r['key'])], 'after': after[(r['run'], r['key'])], 'label': labels_by_key.get(r['key'])}
             for r in chosen if before[(r['run'], r['key'])] != after[(r['run'], r['key'])]]
    return {'list': list_key, 'model': classifier['model'], 'items': len(chosen), 'runs': len(picked),
            'labelled': len(in_scope), 'agreement_before': was, 'agreement_after': now, 'flips': flips,
            'errors': errors[:5], 'charged_usd': round(charged / 1_000_000, 6)}


def proposed_contract(args):
    if args.file:
        return contract_api.check('contract', read_json(args.file))
    if args.proposal:
        return read_json(contract_api.proposal_path(args.proposal))['contract']
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['report', 'rejudge'])
    parser.add_argument('--contract', required=True)
    parser.add_argument('--list', help='contract.thread.list; report: every judged list when omitted')
    parser.add_argument('--file', help='rejudge: a proposed contract file')
    parser.add_argument('--proposal', help='rejudge: a proposal id from contract.py prepare')
    parser.add_argument('--all', action='store_true', help='rejudge: every traced run, not only those with labels')
    parser.add_argument('--limit', type=int, default=100, help='rejudge: at most this many items (whole runs)')
    args = parser.parse_args()
    try:
        contract = contract_api.load('contract', args.contract)
        require(traces.enabled(contract) or traces.load(contract), f'{args.contract} saves no traces; set memory.traces to true')
        if args.command == 'report':
            lists = [args.list] if args.list else sorted({r['list'] for r in traces.load(contract)})
            result = [report(contract, key) for key in lists]
        else:
            require(args.list, '--list is required')
            result = rejudge(contract, args.list, proposed_contract(args), args.all, args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
