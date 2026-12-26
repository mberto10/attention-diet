#!/usr/bin/env python3
"""One run: every list goes fetch -> already shown? -> sort rules -> classify -> keep, then one view is rendered.

  start   Load a run (or contracts and a view), read every list Python can read (treg, feeds),
          sort, classify and keep, and print the tasks for lists only the agent can read (connectors,
          browser). --test reads without memory and writes a preview instead of the view's output.
  ingest  Hand over the items the agent read for one list, each with the adapter's proof field,
          or --unavailable with the reason the list could not be read.
  kept    The kept items, for the agent to write one line each.
  render  Settle the pooled lists, render the view, save what was shown (kept and below the cut) to memory and, with
          memory.traces, every judged item to the traces.
  published  Remember the Artifact url a view was published to.
  refresh A Refresh of an installed run: only the lists Python reads, judged and traced,
          with no page and nothing remembered as shown.

start --run ID --agent is the other half of a Refresh, made from a chat: only the lists the agent reads. render then
finishes it as a Refresh: the kept items reach the feed, no page is written and nothing is remembered as shown.

State lives in one run folder (~/.local/state/attention-diet/runs/<run>), printed by start.
"""
import argparse
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
import classify  # noqa: E402
from common import read_json, require, state_home, web_link, write_json, write_private  # noqa: E402
import contract as contract_api  # noqa: E402
import cross_source  # noqa: E402
import exa_source  # noqa: E402
import history  # noqa: E402
import item_identity as identity  # noqa: E402
import keys  # noqa: E402
import memory  # noqa: E402
import sorting  # noqa: E402
import traces  # noqa: E402
import treg_source  # noqa: E402
import views  # noqa: E402

TEXT_LIMIT = 1000
DONE = {'done', 'unavailable', 'skipped'}


# Loading and state.
def test_view(contracts, only=None):
    sections = [{'from': f'{c["id"]}.{t}.{n}', 'label': n.replace('-', ' ').capitalize()}
                for c in contracts for t, thread in c['coverage_threads'].items() for n in thread['lists']]
    if only:
        sections = [s for s in sections if s['from'] == only]
        require(sections, f'No list {only}')
    return {'schema': 'attention-view/2.0', 'id': 'test-run', 'title': 'Test run', 'template': 'needs-you',
            'sections': sections, 'empty_section': 'show', 'item': {'line': 'text', 'reasons': 'toggle'}}


def read_before(contracts, run, stories):
    """{stream: whether a read left entries over} for the streams an earlier run read from the same place.
    The seen items are the whole contract's, so they cannot tell: a new stream may list a story another one showed."""
    def places(contracts):
        return {f'{c["id"]}.{thread_id}.{name}': {k: v for k, v in (spec.get('fetch') or {}).items() if k != 'max'}
                for c in contracts for thread_id, thread in c['coverage_threads'].items()
                for name, spec in thread['lists'].items()}

    if not run:
        return {row['list']: False for row in stories}
    now, found = places(contracts), {}
    for earlier in history.run_states(run['id']):
        then = places(earlier['contracts'].values())
        for key, entry in earlier['lists'].items():
            if entry.get('status') == 'done' and key in now and then.get(key) == now[key]:
                found[key] = found.get(key, False) or bool((entry.get('coverage') or {}).get('more_available'))
    return found


def waiting(run):
    """The items the model left unanswered in the last check that asked about them. They are not remembered as
    read, and a source must not pass over them because it listed newer ones since."""
    found = set()
    for earlier in history.run_states(run['id']) if run else []:
        for entry in earlier['lists'].values():
            for record in entry['records']:
                (found.add if record.get('held') == 'No answer' and not record.get('watch') else found.discard)(record['key'])
    return sorted(found)


