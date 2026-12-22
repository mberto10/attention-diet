"""The feed's stream editor: one stream as the fields a reader can change, what a change would have shown of the
recent items, and the change saved as a new revision of the contract.

A preview replays the stored traces: sort rules and the keep rule cost nothing, new wording asks the decision
model again and only when the reader says so. Saving goes through proposals.py like every other contract change,
so it has a revision, a line in the changelog and an undo. The section name lives in the view and is saved there.
"""
import copy
import itertools
from pathlib import Path
import re
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
import calibrate  # noqa: E402
import classify  # noqa: E402
from common import digest, nonempty, require  # noqa: E402
import contract as contract_api  # noqa: E402
import contract_view  # noqa: E402
import proposals  # noqa: E402
import sorting  # noqa: E402
import traces  # noqa: E402

RECENT = 100  # items a preview replays: whole runs, newest first
FIELDS = {'subject': 'title', 'text': 'text', 'from': 'sender', 'url': 'link'}  # a sort rule's field, as the page names it
EDIT = {'list', 'base', 'name', 'reads', 'rules', 'looks', 'leaves', 'scope', 'keep'}
STATES = {'Below the cut of its list': 'over', 'Excluded': 'out', 'Sorted out': 'hidden', 'No answer': 'none'}


def spec_of(contract, key):
    ident, thread, name = key.split('.')
    lists = (contract['coverage_threads'].get(thread) or {}).get('lists') or {}
    require(ident == contract['id'] and name in lists, f'No stream {key} in {contract["id"]}')
    return lists[name]


def section_of(view, key):
    """The section that shows this stream alone; one that shows a whole source has a name of its own."""
    return next((s for s in view['sections'] if s['from'] == key), None)


def reads_of(spec):
    """What a stream reads: a list of values, one text, or only words where the page cannot change it."""
    if 'fetch' in spec and 'watch' not in spec:
        kind, value = adapters.fetch_kind(spec)
        values = adapters.as_list(value)
        if kind == 'intent' and isinstance(value, str):
            return {'kind': kind, 'text': value}
        if kind != 'following_of' and values and all(nonempty(v) for v in values):
            return {'kind': kind, 'values': values}
    return {'kind': None, 'says': contract_view.fetch_words(spec)}


def rule_label(rule):
    pairs = [(field, word) for field, words in rule['match'].items() for word in words]
    return f'“{pairs[0][1]}” in the {FIELDS[pairs[0][0]]}' if len(pairs) == 1 else rule['name'].replace('-', ' ').replace('_', ' ')


def fields(contract, view, key):
    """One stream as the page's form."""
    spec = spec_of(contract, key)
    require('keep' in spec, 'A watch stream is changed by your agent')
    _, thread, name = key.split('.')
    section = section_of(view, key)
    used = {rule for other in contract['coverage_threads'][thread]['lists'].values() if name in other.get('from', [])
            for rule in other.get('by', [])}
    out = {'name': section['label'] if section else None, 'reads': reads_of(spec),
           'rules': [{'name': r['name'], 'then': r['then'], 'label': rule_label(r), 'says': contract_view.sort_words(r),
                      'used': r['name'] in used} for r in spec.get('sort', [])],
           'looks': None, 'leaves': None, 'shared': [], 'keep': None}
    if spec.get('classify'):
        classifier = contract['classifiers'][spec['classify']]
        out['looks'] = [dict(i) for i in classifier['interests']]
        out['leaves'] = list(classifier.get('exclude') or [])
        for t, other in contract['coverage_threads'].items():
            for n, row in other['lists'].items():
                if row.get('classify') == spec['classify'] and (t, n) != (thread, name):
                    shown = section_of(view, f'{contract["id"]}.{t}.{n}')
                    out['shared'].append(shown['label'] if shown else n.replace('-', ' '))
    rule = spec['keep']
    if isinstance(rule, dict):
        out['keep'] = {'least': rule.get('threshold', rule.get('min', 0)), 'most': rule.get('top'),
                       'share': round(rule['top_share'] * 100) if 'top_share' in rule else None,
                       'by': rule.get('rank_by', 'relevance')}
    return out


def slug(text, taken, fallback):
    base = re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')[:40].strip('-') or fallback
    return next(name for name in itertools.chain([base], (f'{base}-{n}' for n in itertools.count(2))) if name not in taken)


