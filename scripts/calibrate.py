#!/usr/bin/env python3
"""Measure a list against your explicit labels, and re-judge it with a proposed contract.

  report        Per list: how often the installed rules, replayed over the stored answers, agree with
                your labels, which items they get wrong, how each question scored liked versus disliked
                items, your comments, and a better keep rule when there are enough labels to choose one
                on the earlier labels and confirm it on the later ones (no model call).
  rejudge       Ask the decision model again about traced items with the current or a proposed contract
                (--file or --proposal) and show agreement before and after, and every item that flips.

A like means "this should be kept", a dislike "this should not". Agreement is the share of
labelled items whose decision matches. Nothing here changes a contract: a better rule or wording
becomes a proposal through contract.py prepare, which you approve. For what feedback would change
in the whole feed, see feed_preview.py.
"""
import argparse
from datetime import datetime, timezone
import itertools
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
import classify  # noqa: E402
from common import digest, read_json, require  # noqa: E402
import contract as contract_api  # noqa: E402
import proposals  # noqa: E402
import traces  # noqa: E402

FEW_LABELS = 20
MIN_PER_SIDE = 2
MIN_FEED_LABELS = 6     # explicit labels before a whole-feed change is proposed (feed_preview.py)
MIN_HOLDOUT_LABELS = 2  # labels a split sets aside to confirm a change on


def judged_rows(contract, list_key):
    """Traces the decision model decided; an item a sort rule decided, or held as a story already shown, is not the
    model's to answer for."""
    return [r for r in traces.load(contract, list_key) if not r.get('sorted') and r.get('held') != 'Shown before']


def list_spec(contract, list_key):
    contract_id, thread, name = list_key.split('.')
    require(contract_id == contract['id'] and thread in contract['coverage_threads']
            and name in contract['coverage_threads'][thread]['lists'], f'No list {list_key} in {contract["id"]}')
    spec = contract['coverage_threads'][thread]['lists'][name]
    require('keep' in spec, f'{list_key} is a watch stream: its search answers the questions, so there is no keep rule to measure')
    return spec


def rescore(row, versions, exclude_at=None):
    """Scores from a trace's stored answers, with the questions as they were asked."""
    snapshot = versions.get(row.get('classifier_version') or '')
    if not snapshot or not row.get('answers'):
        return None
    asked = classify.questions(snapshot['classifier'], snapshot['content'])
    at = exclude_at if exclude_at is not None else snapshot['classifier'].get('exclude_at', classify.EXCLUDE_AT)
    return classify.scores(row['answers'], asked, at)


def current_content(contract, list_key):
    return adapters.load(contract['coverage_threads'][list_key.split('.')[1]]['source'])['content']


def asks_the_same(row, versions, classifier, content):
    """Whether a trace's stored answers are to the questions, and from the model, this classifier uses."""
    snapshot = versions.get(row.get('classifier_version') or '')
    answered_by = row.get('model') or classifier['model']  # a fallback model's answers are another model's
    return bool(snapshot) and snapshot['classifier']['model'] == classifier['model'] == answered_by and (
        classify.questions(snapshot['classifier'], snapshot['content']) == classify.questions(classifier, content))


def decide(rows, rule, scored):
    """The decision per (run, key), applying the rule per run as a real run would."""
    out = {}
    for run, group in itertools.groupby(sorted(range(len(rows)), key=lambda i: rows[i]['run']), key=lambda i: rows[i]['run']):
        group = list(group)
        decisions = classify.keep(rule, [(rows[i], scored[i]) for i in group])
        for i, decision in zip(group, decisions):
            out[(run, rows[i]['key'])] = decision
    return out


def comparable_decisions(decisions, rule):
    """Missing scores are unknown. For a relative cut they can also change every other place in that run."""
    missing = {pair for pair, d in decisions.items() if d.get('held') == 'No answer'}
    incomplete_runs = {run for run, _ in missing} if rule != 'every_post' and 'threshold' not in rule else set()
    return {pair: d['kept'] for pair, d in decisions.items() if pair not in missing and pair[0] not in incomplete_runs}


def simulate(rows, rule, scored):
    return comparable_decisions(decide(rows, rule, scored), rule)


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