def new_state(run=None, contract_ids=(), view_id=None, test=False, only=None, now=None, view_file=None, refresh=False,
              drafts=None, connected=False, agent=False):
    """`agent` keeps only the lists the agent reads, and the pools drawn from them. `drafts` maps a contract id to
    a document to read instead of the installed one, for a test run only."""
    now = time.time() if now is None else now
    require(not drafts or test, 'Only a test run reads a contract that is not installed')
    if run:
        contract_ids, view_id = run['contracts'], run['view']
    require(contract_ids, 'Name a run, or contracts and a view')
    contracts = [(drafts or {}).get(c) or contract_api.load('contract', c) for c in contract_ids]
    if test and not view_id and not view_file:
        view = test_view(contracts, only)
    else:
        require(view_id or view_file, '--view is required without --run')
        view = contract_api.check('view', read_json(view_file)) if view_file else contract_api.load('view', view_id)
        contract_api.check_view_against(view, contracts)
        require(view.get('target') != 'server' or run, f'View {view["id"]} is a feed view (target server): the feed '
                                                       'shows the runs of one run definition. Start it with --run.')
        if test and view.get('target') == 'server':
            view = test_view(contracts, only)  # a test previews its lists on a page; the feed never shows a test
    sources = {t['source']: adapters.load(t['source']) for c in contracts for t in c['coverage_threads'].values()}
    name = f'{history.stamp(now)}-{run["id"] if run else ("test" if test else view_id)}' + ('-refresh' if refresh or agent else '')
    folder = history.claim(name)
    if test:
        out = folder / 'test.html'
    elif view.get('target') == 'server':
        out = None  # the feed serves the run; no page is written
    else:
        out = Path((run or {}).get('out') or folder / 'view.html').expanduser()
    shown = set() if test else {identity.count_key(k) for c in contracts for k in memory.seen(c)}  # older keys too
    since = datetime.fromtimestamp(now - STORY_DAYS * 86400, timezone.utc)
    stories = [] if test else [row for c in contracts for row in memory.recent(c, since)]
    wanted = None
    if only:
        contract_id, thread_id, list_name = only.split('.')
        spec = next(c for c in contracts if c['id'] == contract_id)['coverage_threads'][thread_id]['lists'][list_name]
        wanted = {only} | {f'{contract_id}.{thread_id}.{name}' for name in spec.get('from', [])}
    lists = {}
    for c in contracts:
        for thread_id, thread in c['coverage_threads'].items():
            for list_name, spec in thread['lists'].items():
                key = f'{c["id"]}.{thread_id}.{list_name}'
                if wanted is not None and key not in wanted:
                    continue
                source = sources[thread['source']]
                if agent and adapters.reads_by(source) != 'agent':
                    continue  # a pool draws from its own source's lists, so it stays with them
                if refresh and not connected and ('from' in spec or 'watch' in spec or adapters.reads_by(source) != 'python'):
                    continue  # without `connected`: pools, watches and the agent's lists wait for a run
                lists[key] = {'contract': c['id'], 'thread': thread_id, 'list': list_name, 'status': 'pending',
                              'reads_by': 'pool' if 'from' in spec else adapters.reads_by(source), 'records': []}
    return {'dir': str(folder), 'run': run, 'test': test, 'view': view, 'out': str(out) if out else None, 'started': now,
            'budget': (run or {}).get('budget') or {'usd': 1.0, 'minutes': 10}, 'charged_micro': 0,
            'contracts': {c['id']: c for c in contracts}, 'sources': sources, 'shown': sorted(shown),
            'shown_stories': stories, 'read_before': read_before(contracts, run, stories),
            'waiting': waiting(run), 'lists': lists, 'notices': [], 'lines': {}}


def save(state):
    history.save(state)


def load_state(folder):
    return history.load(folder)


def spec_of(state, key):
    entry = state['lists'][key]
    return state['contracts'][entry['contract']]['coverage_threads'][entry['thread']]['lists'][entry['list']]


def thread_of(state, key):
    entry = state['lists'][key]
    return state['contracts'][entry['contract']]['coverage_threads'][entry['thread']]


def claimed(state):
    """Items already shown, or already taken by an earlier list of this run, are not fetched again."""
    keys = set(state['shown'])
    for entry in state['lists'].values():
        if entry['reads_by'] != 'pool':
            keys |= {r['key'] for r in entry['records']}
    return keys


STORY_DAYS = 14  # how far back an item counts as a story already shown


def repeats(state, key, entries):
    """For each entry, the story it repeats: one shown in the last STORY_DAYS days, or kept by another list of
    this run, under another link. Matched by headline (cross_source.same_story), so a repeat costs no model call."""
    # url_group is the item's own key: a shared link is identity's job, and mail links differ only after '#'.
    earlier = [{**row, 'text': '', 'url_group': row['key'], 'shown': (row.get('shown_at') or '')[:10]}
               for row in state.get('shown_stories', [])]
    earlier += [{'key': r['key'], 'title': r['title'], 'url': r.get('url'), 'url_group': r['key'], 'list': r['list'],
                 'text': '', 'shown': 'in this run'}
                for other, entry in state['lists'].items() if other != key
                for r in entry['records'] if r.get('kept') and r.get('title')]
    if state['sources'][thread_of(state, key)['source']]['content'] == 'private_communication':
        return [None] * len(entries)  # two mails with one subject are two mails
    anchors = [cross_source._Headline(row) for row in earlier]
    found = []
    for item in entries:
        match = None
        if anchors and item.get('title'):
            own = identity.count_key(item['identifier'])
            headline = cross_source._Headline({'title': item['title'], 'url': item.get('url'), 'url_group': own,
                                               'list': key, 'text': ''})
            # An "Update:" or "Correction:" is news about a story, not the story again.
            match = None if headline.follow_up else next((a.record for a in anchors if a.record['key'] != own
                                                          and cross_source._matches(headline, a, STORY_THRESHOLD)), None)
        found.append(match)
    return found


STORY_THRESHOLD = 0.55  # cross_source's own default


