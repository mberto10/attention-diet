"""One story per event: finds kept stories that report the same event as another story of the feed.

Words alone cannot tell. Eight papers write eight headlines about one new berth, while two matches of a
tournament share almost every word. So words only pick what is worth comparing, and the decision model of the
stream answers two questions about each pair. Both must agree. The story then carries `same_as`, the key of the
one it repeats, and ranking.py shows them as one with the others listed under it. Nothing is held back.

Only stories the model judged anyway are compared, within one contract. Without an answer a story stays on its own.
"""
from concurrent.futures import ThreadPoolExecutor
import math
from pathlib import Path
import re
import sys
import threading
import unicodedata

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import classify  # noqa: E402
import cross_source  # noqa: E402
import history  # noqa: E402
import pipeline  # noqa: E402
import ranking  # noqa: E402

DAYS = 4          # reports of one event come within these days of each other
CANDIDATES = 8    # stories one story is compared with, in one call
ALIKE = 0.06      # wording this close is worth asking about
SURE = 0.7        # both answers must reach this
COMMON = cross_source.STOP_WORDS | cross_source.SMALL_WORDS


def words(text):
    """The first letters of each word without accents, so that endings do not matter: vez, veza."""
    plain = ''.join(c for c in unicodedata.normalize('NFKD', str(text or '').lower()) if not unicodedata.combining(c))
    return {w[:6] for w in re.findall(r'\w{3,}', plain) if w not in COMMON}


def likeness(records):
    """A function of two keys: 0 to 1, by the words two stories share. A word few stories use counts for more."""
    parts, uses = {}, {}
    for r in records:
        title = words(r.get('title'))
        parts[r['key']] = title, words(str(r.get('text') or '')[:240]) - title
        for word in title | parts[r['key']][1]:
            uses[word] = uses.get(word, 0) + 1
    weight = {w: math.log((len(parts) + 1) / n) for w, n in uses.items()}
    weights = {k: {**{w: 0.35 * weight[w] for w in text}, **{w: weight[w] for w in title}} for k, (title, text) in parts.items()}
    length = {k: math.sqrt(sum(v * v for v in ws.values())) for k, ws in weights.items()}

    def of(a, b):
        shared = sum(v * weights[b][w] for w, v in weights[a].items() if w in weights[b])
        return shared / (length[a] * length[b]) if length[a] and length[b] else 0.0
    return of


def near(a, b):
    times = ranking.moment(a), ranking.moment(b)
    return None in times or abs(times[0] - times[1]) <= DAYS * 86400


def comparable(record):
    return bool(record.get('kept') and record.get('classifier') and record.get('scores') and record.get('title')
                and not record.get('watch') and not record.get('must_show') and not ranking._is_must_show(record))


def questions(others):
    out = []
    for n, other in enumerate(others):
        title, text = other['title'][:300], ' '.join(str(other.get('text') or '').split())[:160]
        out += [{'name': f's{n}', 'type': 'binary', 'instructions':
                 'Does the quoted item report the same news event or announcement as this other headline, so that a reader '
                 f'of one would find the other a repeat? Other headline: {classify.escape(title)}'},
                {'name': f't{n}', 'type': 'binary', 'instructions':
                 'Is this other story about the very same single event as the quoted item, not merely the same subject? '
                 f'Other story: {classify.escape(title)} | {classify.escape(text)}'}]
    return out


def apply(state, view, http=None, now=None):
    """Compare what this run newly kept with the stories the feed shows, and with each other. Returns how many repeat another."""
    fresh = {}
    for key, entry in state['lists'].items():
        section = ranking.section_for(view, key)
        for r in entry['records']:
            if section and section.get('layout') != 'box' and comparable(r) and not r.get('stays') and not r.get('asked_again'):
                fresh.setdefault(r['key'], r)
    if not fresh or not state.get('run'):
        return 0
    if any(ranking.settings(c).get('mode') == 'cross_source' for c in state['contracts'].values()):
        return 0  # that order collapses overlapping coverage by rules of its own
    at = state['started']
    shown = [r for r in ranking.eligible(state['run']['id'], view, at, state['contracts'])[0]
             if not r['needs_you'] and r['key'] not in fresh and comparable(r)]
    new = sorted(fresh.values(), key=lambda r: (-(r['scores'].get('relevance') or 0), ranking.tie(r)))
    pool, alike, jobs = shown + new, likeness(shown + new), []
    for place, record in enumerate(new, len(shown)):
        contract = record['list'].split('.')[0]
        others = [(alike(record['key'], o['key']), o) for o in pool[:place]
                  if o['list'].split('.')[0] == contract and near(record, o)]
        others = [o for score, o in sorted(others, key=lambda x: (-x[0], x[1]['key'])) if score >= ALIKE][:CANDIDATES]
        model = (state['contracts'][contract]['classifiers'].get(record['classifier']) or {}).get('model')
        if others and model:
            jobs.append((record, others, model))
    failed, start, lock = [], state['charged_micro'], threading.Lock()

    def check():
        with lock:
            reason = pipeline.over_budget(state, now)
        if reason:
            raise classify.BudgetSpent(reason)

    def one(job):
        record, others, model = job
        if len(failed) >= classify.GIVE_UP_AFTER:
            return {}
        try:
            answers, charged = classify.ask_again(model, record, questions(others), http, check)
        except Exception as error:  # noqa: BLE001  a story that cannot be compared stays on its own
            failed.append(error)
            answers, charged = {}, getattr(error, 'charged', 0)
        with lock:  # at once, so that the next request sees it
            state['charged_micro'] += charged
        return answers

    with ThreadPoolExecutor(max_workers=classify.WORKERS) as workers:
        replies = list(workers.map(one, jobs))
    by_key, found = {r['key']: r for r in pool}, 0
    for (record, others, _), answers in zip(jobs, replies):
        sure = [(min(answers.get(f's{n}', 0), answers.get(f't{n}', 0)), -n, o) for n, o in enumerate(others)]
        for score, _, other in sorted(sure, key=lambda x: (-x[0], -x[1])):
            root = by_key.get(other.get('same_as') or other['key'])
            if score >= SURE and (root is None or near(record, root)):  # near its first report too, so a chain cannot drift
                record['same_as'] = other.get('same_as') or other['key']
                found += 1
                break
    if found or state['charged_micro'] != start:
        state['repeats'] = {'found': found, 'charged_micro': state['charged_micro'] - start}
    return found


def fold(posts):
    """One record per event, for the feed: the report the reader could see first, then the best scored. The others
    are its `alternatives`. `score` must be set."""
    groups = {}
    for r in posts:
        groups.setdefault(r.get('same_as') or r['key'], []).append(r)
    out = []
    for group in groups.values():
        group.sort(key=lambda r: (r['first_found'], -r['score'], ranking.tie(r)))
        head, *rest = group
        if rest:
            head['alternatives'] = [{**{k: r.get(k) for k in ('key', 'title', 'url', 'section', 'author', 'published', 'list',
                                                              'first_found')}, 'update': False} for r in rest]
        out.append(head)
    return out
