"""Synthetic quality probes. Only an explicit live model can make network requests."""
from collections import Counter
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'scripts'))
import benchmark
import classify
from common import digest, read_json, require
import presets
import ranking


def ratio(a, b):
    return round(a / b, 4) if b else None


def metrics(rows):
    """Keep unknowns in the denominator for coverage and task success, never count them as drops."""
    counts = Counter((r['expected'], r['actual']) for r in rows)
    tp, fp = counts['keep', 'keep'], counts['drop', 'keep']
    tn, fn = counts['drop', 'drop'], counts['keep', 'drop']
    return dict(total=len(rows), answered=tp + fp + tn + fn, correct=tp + tn,
                precision=ratio(tp, tp + fp), recall_on_answered=ratio(tp, tp + fn),
                recall=ratio(tp, sum(r['expected'] == 'keep' for r in rows)),
                false_keeps=[r['id'] for r in rows if r['actual'] == 'keep' and r['expected'] == 'drop'],
                false_drops=[r['id'] for r in rows if r['actual'] == 'drop' and r['expected'] == 'keep'],
                unknown=[r['id'] for r in rows if r['actual'] is None])


def classifiers(model=None, budget_usd=None, split='dev', http=None):
    """Replay hand-authored answers or ask one model sequentially, with no retries or fallback."""
    cases = read_json(HERE / 'classifiers.json')
    library = presets.library()
    require(set(cases) == set(library), 'Every preset needs evaluation cases')
    require(split in ('dev', 'check'), 'Unknown split')
    if model is not None:
        require(model.strip(), 'Missing model ID')
        require(budget_usd and 0 < budget_usd < float('inf'), 'Live evaluation requires a positive finite --budget-usd')
    rows, spent, stopped = [], 0, None
    for name, examples in cases.items():
        spec = library[name]
        classifier = spec['classifier']
        asked = classify.questions(classifier, spec['reads'])
        require('threshold' in spec['keep'], 'A relative cut requires a complete cohort')
        require(len({ex[0] for ex in examples}) == len(examples), 'Duplicate case in ' + name)
        require(Counter((ex[1], ex[2]) for ex in examples) ==
                {(s, label): n for s, n in [('dev', 3), ('check', 2)] for label in ('keep', 'drop')},
                'Unexpected split or label balance in ' + name)
        for ident, group, expected, text, values in examples:
            if group != split:
                continue
            require(len(values) == len(asked), 'Update the answer fixture for ' + name)
            item = {'identifier': ident, 'text': text}
            answers = dict(zip([q['name'] for q in asked], values))
            cost, error = 0, None
            start = time.perf_counter()
            if model:
                answers = {}
                if stopped or spent >= budget_usd * 1_000_000:
                    error = stopped or 'budget_spent'
                else:
                    try:
                        answers, cost = classify.ask(model, item, asked, http)
                        if cost <= 0:
                            stopped = error = 'unmetered'
                            cost = 0
                    except (ValueError, OSError, TypeError, AttributeError, OverflowError) as exc:
                        cost, error = getattr(exc, 'charged', 0), type(exc).__name__
                        stopped = 'stopped_after_error'
                    spent += cost
            scores = classify.scores(answers, asked, classifier.get('exclude_at', classify.EXCLUDE_AT))
            decision = classify.keep(spec['keep'], [(item, scores)])[0]
            actual = ('keep' if decision['kept'] else 'drop') if scores is not None else None
            rows.append(dict(id=name + '/' + ident, classifier=name, expected=expected, actual=actual,
                             error=error or ('invalid_answer' if scores is None else None), charged_micro=cost,
                             latency_ms=round((time.perf_counter() - start) * 1000, 2) if model and not error else None))
    return dict(mode='live' if model else 'synthetic_rule_replay', model=model, split=split,
                charged_micro=spent, dataset_digest=digest(cases), preset_digest=digest(library),
                by_classifier={k: metrics([r for r in rows if r['classifier'] == k]) for k in cases},
                totals=metrics(rows), cases=rows)


def events():
    pairs = read_json(HERE / 'feed/events.json')
    require(len({p[0] for p in pairs}) == len(pairs) and Counter(p[1] for p in pairs) == {True: 8, False: 8},
            'Unexpected event pair IDs or balance')
    results = []
    for ident, same, a, b in pairs:
        records = [dict(key=str(i), list=f'demo.news.p{i}', title=title, url=f'https://p{i}.example.org/news',
                        first_found=1800000000, needs_you=False, section='News') for i, title in enumerate((a, b))]
        ranked = ranking.rank(None, records, 1800000000, {'demo': {'feed': {'mode': 'cross_source'}}})['ranked']
        merged = len(ranked) == 1 and ranked[0].get('cluster_size') == 2
        require(merged or (len(ranked) == 2 and {r['key'] for r in ranked} == {'0', '1'}), 'Lost a report in ' + ident)
        results.append(dict(id=ident, expected_merge=same, merged=merged))
    return dict(total=len(pairs), distinct=sum(not x[1] for x in pairs), dataset_digest=digest(pairs),
                false_merges=[r['id'] for r in results if r['merged'] and not r['expected_merge']],
                missed_merges=[r['id'] for r in results if not r['merged'] and r['expected_merge']])


def replay():
    """Compare frozen orders to independent saved orders, then apply a fictional reader rubric."""
    data = read_json(HERE / 'feed/fixture.json')
    baseline = read_json(HERE / 'feed/baseline.json')
    require(len(data['states']) == len(baseline['editions']), 'Unexpected edition count')
    result = []
    for n, edition in enumerate(baseline['editions'], 1):
        states = data['states'][:n]
        case = benchmark.snapshot(states, data['view'], candidate='cross_source')
        case = json.loads(json.dumps(case))
        require(case['day'] == edition['day'], 'Unexpected edition date')
        ids = {i: digest(f'day-{n}-{i}') for i in range(1, 15)}
        votes = {key: dict(grade='essential' if i in edition['essential'] else 'worth' if i in edition['worth'] else 'pass',
                           discovery=False, same_as=None) for i, key in ids.items()}
        keys = benchmark.review_ids(case)
        scores = benchmark.day_report(case, {k: votes[k] for k in keys})
        require(scores['status'] == 'complete', 'Incomplete synthetic edition')
        drift = [name for name in ('ranked', 'newest', 'rotation', 'cross_source')
                 if case['orders'].get(name) != [ids[i] for i in (edition if name == 'cross_source' else baseline)[name]]]
        for mode in ('ranked', 'cross_source'):
            require(benchmark.replay(case, mode=mode) == case['orders'][mode], f'{mode} replay mismatch')
        result.append(dict(day=case['day'], pinned=case['pinned'], changed_orders=drift, methods=scores['methods']))
    pairs = events()
    pairs['new_errors'] = {kind: sorted(set(pairs[kind]) - set(known))
                           for kind, known in baseline['known_errors'].items()}
    return dict(baseline=baseline['commit'], dataset_digest=digest([baseline, data]), editions=result,
                pins_match=[r['pinned'] for r in result] == baseline['pinned'],
                exact_replays=2 * len(result), events=pairs)