def over_budget(state, now=None, pending_micro=0, free=False):
    """Why the run may not go on, or None. `free` is for a step that charges nothing: a run with a budget of 0
    still reads its free sources."""
    elapsed = (time.time() if now is None else now) - state['started']
    if elapsed >= state['budget']['minutes'] * 60:
        return 'the time budget was spent'
    if free and not state['budget']['usd']:
        return None
    if state['charged_micro'] + pending_micro >= state['budget']['usd'] * 1_000_000:
        return 'the cost budget was spent'
    return None


# Sort, classify and keep one list's entries.
ITEM_FIELDS = ('identifier', 'url', 'title', 'author', 'published', 'text', 'via', 'engagement', 'proof', 'image')


def decide(state, key, entries, http=None, now=None):
    spec, entry = spec_of(state, key), state['lists'][key]
    contract = state['contracts'][entry['contract']]
    content = state['sources'][thread_of(state, key)['source']]['content']
    service = state['sources'][thread_of(state, key)['source']]['service']
    sorted_ = sorting.apply(spec.get('sort'), entries)
    repeated = repeats(state, key, entries)
    sorted_ = [s if s or not r else {'kept': False, 'reason': f'Same story as “{r["title"][:90]}”, shown {r["shown"]}',
                                      'held': 'Shown before', 'repeat_of': r['key']}
               for s, r in zip(sorted_, repeated)]
    rest = [e for e, s in zip(entries, sorted_) if s is None]
    if spec['keep'] == 'every_post' or not rest:
        judged, errors = [(e, None) for e in rest], []
        classifier = None if spec['keep'] == 'every_post' else contract['classifiers'][spec['classify']]
    else:
        classifier = contract['classifiers'][spec['classify']]
        judged, charged, errors = classify.judge(classifier, content, rest, http,
                                                  over_budget=lambda cost: over_budget(state, now, cost))
        state['charged_micro'] += charged
        entry['charged_micro'] = entry.get('charged_micro', 0) + charged
    decided = iter(zip(judged, classify.keep(spec['keep'], judged)))
    records = []
    for item, by_rule in zip(entries, sorted_):
        base = {**{k: item.get(k) for k in ITEM_FIELDS}, 'key': identity.count_key(item['identifier']), 'list': key,
                'service': service}
        if by_rule:
            records.append({**base, 'classifier': None, 'model': None, 'scores': None, 'answers': None,
                            'rank': 1.0 if by_rule['kept'] else 0.0, **by_rule})
            continue
        (_, scores), decision = next(decided)
        model = (scores or {}).get('model') or (classifier['model'] if classifier else None)  # the fallback, if it answered
        records.append({**base, 'classifier': spec.get('classify'), 'model': model,
                        'scores': {k: v for k, v in (scores or {}).items() if k not in ('answers', 'model')} or None,
                        'answers': (scores or {}).get('answers'),
                        'rank': (scores or {}).get('rank', 1.0 if decision['kept'] else 0.0), **decision})
        if classifier and model != classifier['model']:
            records[-1]['reason'] += f' (answered by {model}, the fallback model)'
            records[-1]['fallback'] = True
    entry['records'] = records
    entry['errors'] = errors
    if errors:
        reason = over_budget(state, now) or errors[0].split(': ', 1)[-1][:160]
        state['notices'].append(f'{key}: the decision model did not answer for {len(errors)} of {len(rest)} items ({reason})')


SOURCES_AT_ONCE = 8
FREE_READS = ('feed', 'github', 'huggingface')  # access types that charge nothing: read before their turn, side by side


def fetch_list(state, key, seen, runner=None, opener=None, http=None, now=None):
    spec, source = spec_of(state, key), state['sources'][thread_of(state, key)['source']]
    elsewhere = [a for name, other in thread_of(state, key)['lists'].items() if name != state['lists'][key]['list']
                 for a in adapters.as_list((other.get('fetch') or {}).get('accounts'))]
    return adapters.fetch(source, spec, seen, elsewhere, runner, opener, now, http, key in state['read_before'],
                          state['read_before'].get(key, False), frozenset(state.get('waiting', ())))


def read_ahead(state, pool, runner=None, opener=None, http=None, now=None):
    """{list: future of its read} for the lists that cost nothing to read. The lists of one source stay one after
    another, because a source may ask for a pause; sources that charge wait for their turn and the budget check."""
    seen, by_source, reads = claimed(state), {}, {}
    for key, entry in state['lists'].items():
        source = state['sources'][thread_of(state, key)['source']]
        if entry['reads_by'] == 'python' and entry['status'] == 'pending' and source['access']['type'] in FREE_READS:
            by_source.setdefault(source['id'], []).append(key)
            reads[key] = Future()

    def read(keys):
        for key in keys:
            try:
                reads[key].set_result(fetch_list(state, key, seen, runner, opener, http, now))
            except Exception as error:  # noqa: BLE001  raised again where the list has its turn
                reads[key].set_exception(error)

    for keys in by_source.values():
        pool.submit(read, keys)
    return reads