def cleaned(values, what, least=0):
    require(isinstance(values, list) and all(isinstance(v, str) for v in values), f'{what}: a list of texts')
    out = list(dict.fromkeys(v.strip() for v in values if v.strip()))
    require(len(out) >= least, f'{what}: at least one is needed')
    return out


def normalized(kind, value):
    """A value as people type it, as the contract writes it."""
    if kind == 'url' and '://' not in value:
        return 'https://' + value
    if kind == 'subreddits' and not value.startswith('r/'):
        return 'r/' + value.strip('/').removeprefix('r/')
    return value


def keep_rule(old, wanted):
    """The keep rule for {least, most, share, by}; what the page does not show, such as an evidence floor, stays."""
    require(isinstance(wanted, dict) and set(wanted) <= {'least', 'most', 'share', 'by'}, 'keep takes least, most, share and by')
    least, most, share, by = (wanted.get(k) for k in ('least', 'most', 'share', 'by'))
    require(type(least) in (int, float) and 0 <= least <= 1, 'The lowest match is a number from 0 to 1')
    require(most is None or type(most) is int and 1 <= most <= 100, 'Up to: a whole number from 1 to 100')
    require(share is None or type(share) in (int, float) and 1 <= share <= 100, 'The best: a share from 1 to 100%')
    require(by in (None, 'relevance', 'upvotes'), 'The order is relevance or upvotes')
    rule = {'top_share': share / 100} if share is not None else {'top': most} if most is not None else {'threshold': least}
    if 'threshold' not in rule:
        if least or 'min' in old:
            rule['min'] = least
        if by == 'upvotes' or 'rank_by' in old:
            rule['rank_by'] = by or 'relevance'
    if old.get('min_evidence') is not None:
        rule['min_evidence'] = old['min_evidence']
    return rule


def changed(contract, view, edit):
    """The contract with one stream's form applied. Only what differs from the installed form is touched."""
    require(isinstance(edit, dict) and isinstance(edit.get('list'), str) and set(edit) <= EDIT, 'Not a change this page makes')
    key = edit['list']
    now, document = fields(contract, view, key), copy.deepcopy(contract)
    spec = spec_of(document, key)
    if 'reads' in edit and now['reads']['kind'] == 'intent':
        require(nonempty(edit['reads']), 'Say what to search for')
        spec['fetch']['intent'] = edit['reads'].strip()
    elif 'reads' in edit and now['reads']['kind']:
        kind, was = now['reads']['kind'], now['reads']['values']
        values = [v if v in was else normalized(kind, v) for v in cleaned(edit['reads'], 'Reads', 1)]
        if values != was:
            spec['fetch'][kind] = values if len(values) > 1 or isinstance(spec['fetch'][kind], list) else values[0]
    if 'rules' in edit:
        wanted = edit['rules']
        require(isinstance(wanted, dict) and set(wanted) <= {'remove', 'add'}, 'rules takes remove and add')
        gone = cleaned(wanted.get('remove', []), 'Rules to remove')
        held = [r['label'] for r in now['rules'] if r['used'] and r['name'] in gone]
        require(not held, f'Another stream reads what this rule sorts out: {", ".join(held)}. Ask your agent to change it')
        rules = [r for r in spec.get('sort', []) if r['name'] not in gone]
        fresh = []
        for row in wanted.get('add', []):
            require(isinstance(row, dict) and row.get('field') in FIELDS and nonempty(row.get('word')) and row.get('then') in ('keep', 'drop'),
                    'A rule needs a field, a word, and whether it shows or hides')
            name = slug(f'{"show" if row["then"] == "keep" else "hide"} {row["word"]}', {r['name'] for r in rules + fresh}, 'rule')
            fresh.append({'name': name, 'match': {row['field']: [row['word'].strip()]}, 'then': row['then']})
        rules = fresh + rules  # the first rule that fits decides, and what the reader just said counts most
        spec.pop('sort', None)
        if rules:
            spec['sort'] = rules
    if now['looks'] is not None and ('looks' in edit or 'leaves' in edit):
        classifier = document['classifiers'][spec['classify']]
        looks = [dict(i, focus=i['focus'].strip()) for i in edit.get('looks', now['looks']) if nonempty(i.get('focus'))]
        require(looks, 'Looks for: at least one is needed')
        leaves = cleaned(edit.get('leaves', now['leaves']), 'Leaves out')
        known, interests = {i['id'] for i in now['looks']}, []
        for row in looks:
            taken = known | {i['id'] for i in interests}
            interests.append({'id': row['id'] if row.get('id') in known else slug(row['focus'], taken, 'interest'), 'focus': row['focus']})
        if interests != now['looks'] or leaves != now['leaves']:
            require(edit.get('scope', 'here') in ('here', 'all'), 'scope is here or all')
            classifier = {**classifier, 'interests': interests}
            classifier.pop('exclude', None)
            if leaves:
                classifier['exclude'] = leaves
            if now['shared'] and edit.get('scope', 'here') == 'here':
                spec['classify'] = slug(f'{spec["classify"]}-{key.split(".")[2]}', document['classifiers'], 'classifier')
            document['classifiers'][spec['classify']] = classifier
    if 'keep' in edit and now['keep'] and edit['keep'] != now['keep']:
        spec['keep'] = keep_rule(spec['keep'], edit['keep'])
    return contract_api.check('contract', document)