def rule_distance(rule, other):
    """How far a candidate is from the installed rule: settings changed, then by how much."""
    names = set(rule) | set(other)
    changed = [n for n in names if rule.get(n) != other.get(n)]
    size = sum(abs((rule.get(n) or 0) - (other.get(n) or 0)) / (max(rule.get(n) or 0, other.get(n) or 0) or 1)
               for n in changed if n != 'rank_by')
    return len(changed), round(size, 4), json.dumps(rule, sort_keys=True)


KEEP_CHECK_MEANS = {  # said with the report, so the reader hears the reason and not a rule made up in its place
    'too_few_labels': 'Too few labels to recommend a keep rule. Say so; do not propose one of your own.',
    'one_sided_labels': 'The labels are nearly all likes or all dislikes, so no keep rule can be measured. Say so; do not propose one.',
    'one_sided_split': 'The earlier or the later labels hold only one kind of mark, so a rule cannot be confirmed. Say so; do not propose one.',
    'no_better_rule': 'No keep rule agrees with the labels more than the installed one. Look at the wrong items for a wording change instead.',
    'not_confirmed': 'A rule fitted the earlier labels but the later ones did not confirm it (see tried). Do not propose it.',
    'confirmed': 'The rule in better_keep_rules was chosen on the earlier labels and confirmed on the later ones. '
                 'Propose exactly that rule and give held_out_before and held_out_after.',
}


def check_keep_rules(rule, rows, scored, labels, max_evidence):
    """Choose one keep rule on the earlier labels and confirm it on the later ones.
    Returns (rules worth proposing, how the check went)."""
    sides = [sum(label['label'] == side for label in labels) for side in ('like', 'dislike')]
    check = {'labels': len(labels), 'needs': FEW_LABELS}
    if len(labels) < FEW_LABELS:
        return [], {**check, 'status': 'too_few_labels'}
    if min(sides) < MIN_PER_SIDE:
        return [], {**check, 'status': 'one_sided_labels'}
    ordered = sorted(({**label, 'run': label_run(label, rows)} for label in labels),
                     key=lambda m: (m['run'], label_time(m.get('at')), m['key']))
    train, hold, split_by = split_labels(ordered)
    if len(train) < len(hold):  # one big recent run must not leave the choice to a handful of labels
        cut = round(len(ordered) * 0.7)
        train, hold, split_by = ordered[:cut], ordered[cut:], 'timestamp_within_run'
    check.update(train=len(train), held_out=len(hold), split_by=split_by)
    if any({label['label'] for label in part} != {'like', 'dislike'} for part in (train, hold)):
        return [], {**check, 'status': 'one_sided_split'}
    now = simulate(rows, rule, scored)
    train_now, hold_now = agreement(train, rows, now)[0], agreement(hold, rows, now)[0]
    tried = []
    for candidate in candidates(rule, max_evidence=max_evidence):
        value = agreement(train, rows, simulate(rows, candidate, scored))[0]
        if value > train_now:
            tried.append((-value, rule_distance(candidate, rule), candidate))
    if not tried:
        return [], {**check, 'status': 'no_better_rule'}
    value, _, best = min(tried, key=lambda t: t[:2])
    hold_best = agreement(hold, rows, simulate(rows, best, scored))[0]
    found = {'keep': best, 'train_before': train_now, 'train_after': -value,
             'held_out_before': hold_now, 'held_out_after': hold_best}
    if hold_best <= hold_now:
        return [], {**check, 'status': 'not_confirmed', 'tried': found}
    return [found], {**check, 'status': 'confirmed'}