def read_python_list(state, key, runner=None, opener=None, http=None, now=None, ahead=None):
    """Read and judge one list. `ahead` is its read when it was started early; one that holds an item an earlier
    list has taken since is read again, so the list still fills up to its max with other items."""
    entry, spec = state['lists'][key], spec_of(state, key)
    try:
        got, taken = ahead.result() if ahead else None, claimed(state)
        if got is None or any(identity.count_key(e['identifier']) in taken for e in got['entries']):
            got = fetch_list(state, key, taken, runner, opener, http, now)
    except Exception as error:  # noqa: BLE001  one source's odd answer never ends the run
        error = str(error) or type(error).__name__
        entry.update(status='unavailable', reason=error)
        state['notices'].append(f'{key} was not read: {error}')
        return
    state['charged_micro'] += got['charged_micro']
    entry['charged_micro'] = entry.get('charged_micro', 0) + got['charged_micro']
    entry['checked_at'] = time.time() if now is None else now
    entry['coverage'] = got['coverage']
    state.setdefault('listed', []).extend(got.get('listed', ()))
    coverage = got['coverage']
    for failure in adapters.coverage_failures(coverage):
        state['notices'].append(f'{key}: {failure}')
    if not coverage.get('identified') and coverage.get('unidentified'):
        state['notices'].append(f'{key}: the source answered, but with no readable items')
    if 'watch' in spec:
        entry['records'] = [watch_record(state, key, spec, got)]
    else:
        decide(state, key, got['entries'], http, now)
    entry['status'] = 'done'


def watch_record(state, key, spec, got):
    """One record for a watch list: shown when show_when reaches show_at and a page is new to you."""
    watch, answers = spec['watch'], got['answers']
    gate = answers.get(watch['show_when'])
    p = exa_source.settled(gate)
    new = [page for page in got['pages'] if not page.get('already_shown')]
    lead = (new or got['pages'] or [{}])[0]
    if p is None:
        kept, held = False, 'No answer'
    elif p < watch['show_at'] or (watch.get('show_on') and gate.get('choice') not in watch['show_on']):
        kept, held = False, 'Watch not settled'
    elif not new:
        kept, held = False, 'Nothing new'
    else:
        kept, held = True, None
    others = [exa_source.words(name, answer) for name, answer in answers.items() if name != watch['show_when']]
    reason = '; '.join([exa_source.words(watch['show_when'], gate)] + others
                       + ([f'{len(new)} new of {len(got["pages"])} pages'] if got['pages'] else ['no pages']))
    return {**{k: lead.get(k) for k in ITEM_FIELDS}, 'identifier': f'watch:{key}', 'key': f'watch:{key}', 'list': key,
            'service': state['sources'][thread_of(state, key)['source']]['service'], 'classifier': None, 'model': None,
            'scores': None, 'answers': answers, 'rank': p or 0.0, 'kept': kept, 'reason': reason,
            **({'held': held} if held else {}), 'proof': got.get('request_id'),
            'watch': {'show_when': watch['show_when'], 'probability': p,
                      'pages': [{k: page.get(k) for k in ('identifier', 'url', 'title', 'published')} | {
                          'key': identity.count_key(page['identifier']), 'list': key} for page in new]}}


def pooled(spec, record):
    """not_kept takes what was judged and not kept; sorted_out what a drop rule (of `by`, if named) held back."""
    if spec['pool'] == 'not_kept':
        return not record.get('sorted')
    return bool(record.get('sorted')) and record['sorted'] in spec.get('by', [record['sorted']])


def settle_pools(state, http=None, now=None):
    """A pooled list runs once every list it draws from is finished."""
    for key, entry in state['lists'].items():
        if entry['reads_by'] != 'pool' or entry['status'] in DONE:
            continue
        spec = spec_of(state, key)
        sources = [f'{entry["contract"]}.{entry["thread"]}.{name}' for name in spec['from']]
        if not all(state['lists'].get(s, {}).get('status') in DONE for s in sources):
            continue
        kept = {r['key'] for s in sources for r in state['lists'][s]['records'] if r['kept']}
        pool, keys = [], set()
        for s in sources:
            for r in state['lists'][s]['records']:
                if not r['kept'] and pooled(spec, r) and r['key'] not in kept and r['key'] not in keys:
                    keys.add(r['key'])
                    pool.append({k: r.get(k) for k in ITEM_FIELDS})
        reason = over_budget(state, now, free=True)
        if reason:
            entry.update(status='skipped', reason=reason)
            state['notices'].append(f'{key} was not judged: {reason}')
            continue
        decide(state, key, pool, http, now)
        entry['status'] = 'done'


def skip_expired_tasks(state, now=None):
    """Withdraw pending connector and browser reads as soon as the run spends its budget."""
    reason = over_budget(state, now, free=True)
    if not reason:
        return
    for key, entry in state['lists'].items():
        if entry['reads_by'] == 'agent' and entry['status'] in ('pending', 'agent'):
            entry.update(status='skipped', reason=reason)
            state['notices'].append(f'{key} was not read: {reason}')