def quoted(values):
    return ', '.join(f'“{v}”' for v in values)


def in_words(before, after, shared, scope):
    """The change as lines a reader checks before saving."""
    lines = []
    if after['name'] != before['name']:
        lines.append(f'Name: {before["name"]} → {after["name"]}')
    was, now = before['reads'], after['reads']
    if was.get('text') != now.get('text'):
        lines.append(f'Searches for: {now["text"]}')
    for word, a, b in (('Also reads', now, was), ('No longer reads', was, now)):
        values = [v for v in a.get('values', []) if v not in b.get('values', [])]
        if values:
            lines.append(f'{word}: {", ".join(map(str, values))}')
    for word, a, b in (('', after, before), ('No longer: ', before, after)):
        for rule in a['rules']:
            if rule['name'] not in {r['name'] for r in b['rules']}:
                verb = 'always shows' if rule['then'] == 'keep' else 'always hides'
                lines.append(f'{word}{verb if word else verb.capitalize()} {rule["label"]}')
    wording = False
    for field, word in (('looks', 'Looks for'), ('leaves', 'Leaves out')):
        a, b = ([i['focus'] if isinstance(i, dict) else i for i in form[field] or []] for form in (after, before))
        new, old = [v for v in a if v not in b], [v for v in b if v not in a]
        wording = wording or a != b
        if new:
            lines.append(f'{word}: {quoted(new)}')
        if old:
            lines.append(f'{word}, no longer: {quoted(old)}')
    if wording and shared and scope == 'all':
        lines.append(f'The new wording also changes {" and ".join(shared)}')
    a, b = after['keep'] or {}, before['keep'] or {}
    if a.get('least') != b.get('least'):
        lines.append(f'Lowest match: {b["least"]:g} → {a["least"]:g}')
    for field, unit in (('most', ''), ('share', '%')):
        if a.get(field) != b.get(field):
            said = [f'{v:g}{unit}' if v is not None else 'no limit' for v in (b[field], a[field])]
            lines.append(f'Up to: {said[0]} → {said[1]} per check')
    if a.get('by') != b.get('by'):
        lines.append('Order: ' + ('most upvotes first' if a['by'] == 'upvotes' else 'best match first'))
    return lines


def recent_rows(contract, key):
    """The stream's traced items of its latest runs, whole runs only, oldest first."""
    rows = [r for r in traces.load(contract, key) if r.get('held') != 'Shown before']
    chosen = []
    for run in sorted({r['run'] for r in rows}, reverse=True):
        group = [r for r in rows if r['run'] == run]
        if chosen and len(chosen) + len(group) > RECENT:
            break
        chosen = group + chosen
    return chosen


def replay(spec, rows, scored):
    """What a stream's rules decide about each row, run by run, as a real run would."""
    out = sorting.apply(spec.get('sort'), rows)
    for _, group in itertools.groupby([i for i, d in enumerate(out) if d is None], key=lambda i: rows[i]['run']):
        group = list(group)
        for i, decision in zip(group, classify.keep(spec['keep'], [(rows[i], scored[i]) for i in group])):
            out[i] = decision
    return out