def report(contract, list_key):
    spec = list_spec(contract, list_key)
    rows = judged_rows(contract, list_key)
    labelled = list(traces.labels(contract, list_key).values())
    versions = traces.classifier_versions(contract)
    by_pair = {(r['run'], r['key']): r for r in rows}
    if spec.get('classify'):  # the installed rule over the stored answers, not what older revisions decided
        classifier = contract['classifiers'][spec['classify']]
        content = current_content(contract, list_key)
        at = classifier.get('exclude_at', classify.EXCLUDE_AT)
        same = [asks_the_same(r, versions, classifier, content) for r in rows]
        scored = [rescore(r, versions, at) for r in rows]
        decisions = decide(rows, spec['keep'], scored)
        comparable = {(r['run'], r['key']) for r, ok in zip(rows, same) if ok}
    else:
        decisions = {pair: {'kept': r['kept'], 'reason': r['reason']} for pair, r in by_pair.items()}
        comparable = set(by_pair)
    traced = [label for label in labelled if label_run(label, rows)]
    matching = [label for label in traced if (label_run(label, rows), label['key']) in comparable]
    current, pairs = agreement(matching, rows, comparable_decisions(decisions, spec['keep']))
    current_labels = [label for label, _ in pairs]
    wrong = []
    questions = {}
    for label, kept in pairs:
        pair = (label_run(label, rows), label['key'])
        r = by_pair[pair]
        s = rescore(r, versions)
        if kept != (label['label'] == 'like'):
            wrong.append({'key': label['key'], 'label': label['label'], 'kept': kept, 'comment': label.get('comment'),
                          'text': (r.get('title') or r.get('text') or '')[:160], 'scores': r.get('scores'),
                          'reason': decisions[pair]['reason']})
        if not s:
            continue
        snapshot = versions[r['classifier_version']]
        for q in classify.questions(snapshot['classifier'], snapshot['content']):
            value = s['answers'].get(q['name'])
            if value is not None:
                questions.setdefault(q['ref'], {'like': [], 'dislike': []})[label['label']].append(value)
    question_means = {ref: {k: (round(sum(v) / len(v), 2) if v else None) for k, v in sides.items()}
                      for ref, sides in questions.items()}
    better, check = [], None
    if spec.get('classify') and isinstance(spec['keep'], dict):
        ev_on = classifier.get('evidence', bool(classifier.get('rubric')) or content == 'public_posts')
        max_ev = ((len(classifier['rubric']['levels']) - 1) if classifier.get('rubric') else 2) if ev_on else None
        better, check = check_keep_rules(spec['keep'], rows, scored, current_labels, max_ev)
    likes = sum(1 for label in labelled if label['label'] == 'like')
    return {'list': list_key, 'keep': spec.get('keep'), 'classifier': spec.get('classify'),
            'traced_items': len({r['key'] for r in rows}), 'runs': len({r['run'] for r in rows}),
            'labels': {'like': likes, 'dislike': len(labelled) - likes}, 'few_labels': len(labelled) < FEW_LABELS,
            'agreement_now': current, 'compared_labels': len(pairs),
            'outdated_labels': len(traced) - len(matching), 'unanswered_labels': len(matching) - len(pairs),
            'wrong': wrong, 'question_means': question_means,
            'comments': [{'label': label['label'], 'comment': label['comment']} for label in labelled if label.get('comment')],
            'better_keep_rules': better, 'keep_rule_check': {**check, 'means': KEEP_CHECK_MEANS[check['status']]} if check else None}


def rejudge(contract, list_key, proposed=None, all_items=False, limit=100, http=None):
    """Ask the model again with the current or a proposed contract; compare with the installed keep rule
    over the stored answers, so a decision an older rule made does not count as a flip."""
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
    content = current_content(target, list_key)
    classifier = target['classifiers'][spec['classify']]
    entries = [{'identifier': r['identifier'] or r['key'], 'url': r.get('url'), 'title': r.get('title'),
                'author': r.get('author'), 'published': r.get('published'), 'text': r.get('text'), 'engagement': r.get('engagement')} for r in chosen]
    # Only the classifier's own model is measured: a fallback's answers would pass for it.
    judged, charged, errors = classify.judge(classifier, content, entries, http, fallback=False)
    after = simulate(chosen, spec['keep'], [s for _, s in judged])
    installed = list_spec(contract, list_key) if proposed else spec
    outdated = 0
    if installed.get('classify'):
        versions = traces.classifier_versions(contract)
        was_asked = contract['classifiers'][installed['classify']]
        was_content = current_content(contract, list_key)
        at = was_asked.get('exclude_at', classify.EXCLUDE_AT)
        before = simulate(chosen, installed['keep'], [rescore(r, versions, at) for r in chosen])
        outdated = sum(not asks_the_same(r, versions, was_asked, was_content) for r in chosen)
    else:
        before = {(r['run'], r['key']): r['kept'] for r in chosen}
    in_scope = [label for label in labelled if label_run(label, rows) in picked]
    # Compare exactly the same items on both sides, even during a partial outage.
    common = before.keys() & after.keys()
    paired = [label for label in in_scope if (label_run(label, chosen), label['key']) in common]
    was, _ = agreement(paired, chosen, before)
    now, _ = agreement(paired, chosen, after)
    labels_by_pair = {(label_run(label, chosen), label['key']): label['label'] for label in paired}
    flips = [{'run': r['run'], 'key': r['key'], 'text': (r.get('title') or r.get('text') or '')[:160],
              'before': before[(r['run'], r['key'])], 'after': after[(r['run'], r['key'])], 'label': labels_by_pair.get((r['run'], r['key']))}
             for r in chosen if (r['run'], r['key']) in common and before[(r['run'], r['key'])] != after[(r['run'], r['key'])]]
    return {'list': list_key, 'model': classifier['model'], 'items': len(chosen), 'runs': len(picked),
            'labelled': len(in_scope), 'compared_labels': len(paired), 'unanswered': sum(s is None for _, s in judged),
            'agreement_before': was, 'agreement_after': now,
            'outdated_answers': outdated, 'flips': flips,
            'errors': errors[:5], 'charged_usd': round(charged / 1_000_000, 6)}