def collect(state, runner=None, opener=None, http=None, now=None, progress=lambda message: None):
    """Free sources are read side by side while the lists are judged one after another, in the contract's order."""
    waiting = [key for key, e in state['lists'].items() if e['reads_by'] == 'python' and e['status'] == 'pending']
    with ThreadPoolExecutor(max_workers=SOURCES_AT_ONCE) as pool:
        ahead = {} if over_budget(state, now, free=True) else read_ahead(state, pool, runner, opener, http, now)
        for number, key in enumerate(waiting, 1):
            entry = state['lists'][key]
            source = state['sources'][thread_of(state, key)['source']]
            reason = over_budget(state, now, free=source['access']['type'] in FREE_READS)
            if reason:
                entry.update(status='skipped', reason=reason)
                state['notices'].append(f'{key} was not read: {reason}')
                continue
            name = adapters.display(source) or (source.get('display') or {}).get('name') or 'web feeds'
            progress(f'Checking {name}, {number} of {len(waiting)}')
            read_python_list(state, key, runner, opener, http, now, ahead.get(key))
    settle_pools(state, http, now)
    skip_expired_tasks(state, now)
    for key, entry in state['lists'].items():
        if entry['reads_by'] == 'agent' and entry['status'] == 'pending':
            spec, thread = spec_of(state, key), thread_of(state, key)
            entry['task'] = adapters.agent_task(state['sources'][thread['source']], state['contracts'][entry['contract']],
                                                entry['thread'], thread, entry['list'], spec)
            entry['status'] = 'agent'


def unjudged(state):
    """{items, why} when the decision model left items unanswered: the sources were read, and nothing fits is not true."""
    errors = [error for entry in state['lists'].values() for error in entry.get('errors') or []]
    return {'unjudged': {'items': len(errors), 'why': keys.why_unanswered(errors)}} if errors else {}


def summary(state):
    return {'dir': state['dir'], 'test': state['test'], **unjudged(state),
            'agent_tasks': [e['task'] for e in state['lists'].values() if e['status'] == 'agent'],
            'lists': {k: {'status': e['status'], 'looked_at': len(e['records']),
                          'kept': sum(r['kept'] for r in e['records']), **({'reason': e['reason']} if e.get('reason') else {})}
                      for k, e in state['lists'].items()},
            'charged_usd': round(state['charged_micro'] / 1_000_000, 6), 'notices': state['notices']}


# Items the agent read.
def normalize(item, proof, account, via):
    require(isinstance(item, dict), 'Each item must be an object')
    identifier = item.get('identifier') or item.get('url')
    require(isinstance(identifier, str) and identifier.strip(), 'Each item needs an identifier or url')
    if proof:
        value = item.get(proof['field'])
        require(isinstance(value, str) and re.search(proof.get('pattern', '.'), value),
                f'{identifier}: missing proof field {proof["field"]} ({proof["describe"]})')
        if account:
            require(adapters.names_account(proof, value, account),
                    f'{identifier}: {proof["field"]} names another account than {account}')
    text = ' '.join(str(item.get('text') or '').split())
    published = treg_source.moment(item.get('published'))
    return {'identifier': identity.canonical_identifier(identifier), 'url': web_link(item.get('url')),
            'title': ' '.join(str(item.get('title') or '').split())[:300] or None, 'author': item.get('author'),
            'published': published.isoformat() if published else None,
            'text': text[:TEXT_LIMIT] + ('…' if len(text) > TEXT_LIMIT else ''), 'via': via,
            'proof': item.get(proof['field']) if proof else None}


def ingest(state, key, payload=None, unavailable=None, http=None, now=None):
    require(key in state['lists'], f'No list {key} in this run')
    entry = state['lists'][key]
    skip_expired_tasks(state, now)
    if entry['reads_by'] == 'agent' and entry['status'] == 'skipped':
        settle_pools(state, http, now)
        return
    require(entry['status'] == 'agent', f'{key} is not waiting for the agent (status {entry["status"]})')
    task = entry['task']
    if unavailable:
        entry.update(status='unavailable', reason=unavailable)
        state['notices'].append(f'{task.get("connector") or task["source"]} not checked: {unavailable}')
        settle_pools(state, http, now)
        skip_expired_tasks(state, now)
        return
    require(isinstance(payload, dict) and isinstance(payload.get('items'), list), 'Supply {"via": tool, "items": [...]}')
    via = payload.get('via')
    require(not task.get('tools') or adapters.connector_tool(task.get('connector'), task['tools'], via),
            f'via must be one of {task.get("tools")}' + (f', or the same tool under a namespace that names {task["connector"]}'
                                                       if task.get('connector') else ''))
    undated = [raw.get('url') for raw in payload['items'] if isinstance(raw, dict) and not treg_source.moment(raw.get('published'))]
    require(task['access'] != 'agent' or not undated, 'No date that can be read for ' + ', '.join(map(str, undated)) + '. A front page or an old report '
            'would pass for news. Open each page and give its date as published (2027-01-31, or a time with its zone), or leave the page out. Never guess one.')
    accept_items(state, key, payload['items'], via, http, now)