class Editor:
    """The editor of one feed. Keeps in memory what the model said about new wording, so nothing is asked twice."""

    def __init__(self, feed, http=None):
        self.feed = feed
        self.http = http
        self.answers = {}  # (the questions and the model, item) -> scores
        self.asking = threading.Lock()
        self.saving = threading.Lock()
        self.recent = {}  # stream -> (the trace file as it was, its recent rows): a slider asks many times

    def _open(self, row):
        require(isinstance(row, dict) and isinstance(row.get('list'), str) and row['list'].count('.') == 2, 'Name a stream')
        ident = row['list'].split('.')[0]
        require(ident in self.feed.run['contracts'], 'The stream is not in this feed')
        return contract_api.load('contract', ident), self.feed._current_view()

    def _rows(self, contract, key):
        path = traces.folder(contract) / 'traces.jsonl'
        stamp = (path.stat().st_mtime_ns, path.stat().st_size) if path.is_file() else None
        if key not in self.recent or self.recent[key][0] != stamp:
            self.recent[key] = (stamp, recent_rows(contract, key))
        return self.recent[key][1]

    @staticmethod
    def _base(contract, view, key):
        return digest({'contract': digest(contract), 'section': section_of(view, key)})

    def _asked(self, contract, key):
        """What identifies a stream's questions, and the classifier that asks them."""
        classifier = contract['classifiers'].get(spec_of(contract, key).get('classify'))
        content = calibrate.current_content(contract, key)
        return digest({'model': classifier['model'], 'asked': classify.questions(classifier, content)}) if classifier else None, classifier, content

    def _scores(self, contract, key, rows, versions):
        """Each row's scores, and which of them answer another wording than this contract's."""
        ident, classifier, content = self._asked(contract, key)
        if not classifier:
            return [None] * len(rows), set()
        asked, at = classify.questions(classifier, content), classifier.get('exclude_at', classify.EXCLUDE_AT)
        out, old = [], set()  # old: items whose answers are to another wording
        for row in rows:
            if (ident, row['key']) in self.answers:
                out.append(self.answers[ident, row['key']])
                continue
            out.append(calibrate.rescore(row, versions, at))
            snapshot = versions.get(row.get('classifier_version') or '')
            if not snapshot or classify.questions(snapshot['classifier'], snapshot['content']) != asked:
                old.add(row['key'])
        return out, old

    def _name(self, view, edit):
        """The section with the name the form gives it, or None when the name stays."""
        section = section_of(view, edit['list'])
        if 'name' not in edit or not section or edit['name'] == section['label']:
            return None
        require(nonempty(edit['name']) and len(edit['name'].strip()) <= 60, 'The name has 1 to 60 characters')
        return {**section, 'label': edit['name'].strip()}

    def _after(self, contract, view, edit):
        """The changed contract, the changed view and the change in words."""
        key = edit['list']
        document, section = changed(contract, view, edit), self._name(view, edit)
        renamed = {**view, 'sections': [section if section and s['from'] == key else s for s in view['sections']]}
        before = fields(contract, view, key)
        return document, renamed, in_words(before, fields(document, renamed, key), before['shared'], edit.get('scope', 'here'))

    def open(self, row):
        """The form of one stream with its recent items."""
        return self.preview({'list': row.get('list')} if isinstance(row, dict) else row)

    def preview(self, edit):
        """The form as installed, and what the change would have shown of the recent items. Changes nothing."""
        contract, view = self._open(edit)
        key = edit['list']
        document, _, lines = self._after(contract, view, edit)
        rows, versions = self._rows(contract, key), traces.classifier_versions(contract)
        scored, old = self._scores(document, key, rows, versions)
        before = replay(spec_of(contract, key), rows, self._scores(contract, key, rows, versions)[0])
        after = replay(spec_of(document, key), rows, scored)
        titles = {r['key']: (r.get('title') or r.get('text') or r['key'])[:140] for r in rows}
        was, now = ({r['key']: titles[r['key']] for r, d in zip(rows, decided) if d['kept']} for decided in (before, after))
        items = [{'title': titles[r['key']], 'score': s['relevance'] if s else None, 'upvotes': classify.upvotes(r),
                  'state': 'shown' if d['kept'] else STATES.get(d.get('held'), 'low'), 'reason': d['reason']}
                 for r, s, d in zip(rows, scored, after)]
        return {'list': key, 'base': self._base(contract, view, key), 'revision': contract['revision'],
                'fields': fields(contract, view, key), 'changes': lines, 'items': items, 'checks': len({r['run'] for r in rows}),
                'shown': len(now), 'was': len(was), 'added': [t for k, t in now.items() if k not in was],
                'gone': [t for k, t in was.items() if k not in now],
                'old_scores': len(old & {r['key'] for r, d in zip(rows, after) if not d.get('sorted')}), 'different': len(titles)}

    def score(self, edit):
        """Ask the decision model about the recent items with the form's wording, then preview it."""
        require(not self.feed.preview, 'This is a preview: no model is asked')
        contract, view = self._open(edit)
        key = edit['list']
        document = changed(contract, view, edit)
        ident, classifier, content = self._asked(document, key)
        require(classifier, 'This stream has no filter to ask')
        recent = self._rows(contract, key)
        old = self._scores(document, key, recent, traces.classifier_versions(contract))[1]
        sorted_now = sorting.apply(spec_of(document, key).get('sort'), recent)
        rows = {r['key']: r for r, d in zip(recent, sorted_now) if d is None and r['key'] in old}
        entries = [{'identifier': r.get('identifier') or r['key'], **{f: r.get(f) for f in ('url', 'title', 'author', 'published', 'text', 'engagement')}}
                   for r in rows.values()]
        require(self.asking.acquire(blocking=False), 'Items are being scored already')
        try:
            judged, charged, errors = classify.judge(classifier, content, entries, self.http)
        finally:
            self.asking.release()
        answered = {(ident, k): s for k, (_, s) in zip(rows, judged) if s is not None}
        require(answered or not entries, errors[0] if errors else 'The model gave no answer')
        self.answers.update(answered)
        return {**self.preview(edit), 'cost_usd': round(charged / 1_000_000, 6), 'unanswered': len(entries) - len(answered)}

    def save(self, edit):
        """Install the change: the contract as a new revision, the name in the view."""
        require(not self.feed.preview, 'This is a preview: nothing is saved')
        with self.saving:
            contract, view = self._open(edit)
            key = edit['list']
            require(edit.get('base') == self._base(contract, view, key), 'This stream changed since you opened it. Open it again')
            document, renamed, lines = self._after(contract, view, edit)
            require(lines, 'Nothing to save')
            reason = 'Edited in the feed: ' + '; '.join(lines)[:1500]
            undo = {'list': key}
            if renamed != view:
                contract_api.check('view', renamed)
                undo['name'] = {'from': section_of(view, key)['label'], 'to': section_of(renamed, key)['label']}
            patch = proposals.patch_from_diff(contract, document)
            if patch:
                self._apply(proposals.prepare({'reason': reason, 'patch': patch}, contract['id'], expected_digest=digest(contract)))
                undo['revision'] = contract['revision'] + 1
            if renamed != view:
                self._install_view(view, renamed, reason)
        return {**self.open(edit), 'saved': lines, 'undo': undo}

    def undo(self, row):
        """Take back one save of this page: its revision, and its name unless it was changed again."""
        require(not self.feed.preview, 'This is a preview: nothing is saved')
        with self.saving:
            contract, view = self._open(row)
            key, name = row['list'], row.get('name')
            if row.get('revision') is not None:
                self._apply(proposals.prepare_undo(contract['id'], row['revision'], digest(contract), 'Undone in the feed'))
            section = section_of(view, key)
            if name and section and section['label'] == name.get('to'):
                back = {**view, 'sections': [{**s, 'label': name.get('from')} if s is section else s for s in view['sections']]}
                self._install_view(view, contract_api.check('view', back), 'Undone in the feed')
        return self.open(row)

    @staticmethod
    def _apply(proposal):
        try:
            proposals.apply_proposal(proposal['proposal'])
        except Exception:
            if proposals.proposal_path(proposal['proposal']).exists():
                proposals.discard_proposal(proposal['proposal'])
            raise

    @staticmethod
    def _install_view(old, new, reason):
        with contract_api.edit_lock():
            require(digest(contract_api.load('view', old['id'])) == digest(old), 'The view changed meanwhile. Open the stream again')
            result = contract_api.install_document('view', new)
            contract_api.log_change('view', new['id'], None, reason, result['changes'])