label_time = traces.label_time


def split_labels(matched, holdout_share=0.3):
    """Chronologically split explicit labels into disjoint train and holdout sets (preferring whole runs)."""
    total = len(matched)
    if total < 2:
        return list(matched), [], 'insufficient'
    target_hold = max(MIN_HOLDOUT_LABELS, round(total * holdout_share))
    # Group by run name in chronological order
    runs = []
    seen = {}
    for item in matched:
        rn = item['run']
        if rn not in seen:
            seen[rn] = []
            runs.append((rn, seen[rn]))
        seen[rn].append(item)

    if len(runs) >= 2:
        hold, hold_runs = [], set()
        for rn, group in reversed(runs):
            if len(hold) >= target_hold:
                break
            if total - (len(hold) + len(group)) < max(2, MIN_FEED_LABELS - MIN_HOLDOUT_LABELS):
                if hold:
                    break
                # Even the single newest run leaves too few train labels; try if at least 2 remain
                if total - len(group) < 2:
                    hold = []
                    break
            hold = group + hold
            hold_runs.add(rn)
        if len(hold) >= MIN_HOLDOUT_LABELS and len(hold) < total:
            train = [m for m in matched if m['run'] not in hold_runs]
            if len(train) >= 2:
                return train, hold, 'runs'

    # Fallback: chronological split by timestamp within run(s)
    hold_n = min(max(1, total - 2), target_hold)
    return matched[:-hold_n], matched[-hold_n:], 'timestamp_within_run'


def proposed_contract(args):
    if args.file:
        return contract_api.check('contract', read_json(args.file))
    if args.proposal:
        proposal = read_json(proposals.proposal_path(args.proposal))
        document = proposal['contract']
        if proposal['base_digest'] is not None:  # an older one would also take back what changed since
            require(proposal['base_digest'] == digest(contract_api.load('contract', document['id'])),
                    'The contract changed since this proposal was prepared; prepare it again')
        return document
    return None


MOVED = {'feed-preview': 'feed_preview.py preview', 'demo': 'feed_preview.py demo'}  # their commands before 2.51


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['report', 'rejudge', *MOVED])
    parser.add_argument('--contract', help='contract id')
    parser.add_argument('--list', help='contract.thread.list; report: every judged list when omitted')
    parser.add_argument('--file', help='rejudge: a proposed contract file')
    parser.add_argument('--proposal', help='rejudge: a proposal id from contract.py prepare')
    parser.add_argument('--all', action='store_true', help='rejudge: every traced run, not only those with labels')
    parser.add_argument('--limit', type=int, default=100, help='rejudge: at most this many items (whole runs)')
    args, rest = parser.parse_known_args()
    try:
        require(args.command not in MOVED, f'The whole-feed preview has its own command now: {MOVED.get(args.command)}, with the same flags')
        require(not rest, 'Unknown arguments: ' + ' '.join(rest))
        require(args.contract, '--contract is required')
        contract = contract_api.load('contract', args.contract)
        require(traces.enabled(contract) or traces.load(contract), f'{args.contract} saves no traces; set memory.traces to true')
        if args.command == 'report':
            measured = {f'{contract["id"]}.{t}.{n}' for t, thread in contract['coverage_threads'].items()
                        for n, spec in thread['lists'].items() if 'keep' in spec}  # not a removed stream's old traces
            lists = [args.list] if args.list else sorted({r['list'] for r in traces.load(contract)} & measured)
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