def accept_items(state, key, items, via, http=None, now=None):
    """Apply the same account, proof, age, deduplication and filter rules to verified API and agent reads."""
    entry = state['lists'][key]
    task = entry['task']
    cutoff = (time.time() if now is None else now) - task['window_hours'] * 3600
    taken, entries, older = claimed(state), [], 0
    for raw in items:
        item = normalize(raw, task.get('proof'), task.get('account'), via)
        whole_day = isinstance(raw.get('published'), str) and treg_source.DAY_ONLY.match(raw['published'].strip())
        if item['published'] and datetime.fromisoformat(item['published']).timestamp() + (86399 if whole_day else 0) < cutoff:
            older += 1
            continue
        key_ = identity.count_key(item['identifier'])
        if key_ not in taken:
            taken.add(key_)
            entries.append(item)
    entry['checked_at'] = time.time() if now is None else now
    entry['coverage'] = {'handed_over': len(items), 'outside_window': older,
                         'more_available': len(entries) > task['fetch']['max']}
    decide(state, key, entries[:task['fetch']['max']], http, now)
    entry['status'] = 'done'
    settle_pools(state, http, now)
    skip_expired_tasks(state, now)


# Lines and rendering.
def kept_records(state):
    """Each kept item once, from the first list that kept it."""
    out, keys = [], set()
    for entry in state['lists'].values():
        for r in entry['records']:
            if r['kept'] and not r.get('stays') and r['key'] not in keys:
                keys.add(r['key'])
                out.append(dict(r, line=state['lines'].get(r['key'])))
    return out


def held_counts(state):
    kept = {r['key'] for r in kept_records(state)}
    counts, keys = {}, set()
    for entry in state['lists'].values():
        for r in entry['records']:
            if not r['kept'] and r['key'] not in kept and r['key'] not in keys:
                keys.add(r['key'])
                counts[r.get('held') or 'Held back'] = counts.get(r.get('held') or 'Held back', 0) + 1
    return [{'reason': k, 'count': v} for k, v in counts.items()]


def borderline_records(state, per_list):
    """For labelling: the best-ranked items each judged list did not keep and did not exclude."""
    kept = {r['key'] for r in kept_records(state)}
    out, taken = [], set()
    for entry in state['lists'].values():
        candidates = sorted((r for r in entry['records'] if not r['kept'] and r.get('scores') and not r['scores'].get('excluded_by')
                             and r.get('held') != 'No answer' and r['key'] not in kept and r['key'] not in taken),
                            key=lambda r: -(r.get('rank') or 0))[:per_list]
        taken |= {r['key'] for r in candidates}
        out += candidates
    return out


def published(view_id, url):
    """Remember the Artifact a view publishes to, so the next run updates the same page."""
    write_json(state_home() / 'views' / f'{view_id}.json', {'url': url})
    return {'view': view_id, 'url': url}


def settle(state, lines=None, http=None, now=None):
    """No list is left open: what the agent did not hand over is reported."""
    settle_pools(state, http, now)
    skip_expired_tasks(state, now)
    for key, entry in state['lists'].items():
        if entry['status'] == 'agent':
            entry.update(status='unavailable', reason='the agent did not hand over its items')
            state['notices'].append(f'{key} not checked: the agent did not hand over its items')
        elif entry['status'] == 'pending':
            entry.update(status='skipped', reason='its streams were not finished')
    settle_pools(state, http, now)
    state['lines'].update({k: ' '.join(str(v).split())[:200] for k, v in (lines or {}).items() if isinstance(v, str)})


def render(state, lines=None, http=None, now=None):
    settle(state, lines, http, now)
    folded = 0
    if state.get('run') and not state['test'] and state['view'].get('target') == 'server':
        import rules_changed  # noqa: E402
        import same_event  # noqa: E402
        rules_changed.apply(state, http=http, now=now)
        folded = same_event.apply(state, state['view'], http, now)
    records = kept_records(state)
    view = state['view']
    run_id = Path(state['dir']).name
    feedback = (view.get('feedback') or {}).get('enabled', False)
    borderline = borderline_records(state, (view.get('feedback') or {}).get('held_per_list', 2)) if feedback else []
    result = {'out': state['out'], 'kept': len(records) - folded, 'notices': state['notices']}
    if folded:
        result['folded'] = folded  # further reports of an event, listed under its story
    if view.get('target') == 'server':  # a feed run: the feed server shows it, so no page is written
        result['new'] = [rules_changed.named(r) for r in records if not r.get('same_as')][:60]
        result['feed'] = {'run': state['run']['id'], 'view': view['id'],
                          'serve': f'feed_server.py serve --run {state["run"]["id"]}',
                          'open': f'start.py open {state["run"]["id"]}'}
    else:
        page = views.build(view, records, held_counts(state), state['notices'],
                           datetime.fromtimestamp(now).astimezone() if now else None, run_id, borderline, state['contracts'])
        write_private(state['out'], page['html'])
        state['page'] = page['page']
    if view.get('target') == 'artifact':
        known = state_home() / 'views' / f'{view["id"]}.json'
        result['publish'] = {'target': 'artifact', 'file': state['out'], 'capabilities': {'db': {}},
                             'url': read_json(known).get('url') if known.is_file() else None}
    if not state['test']:
        offered = {r['key'] for r in records} | {r['key'] for r in borderline}
        for contract_id, contract in state['contracts'].items():
            mine = [p for r in records if r['list'].startswith(contract_id + '.')
                    for p in (r['watch']['pages'] if r.get('watch') else [r])]
            below = [r for r in borderline if r['list'].startswith(contract_id + '.')]  # on the page too
            result.setdefault('memory', {})[contract_id] = memory.save(contract, mine + below)
            documents = memory.mirror_documents(contract, [r for r in records if r['list'].startswith(contract_id + '.')])
            if documents:
                path = Path(state['dir']) / f'mirror-{contract_id}.json'
                write_json(path, documents)
                result.setdefault('mirror', []).append(str(path))
            if traces.enabled(contract):
                judged = [r for e in state['lists'].values() if e['contract'] == contract_id for r in e['records']
                          if not r.get('watch')]
                result.setdefault('traces', {})[contract_id] = traces.write(contract, state['sources'], run_id, judged, offered)
    state['rendered'] = True
    return result


# Longer than the longest window a stream can have (60 days), so a dated item is out of reach before it is forgotten.
# An item its feed still lists is remembered anew at every Refresh: a feed without dates can hold one for years.
REFRESH_MEMORY_DAYS = 90


def refreshed_path(run_id):
    # A new feed may subscribe to the same articles as an existing one.
    return state_home() / 'feed' / 'refreshed' / (run_id + '.json')


def refreshed_keys(run_id, cutoff):
    path = refreshed_path(run_id)
    if path.is_file():
        return {k: at for k, at in read_json(path).items() if at > cutoff}
    if not (state_home() / 'feed' / 'refreshed.json').is_file():
        return {}
    # Pre-2.20 caches combined all feeds. Recover just this run from its finished refreshes.
    return {record['key']: state['started'] for state in history.run_states(run_id)
            if state.get('refresh') == 'done' and state['started'] > cutoff
            for entry in state['lists'].values() for record in entry['records']}


def refresh(run, now=None, runner=None, opener=None, http=None, connected=None, progress=lambda message: None):
    """A Refresh run for the feed: the run's Python-read lists, inside its budget. With `connected`, all lists of the
    run: it gets the state after those reads and settles the agent's lists (refresh.connect). The items are judged and
    traced, so they can be labelled, and the folder is marked as a completed Refresh, which is how the
    feed counts it. No page is written and nothing is remembered as shown: the next scheduled run
    judges the same items with everything else. Keys an earlier Refresh judged are skipped at the
    source, so a Refresh with nothing new makes no decision call."""
    fixed_time = now
    now = time.time() if now is None else now
    state = new_state(run, now=now, refresh=True, connected=connected is not None)
    skip_refreshed(state)
    collect(state, runner, opener, http, fixed_time, progress)
    if connected is not None:
        connected(state)
    return finish_refresh(state, now, http)


def start_agent(run, now=None):
    """The half of a Refresh that a chat makes: only the lists the agent reads. finish_refresh ends it."""
    contracts = [contract_api.load('contract', c) for c in run['contracts']]
    require(any(adapters.reads_by(adapters.load(t['source'])) == 'agent' for c in contracts
                for t in c['coverage_threads'].values()),
            f'No stream of run {run["id"]} needs an agent: Refresh in the feed reads them all')
    state = new_state(run, now=now, agent=True)
    state['refresh'] = 'agent'
    skip_refreshed(state)
    collect(state, now=now)
    return state


def skip_refreshed(state):
    """What an earlier Refresh judged is not judged again, unless a rule that compares the
    items of one check has changed since. Other changed rules are asked from history (rules_changed.apply)."""
    before = refreshed_keys(state['run']['id'], state['started'] - REFRESH_MEMORY_DAYS * 86400)
    import rules_changed  # noqa: E402  (a sibling module that reads this one)
    again = rules_changed.held_before(state, history.run_states(state['run']['id'])) if before else set()
    state['shown'] = sorted(set(state['shown']) | (set(before) - again))


def finish_refresh(state, now, http=None):
    """Trace the judged items, remember them for the next Refresh and hand the kept ones to the feed."""
    import rules_changed  # noqa: E402
    import same_event  # noqa: E402
    feed_view = contract_api.path_for('view', state['run']['id'] + '-feed')
    view = (contract_api.load('view', state['run']['id'] + '-feed')
            if state['view'].get('target') != 'server' and feed_view.is_file() else state['view'])
    rules_changed.apply(state, view, http, now)
    folded = same_event.apply(state, view, http, now)
    run_id = Path(state['dir']).name
    kept = kept_records(state)
    result = {'dir': state['dir'], 'kept': len(kept) - folded, 'folded': folded, 'lists': summary(state)['lists'],
              'charged_usd': round(state['charged_micro'] / 1_000_000, 6), 'notices': state['notices'],
              'left_feed': state.get('left_feed', []), 'came': [rules_changed.named(r) for r in kept if not r.get('same_as')][:60]}
    for contract_id, contract in state['contracts'].items():
        if traces.enabled(contract):
            judged = [r for e in state['lists'].values() if e['contract'] == contract_id for r in e['records']]
            result.setdefault('traces', {})[contract_id] = traces.write(contract, state['sources'], run_id, judged,
                                                                        {r['key'] for r in kept})
    # Read again here: the feed and a chat can each finish a Refresh while the other is still reading.
    before = refreshed_keys(state['run']['id'], now - REFRESH_MEMORY_DAYS * 86400)
    # An item the model left unanswered is not remembered: the next Refresh asks again.
    judged = {r['key']: now for e in state['lists'].values() for r in e['records'] if r.get('held') != 'No answer'}
    # a watch is remembered by the pages it showed, as in memory: the same news is not new twice
    watched = {page['key']: now for e in state['lists'].values() for r in e['records']
               if r['kept'] and r.get('watch') for page in r['watch']['pages']}
    listed = {key: now for key in state.pop('listed', []) if key in before}
    write_json(refreshed_path(state['run']['id']), {**before, **listed, **judged, **watched})
    state['agent_only'] = state.get('refresh') == 'agent'
    state['refresh'] = 'done'
    save(state)
    return result


def read_input(value):
    return json.load(sys.stdin) if value == '-' else read_json(value)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['start', 'tasks', 'ingest', 'kept', 'render', 'published', 'refresh'])
    parser.add_argument('--run', help='start, refresh: an installed run id')
    parser.add_argument('--contract', action='append', default=[], help='start: a contract id (repeatable)')
    parser.add_argument('--view', help='start: a view id, with --contract')
    parser.add_argument('--view-file', help='start --test: preview a view file before it is installed')
    parser.add_argument('--test', action='store_true', help='start: preview without memory')
    parser.add_argument('--agent', action='store_true', help='start --run: only the lists the agent reads, as a Refresh')
    parser.add_argument('--only', help='start --test: one list, as contract.thread.list')
    parser.add_argument('--dir', help='The run folder start printed')
    parser.add_argument('--list', help='ingest: contract.thread.list')
    parser.add_argument('--input', help='ingest: {"via": tool, "items": [...]}; render: {"lines": {key: line}}; - for stdin')
    parser.add_argument('--unavailable', help='ingest: why the list could not be read')
    parser.add_argument('--url', help='published: the Artifact url the view was published to')
    args = parser.parse_args()
    try:
        if args.command == 'published':
            require(args.dir and args.url, '--dir and --url are required')
            result = published(load_state(args.dir)['view']['id'], args.url)
        elif args.command == 'refresh':
            require(args.run, '--run is required')
            result = refresh(contract_api.load('run', args.run))
        elif args.command == 'start':
            run = contract_api.load('run', args.run) if args.run else None
            if args.agent:
                require(run and not (args.test or args.only or args.contract or args.view or args.view_file),
                        '--agent goes with --run alone')
                state = start_agent(run)
            else:
                state = new_state(run, args.contract, args.view, args.test, args.only, view_file=args.view_file)
                if run and not state['test'] and state['view'].get('target') == 'server':
                    skip_refreshed(state)  # the feed holds these already: a check brings what is new
                collect(state)
                state.pop('listed', None)  # only a Refresh remembers what a feed still lists
            save(state)
            result = summary(state)
            if not state['test']:  # labels exported with Tune preferences since the last run
                import labels as labels_api  # noqa: E402  (a sibling module)
                exported = labels_api.collect()
                if exported['files'] or exported['errors']:
                    result['labels'] = exported
        else:
            require(args.dir, '--dir is required')
            document = read_input(args.input) if args.input else None
            with history.locked(args.dir) if args.command in ('ingest', 'render') else nullcontext():
                state = load_state(args.dir)
                if state.get('refresh_handoff'):
                    require(args.command in ('tasks', 'ingest'), 'The feed server finishes this refresh')
                if args.command == 'tasks':
                    skip_expired_tasks(state)
                    result = summary(state)
                elif args.command == 'ingest':
                    require(args.list, '--list is required')
                    ingest(state, args.list, document, args.unavailable)
                    save(state)
                    result = summary(state)
                elif args.command == 'kept':
                    result = {'items': [{'key': r['key'], 'list': r['list'], 'title': r.get('title'), 'url': r.get('url'),
                                         'text': (r.get('text') or '')[:400], 'reason': r['reason']} for r in kept_records(state)]}
                else:
                    lines = document.get('lines') if document else None
                    require(state.get('refresh') != 'done', 'This refresh is finished: start another')
                    if state.get('refresh') == 'agent':
                        settle(state, lines)
                        result = finish_refresh(state, time.time())
                    else:
                        result = render(state, lines)
                        save(state)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
