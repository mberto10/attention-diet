"""Preview a bundled preset or adopt a selection of public feeds."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from itertools import zip_longest
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
from urllib.parse import urlsplit

import adapters
import contract as config
import proposals  # noqa: E402
import view_sync  # noqa: E402
import classify
import ranking
from common import PLUGIN, digest, home, nonempty, read_json, require, state_home, validate_public_https, write_json
import feed_server
import import_feeds
import interface_check
import interface_samples
import interfaces
import keys
import pipeline
import refresh as refresh_api
import themes
import traces
import validation
import views

ROOT = PLUGIN / 'presets'


def catalog():
    return read_json(ROOT / 'catalog.json')


def library():
    """The ready-made classifiers. One counts as calibrated only while it is exactly what was measured."""
    items = validation.validate(read_json(ROOT / 'classifiers.json'), 'classifiers.schema.json')
    for ident, item in items.items():
        measured = item.get('calibration')
        require(not measured or measured['version'] == version(item['classifier'], item['keep']),
                f'Classifier {ident} changed after it was calibrated; measure it again or remove calibration')
    return items


def version(classifier, keep):
    return digest({'classifier': classifier, 'keep': keep})


def pages():
    """The interfaces a full check can write as a local page, beside the live feed."""
    return {ident: entry for ident, entry in interfaces.listing().items() if 'html' in entry['targets']}


def live():
    """The interfaces of the live feed."""
    return {ident: entry for ident, entry in interfaces.listing().items() if 'server' in entry['targets']}


def offers():
    """What setup can propose: presets, their sources, classifiers in plain words, and how the feed can look."""
    return {
        'presets': bundled(),
        'catalog': catalog(),
        'classifiers': {k: {**{f: v[f] for f in ('title', 'reads', 'keeps', 'drops')}, 'calibration': v.get('calibration')}
                        for k, v in library().items()},
        'interfaces': interfaces.listing(),
        'themes': {t['id']: t['name'] for t in themes.library()['items']},
        'filtering_key': bool(classify.api_key(classify.KEY_ENV)),
    }


def bundled():
    result = {}
    for path in sorted(ROOT.glob('*/preset.json')):
        spec = validation.validate(read_json(path), 'preset.schema.json')
        require(spec['id'] == path.parent.name, 'Preset id must match its folder')
        require(set(spec['sources']) <= catalog().keys(), 'Unknown catalog source in ' + spec['id'])
        require(spec.get('classifier') is None or spec['classifier'] in library(), 'Unknown classifier in ' + spec['id'])
        result[spec['id']] = spec
    return result


def connectors(available):
    """Match the tool names the host advertises: the pinned ones, or the same tools under a namespace
    that names the connector (`found` says which). Never invoke a connector."""
    rows = []
    for ident in config.listed('source'):
        access = adapters.load(ident)['access']
        if access['type'] != 'connector':
            continue
        required = [access['tool_namespace'] + '__' + tool for tool in access['tools']]
        found = {}
        for name in available:
            pinned = adapters.connector_tool(access['connector'], required, name)
            if pinned and found.get(pinned) != pinned:  # the pinned name itself wins over another namespace
                found[pinned] = name
        rows.append({'source': ident, 'connector': access['connector'], 'required': required, 'found': found,
                     'missing': [tool for tool in required if tool not in found]})
    return rows


def url_names(entries):
    """{list id: name} of the sites that were given a name, as the feed writes it: Duluth News Tribune=https://..."""
    names = {}
    for raw in entries or ():
        name, sep, url = str(raw).strip().partition('=')
        if sep and url.strip().lower().startswith('https://') and '://' not in name and name != name.lower():
            names[re.sub(r'[^a-z0-9_-]+', '-', name.lower()).strip('-_')[:48]] = name.strip()[:60]
    return names


def parse_public_urls(entries):
    """Validate custom public HTTPS feed URLs (URL or NAME=URL) and return {list id: url}."""
    parsed = {}
    for raw in entries or ():
        require(isinstance(raw, str) and raw.strip(), 'Public feed URL must be a non-empty string')
        item = raw.strip()
        explicit_slug = None
        lower = item.lower()
        if '=' in item and not lower.startswith('https://') and not lower.startswith('http://'):
            explicit_slug, item = item.split('=', 1)
            require(bool(re.fullmatch(r"[^\W_][\w .,:'’&()+-]*", explicit_slug.strip())), f'Invalid name of a site {explicit_slug!r}')
            explicit_slug = re.sub(r'[^a-z0-9_-]+', '-', explicit_slug.strip().lower()).strip('-_')[:48]
            item = item.strip()
            require(bool(re.fullmatch(config.ID_PATTERN, explicit_slug)),
                    f'Invalid feed list id {explicit_slug!r}')
        validate_public_https(item)
        parts = urlsplit(item)
        host = parts.hostname.lower().rstrip('.')
        if explicit_slug:
            slug = explicit_slug
        else:
            host_clean = re.sub(r'^www\.', '', host)
            stem = host_clean.split('.')[0]
            tail = [p for p in parts.path.split('/') if p and p not in ('rss', 'feed', 'atom', 'index.xml', 'feed.xml', 'rss.xml')]
            base = f'{stem}-{tail[-1]}' if tail and stem in ('feeds', 'blog', 'news', 'rss') else stem
            slug = re.sub(r'[^a-z0-9_-]+', '-', base.lower()).strip('-_')[:48] or 'feed'
            if not re.match(r'[a-z0-9]', slug):
                slug = 'feed-' + slug
        require(slug not in parsed, f'Duplicate public feed list id {slug}; use NAME=URL to tell them apart')
        parsed[slug] = item
    return parsed


def draft(spec, preview=False, custom_urls=None, gmail=None, parallel=None, judge=None, connectors=None, imported=None):
    """Expand trusted catalog IDs, optional custom public HTTPS feed URLs, and optional
    approved connector lists: Gmail and Parallel with their own defaults, any other installed source
    through `connectors`. Never invokes a connector.
    imported holds the groups the reader picked from an import: each becomes one stream of its feeds.
    judge turns filtering on: {'classifier': library id or None, 'focus': the reader's words, one phrase or a list
    with one per subject, 'exclude': [...]}."""
    spec = dict(spec)
    sources = catalog()
    custom = parse_public_urls(custom_urls)
    if spec.get('sources'):
        validation.validate(spec, 'preset.schema.json')
        require(set(spec['sources']) <= sources.keys(), 'Unknown source. Run list for available source IDs.')
    else:
        require(custom or gmail or parallel or connectors or imported,
                'Choose at least one catalog source, public feed URL, import or connector.')
        check_spec = {**spec, 'sources': ['github']}
        validation.validate(check_spec, 'preset.schema.json')
    ident = spec['id']
    if spec.get('sources') or custom or imported or preview:
        require(config.load('source', 'feed') == read_json(PLUGIN / 'sources/feed.json'),
                'The public starter needs the bundled feed adapter. A local override is installed.')
    doc = proposals.blank(ident)
    doc.update(note=spec['focus'], feed=spec.get('feed', {}),
               memory={'traces': True, 'directory': str(state_home().resolve() / ident)})
    # A starting rubric for later tuning. No starter list calls a model.
    doc['classifiers']['interesting']['interests'][0]['focus'] = spec['focus']
    lists = {}
    for k in spec.get('sources') or ():
        lists[k] = {'fetch': {'url': sources[k]['url'], 'max': 5}, 'keep': 'every_post'}
    for slug, url in custom.items():
        require(slug not in lists, f'Public feed URL id {slug!r} collides with catalog source; pass slug=URL')
        lists[slug] = {'fetch': {'url': url, 'max': 5}, 'keep': 'every_post'}
    named = {one['fetch']['url'] for one in lists.values()}
    for one in imported or ():
        urls = [f['url'] for f in one['feeds'] if f['url'] not in named]
        if not urls:
            continue  # every feed of it is a source of its own already
        named.update(urls)
        require(one['id'] not in lists, f'Import group {one["id"]!r} has the name of another source; rename that one with slug=URL')
        lists[one['id']] = {'fetch': {'url': urls, 'max': 5, 'window_days': import_feeds.WINDOW_DAYS}, 'keep': 'every_post'}
    if preview:
        lists['sample'] = {'fetch': {'url': 'https://example.invalid/'}, 'keep': 'every_post'}
    threads = {}
    if lists:
        threads['feeds'] = {'source': 'feed', 'lists': lists}
    if gmail:
        account = (gmail.get('account') or '').strip() if isinstance(gmail, dict) else str(gmail).strip()
        local, sep, domain = account.partition('@')
        require(bool(local) and sep == '@' and '@' not in domain and '.' in domain
                and not domain.startswith('.') and not domain.endswith('.')
                and not any(ch.isspace() for ch in account),
                'Gmail connector requires an account email address (for example reader@example.com)')
        raw_query = gmail.get('query') if isinstance(gmail, dict) else None
        query = 'in:inbox newer_than:2d' if raw_query is None else (raw_query.strip() if isinstance(raw_query, str) else '')
        require(bool(query), 'Gmail query must be non-empty')
        raw_limit = gmail.get('max') if isinstance(gmail, dict) else None
        limit = 20 if raw_limit is None else raw_limit
        require(type(limit) is int and 1 <= limit <= 50, 'Gmail max must be an integer between 1 and 50')
        threads['email'] = {
            'source': 'gmail',
            'account': account,
            'lists': {'inbox': {'fetch': {'query': query, 'max': limit}, 'keep': 'every_post'}},
        }
    if parallel:
        queries = parallel.get('query') if isinstance(parallel, dict) else list(parallel)
        require(isinstance(queries, list) and 1 <= len(queries) <= 5 and all(isinstance(q, str) and q.strip() for q in queries),
                'Parallel connector requires 1 to 5 non-empty search queries')
        raw_obj = parallel.get('objective') if isinstance(parallel, dict) else None
        objective = spec['focus'] if raw_obj is None else (raw_obj.strip() if isinstance(raw_obj, str) else '')
        require(bool(objective), 'Parallel objective must be non-empty')
        raw_limit = parallel.get('max') if isinstance(parallel, dict) else None
        limit = 10 if raw_limit is None else raw_limit
        require(type(limit) is int and 1 <= limit <= 30, 'Parallel max must be an integer between 1 and 30')
        threads['web'] = {
            'source': 'parallel-web',
            'lists': {'searches': {'fetch': {'query': [q.strip() for q in queries], 'objective': objective, 'max': limit},
                                   'keep': 'every_post'}},
        }
    for one in connectors or ():
        thread, stream = connector_stream(one, spec['focus'])
        require(thread not in threads, f'{thread} is already a source of this feed')
        threads[thread] = stream
    doc['coverage_threads'] = threads
    if judge:
        add_filter(doc, judge)
    return config.check('contract', doc)


def connector_stream(one, focus=''):
    """One stream of any installed source: {'source', 'values', 'account', 'max'}. The adapter says what it can
    fetch and whether it checks an account; nothing here names a service."""
    require(one.get('source') in config.listed('source'), f'No installed source {one.get("source")}. '
            'Run connectors for the ones to choose from, or draft and install an adapter first.')
    source = config.load('source', one['source'])
    values = [v.strip() for v in one.get('values') or () if isinstance(v, str) and v.strip()]
    require(values, f'{source["id"]} needs what to read: --connector {source["id"]} VALUE')
    kind = one.get('kind') or next(iter(source['fetch']))
    require(kind in source['fetch'], f'{source["id"]} reads {", ".join(source["fetch"])}, not {kind}')
    limit = one.get('max') or 10
    require(type(limit) is int and 1 <= limit <= 50, 'A connector stream reads between 1 and 50 items')
    args = [a for a in (source['fetch'][kind].get('args') or {}).values() if isinstance(a, str)]
    whole = '{query}' in args  # the tool takes the values as one argument, a list: one value stays a list of one
    fetch = {kind: values if whole or len(values) > 1 else values[0], 'max': limit}
    if any('{objective}' in a for a in args):
        fetch['objective'] = focus
    if source['access']['type'] == 'agent':
        fetch['window_days'] = 7  # a narrow subject seldom has news of the last two days; memory keeps repeats out
    stream = {'source': source['id'], 'lists': {kind: {'fetch': fetch, 'keep': 'every_post'}}}
    if source['access'].get('account_check'):
        require(nonempty(one.get('account')), f'{source["id"]} checks an account: --account {source["id"]}=ACCOUNT')
        stream['account'] = one['account'].strip()
    return source['id'], stream


def private(coverage):
    """A source of messages to the reader: judged by what needs them, never by the public classifier."""
    return config.load('source', coverage['source'])['content'] == 'private_communication'


def interests_of(focus, taken=()):
    """One interest per subject the reader named, each under a name its own words give it."""
    taken, rows = set(taken), []
    for words in dict.fromkeys(w.strip() for w in ([focus] if isinstance(focus, str) else focus or ()) if w.strip()):
        slug = '-'.join(re.findall(r'[a-z0-9]+', words.lower())[:5])[:48].strip('-') or 'in-your-words'
        ident = next(i for i in [slug, *(f'{slug}-{n}' for n in range(2, 40))] if i not in taken)
        taken.add(ident)
        rows.append({'id': ident, 'focus': words})
    return rows


FILTERED_MAX, FILTERED_DAYS = 20, 30  # a filter needs enough to choose from, and nothing a month old


def add_filter(doc, judge):
    """Judge every stream: mail by needs-me, everything else by one public classifier plus the reader's own words."""
    ready = library()
    threads = doc['coverage_threads']
    used = {}
    mail = {t for t, coverage in threads.items() if private(coverage)}
    if set(threads) - mail:
        name, focus, exclude = judge.get('classifier'), judge.get('focus'), judge.get('exclude') or []
        require(name or focus, 'Filtering needs a classifier or a focus in the reader\'s words')
        require(not name or name in ready, 'Unknown classifier. Run list for the ready-made ones.')
        require(not name or ready[name]['reads'] == 'public_posts', f'{name} judges mail, not public sources')
        if name:
            classifier, keep = ready[name]['classifier'], ready[name]['keep']
            classifier['interests'] += interests_of(focus, [i['id'] for i in classifier['interests']])
        else:
            name, keep = 'interesting', {'threshold': 0.6}
            classifier = doc['classifiers'][name]
            classifier['interests'] = interests_of(focus)
            classifier.pop('exclude', None)  # only what the reader said they are tired of
        if exclude:
            classifier['exclude'] = [*classifier.get('exclude', []), *exclude]
        used[name] = classifier
        for thread, coverage in threads.items():
            if thread not in mail:
                for stream in coverage['lists'].values():
                    stream.update(classify=name, keep=keep)
                    if coverage['source'] == 'feed':
                        stream['fetch']['max'] = FILTERED_MAX
                        stream['fetch'].setdefault('window_days', FILTERED_DAYS)
    if mail:
        used['needs-me'] = ready['needs-me']['classifier']
        for thread in mail:
            for stream in threads[thread]['lists'].values():
                stream.update(classify='needs-me', keep=ready['needs-me']['keep'])
    doc['classifiers'] = used


WORDING = [  # said with the draft, where the reader's words are turned into questions
    'Each --focus and --exclude becomes one yes/no question, shown under classifiers[].asks. Read them as the model will.',
    'A focus names one subject plainly, in two to seven words: "vegetable gardening", "medicine shortages", "running agents '
    'in production". A long sentence, a list joined with "or", or a condition ("that would help me at work") finds almost '
    'nothing, because an item must match all of it. "Interesting things" matches anything.',
    'Keep the reader\'s widest word: "the night sky, especially planets" is "the night sky". A list of its parts loses what lies '
    'between them (a meteor shower). Each separate thing they named under it comes beside the wide word ("low vision" and "audiobooks"), never instead of it.',
    'An exclusion names a kind of item to leave out ("launch announcements without a result"), not a quality ("boring").',
    'A condition the reader set (a place, a model, an age, "not ...") is lost in a short focus. Carry it in an exclusion that '
    'names the misfit in full: "repair guides for a car that is not a Toyota", "rent rules of a single city other than Leeds". '
    'The model sees a headline and the first lines, not what a story fails to do: "crime reports", never "crime reports that do '
    'not explain how". Only what they ruled out: "mostly" and "especially" choose the sites, not an exclusion.',
    'One subject per --focus: repeat it for each. Keep the reader\'s own words where they are concrete; ask them when a word could mean two things.',
    'Add nothing the reader did not name. More interests or exclusions come later, from what the feed shows (tune, explore).',
]


def classifier_review(doc):
    """The classifiers in use, and whether each is still the one that was calibrated."""
    ready, rows = library(), []
    for name, classifier in doc['classifiers'].items():
        keeps = {f'{doc["id"]}.{thread}.{stream}': spec['keep'] for thread, coverage in doc['coverage_threads'].items()
                 for stream, spec in coverage['lists'].items() if spec.get('classify') == name}
        if not keeps:
            continue
        item = ready.get(name)
        unchanged = bool(item) and all(version(classifier, keep) == version(item['classifier'], item['keep'])
                                       for keep in keeps.values())
        content = item['reads'] if item else 'public_posts'
        rows.append({'id': name, 'title': item['title'] if item else 'In your words', 'streams': list(keeps),
                     'model': classifier['model'],
                     # what the decision model is asked about each item, word for word
                     'asks': [q['instructions'] for q in classify.questions(classifier, content) if q['kind'] != 'evidence'],
                     'keeps': [i['focus'] for i in classifier['interests']], 'drops': classifier.get('exclude', []),
                     'ready_made': unchanged, 'calibration': item.get('calibration') if unchanged else None})
    return rows


def review_summary(doc, available_tools=None):
    """Structured pre-read disclosure: proposed sources, account scope, local storage and costs."""
    known_connectors = {r['source']: r for r in connectors(available_tools)} if available_tools is not None else {}
    sources_info, accounts = [], []
    access_types = set()
    uses_model = False
    for thread_id, thread in doc['coverage_threads'].items():
        adapter = config.load('source', thread['source'])
        reads_by = adapters.reads_by(adapter)
        access_types.add(adapter['access']['type'])
        if adapter['access']['type'] == 'connector':
            matched = known_connectors.get(thread['source'])
            accounts.append({
                'thread': thread_id,
                'source': thread['source'],
                'connector': adapter['access']['connector'],
                'account': thread.get('account'),
                'account_actions': adapter['access'].get('account_actions', 'none'),
                'tools_required': [adapter['access']['tool_namespace'] + '__' + t for t in adapter['access']['tools']],
                'available_in_host': (not matched['missing']) if matched is not None else None,
                'lists': {name: {'query': spec['fetch'].get('query'), 'max': adapters.max_items(spec),
                                 **({'objective': spec['fetch']['objective']} if spec['fetch'].get('objective') else {})}
                          for name, spec in thread['lists'].items()},
            })
        for name, spec in thread['lists'].items():
            if spec.get('classify'):
                uses_model = True
            kind, value = adapters.fetch_kind(spec) if 'fetch' in spec else ('pool', spec.get('from'))
            sources_info.append({
                'list': f'{doc["id"]}.{thread_id}.{name}',
                'source': thread['source'],
                'service': adapter['service'],
                'reads_by': reads_by,
                'fetch_kind': kind,
                'target': value,
                'max': adapters.max_items(spec) if 'fetch' in spec else None,
                'keep': spec.get('keep'),
                'account': thread.get('account'),
            })
    has_agent = any(s['reads_by'] == 'agent' for s in sources_info)
    notes = ['Model classification calls OpenRouter inside the run budget.' if uses_model else 'No decision-model calls.']
    if 'exa' in access_types:
        notes.append('Exa searches require EXA_API_KEY and may incur charges.')
    if 'treg' in access_types:
        notes.append('Sign in to treg. Its provider may charge for each request.')
    if 'github' in access_types:
        notes.append('GitHub requires the gh CLI signed in.')
    if has_agent:
        notes.append('The agent reads connected sources during full checks.')
    if access_types & {'feed', 'huggingface'}:
        notes.append('Public feeds use HTTPS without an API key.')
    ident = doc['id']
    return {
        'id': ident,
        'sources': sources_info,
        'accounts': accounts,
        'classifiers': classifier_review(doc),
        **({'wording': WORDING} if uses_model else {}),
        'storage': {
            'contract': str(config.path_for('contract', ident)),
            'views': [str(config.path_for('view', ident)), str(config.path_for('view', ident + '-feed'))],
            'run': str(config.path_for('run', ident)),
            'state': doc['memory']['directory'],
            'traces_enabled': bool(doc['memory'].get('traces')),
        },
        'costs': {
            'model_calls': uses_model,
            'filtering_key': bool(classify.api_key(classify.KEY_ENV)),
            'estimated_usd_per_run': None if uses_model or access_types & {'exa', 'treg'} else 0.0,
            'budget': budget(doc),
            'note': ' '.join(notes),
        },
        'refresh_behavior': {
            'quick_refresh': 'Reads public sources and direct connections. The other streams are read in a chat: ask it to refresh your feed.',
            'full_check': 'Agent run reads both public feeds and connected accounts, reporting unavailable accounts without blocking public feeds.',
            'needs_agent_check': has_agent,
        },
    }


def budget(doc):
    """What one run of a new feed may spend. The clock also runs while an agent reads its streams, so those get longer."""
    agent = any(adapters.reads_by(config.load('source', t['source'])) == 'agent' for t in doc['coverage_threads'].values())
    return {'usd': 0.15, 'minutes': 10 if agent else 2}


def documents(doc, title, preview=False, page=None, reader='feed', labels=None):
    """The two views and the run of a new feed. A check shows its stories in the feed; with `page` it writes that page."""
    ident = doc['id']
    shows, page = ident if page or preview else ident + '-feed', page or 'front-page'
    sections = []
    for thread, coverage in doc['coverage_threads'].items():
        for name in coverage['lists']:
            source = view_sync.catalog_entry(coverage, name)
            label = (labels or {}).get(name) or source.get('name') or view_sync.plain_label(coverage['source'], name)
            section = {'from': f'{ident}.{thread}.{name}', 'label': label}
            # A stream its adapter boxes (a mail inbox) needs the reader only once it is judged; unfiltered, it is just a list.
            boxed = view_sync.source_section(coverage['source'], name) if coverage['lists'][name].get('classify') else {}
            if preview and name == 'sample':
                section.update(label='Needs you', layout='box')
            elif boxed.get('layout'):
                section.update({k: boxed[k] for k in ('label', 'layout') if k in boxed})
            sections.append(section)
    require(page in pages(), 'Unknown page. Choose ' + ', '.join(pages()))
    require(reader in live(), 'Unknown live interface. Choose ' + ', '.join(live()))
    edition = {'schema': 'attention-view/2.0', 'id': ident, 'title': title, 'interface': page, 'sections': sections}
    if pages()[page]['feedback']:
        lead = next((s for s in sections if 'layout' not in s), None)
        edition.update(target='html', feedback={'enabled': True, 'held_per_list': 1},
                       sections=sorted([dict(s, layout='lead') if s is lead else s for s in sections],
                                       key=lambda s: s.get('layout') != 'box'))  # what needs the reader comes first
    timeline = {'schema': 'attention-view/2.0', 'id': ident + '-feed', 'title': title, 'interface': reader,
                'sections': sections, 'target': 'server'}
    run = {'schema': 'attention-run/2.0', 'id': ident, 'view': shows, 'contracts': [ident],
           'budget': budget(doc), 'out': str(state_home().resolve() / 'latest' / (ident + '.html'))}
    for view in (edition, timeline):
        config.check_view_against(config.check('view', view), [doc])
    return [('view', edition), ('view', timeline), ('run', config.check('run', run))]


def install(spec, preview=False, custom_urls=None, gmail=None, parallel=None, judge=None, page=None, reader='feed',
            connectors=None, imported=None):
    doc = draft(spec, preview, custom_urls=custom_urls, gmail=gmail, parallel=parallel, judge=judge, connectors=connectors,
                imported=imported)
    docs = documents(doc, spec['title'], preview=preview, page=page, reader=reader,
                     labels={**{one['id']: one['name'] for one in imported or ()}, **url_names(custom_urls)})
    for kind, body in docs:
        require(not config.path_for(kind, body['id']).exists(), 'Name already in use. Choose another --id.')
    patch = [{'op': 'add', 'path': '/' + k, 'value': doc[k]}
             for k in ('note', 'memory', 'classifiers', 'coverage_threads', 'feed')]
    proposal = proposals.prepare({'reason': 'Create ' + spec['title'], 'patch': patch}, doc['id'], new=True)
    proposals.apply_proposal(proposal['proposal'])
    return finish(docs)


def finish(docs):
    # Also used after an agent applies a reviewed connector-inclusive proposal.
    with config.edit_lock():
        for kind, body in docs:
            path = config.path_for(kind, body['id'])
            require(not path.exists() or interfaces.wired(read_json(path)) == interfaces.wired(body), 'Run or view already installed')
        for kind, body in docs:
            if not config.path_for(kind, body['id']).exists():
                config.install_document(kind, body)
    return docs[-1][1]


NEAR_MISSES = 12
PASSED_OVER = 24  # stories no subject kept, shown with a trial
ENOUGH = 15  # stories a first feed should hold; with fewer it looks broken, and there is nothing to rate


def try_out(spec, custom_urls=None, judge=None, imported=None, refresh=None):
    """What this draft would show today: its public sources read and judged once in a throwaway profile.
    Private and connected sources are left out: nobody has agreed to those yet."""
    require(spec.get('sources') or custom_urls or imported, '--try reads public sites and feeds; this draft has none')
    key = classify.api_key(classify.KEY_ENV)
    with sandbox({classify.KEY_ENV: key} if key else {}):
        run = install(spec, custom_urls=custom_urls, judge=judge, imported=imported)
        done = (refresh or pipeline.refresh)(run)
        state = pipeline.load_state(done['dir'])
        doc, view = config.load('contract', run['id']), config.load('view', run['id'] + '-feed')
        ranked = ranking.order(run['id'], view, state['started'] + 1, {run['id']: doc})['ranked']
    records = [r for entry in state['lists'].values() for r in entry['records']]
    kept_for = {i['id']: 0 for name in {r.get('classifier') for r in records} & set(doc['classifiers'])
                for i in doc['classifiers'][name]['interests']}
    for record in ranked:
        best = (record.get('scores') or {}).get('best_interest')
        if best in kept_for:
            kept_for[best] += 1

    def row(record):
        return {'title': record.get('title') or (record.get('text') or '')[:100], 'from': record['list'].split('.')[2],
                'for': (record.get('scores') or {}).get('best_interest'), 'published': (record.get('published') or '')[:10]}

    def opened(record):  # a headline alone hides which car, which country, whose review
        more = len(record.get('alternatives') or [])
        return {**row(record), 'starts': ' '.join((record.get('text') or '').split())[:200], **({'more_on_this': more} if more else {})}

    caught = {}  # what each exclusion costs: only stories a subject would otherwise have kept
    for record in records:
        if record.get('held') == 'Excluded':
            _, thread, stream = record['list'].split('.')
            rule = doc['coverage_threads'][thread]['lists'][stream]['keep']
            if record['scores']['relevance'] >= rule.get('threshold', rule.get('min', 0)):
                for text in record['scores']['excluded_by']:
                    caught.setdefault(text, []).append(row(record)['title'])
    near = sorted((r for r in records if r.get('held') == 'Weak match'), key=lambda r: -r['scores']['relevance'])[:NEAR_MISSES]
    # The near misses hide what no subject asked about, which scores close to nothing: a few of those from every site.
    seen, by_site = {r['key'] for r in near}, {}
    for record in records:
        if record.get('held') == 'Weak match' and record['key'] not in seen:
            by_site.setdefault(record['list'], []).append(record)
    passed = [r for turn in zip_longest(*by_site.values()) for r in turn if r][:PASSED_OVER]
    empty = [i for i, n in kept_for.items() if not n]
    notes = []
    if len(ranked) < ENOUGH:
        notes.append(f'Only {len(ranked)} stories: too few for a first feed. Add sites that are about these subjects, or name a subject more plainly.')
    if empty:
        notes.append('Nothing for ' + ', '.join(empty) + '. Find sites about it, or word it more broadly; ask the reader before dropping it.')
    return {'stories': len(ranked), 'read': len(records), 'charged_usd': done['charged_usd'], 'per_interest': kept_for,
            'per_source': {k.split('.')[2]: {'read': len(e['records']), 'kept': sum(bool(r['kept']) for r in e['records']),
                                             **({'failed': e.get('reason') or 'could not be read'} if e['status'] in ('unavailable', 'failed') else {})}
                           for k, e in state['lists'].items()},
            'first_ten': [opened(r) for r in ranked[:10]], 'would_show': [row(r) for r in ranked[10:40]], 'just_missed': [row(r) for r in near],
            'passed_over': [{'title': row(r)['title'], 'from': row(r)['from']} for r in passed],
            'left_out': [{**row(r), 'why': r['reason']} for r in records if r.get('held') == 'Excluded'][:8],
            'per_exclusion': {text: {'stories': len(titles), 'such_as': titles[:5]} for text, titles in caught.items()},
            'notes': notes + state['notices']}


@contextmanager
def sandbox(extra=None):
    values = extra or {}
    keys = ('ATTENTION_DIET_HOME', 'ATTENTION_DIET_STATE')
    original = {key: os.getenv(key) for key in (*keys, *values)}
    with tempfile.TemporaryDirectory(prefix='attention-preview-') as base:
        try:
            for key in keys:
                os.environ[key] = str(Path(base) / key)
            os.environ.update(values)
            yield
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


@contextmanager
def throwaway_copy():
    """The reader's own profile, copied: their feed as it is, in which nothing they or an agent tries is kept.
    The key stays out, and so does a mirror of the memory. Interfaces and themes are the real folders, so an edit shows after a reload."""
    from_home, from_state = home(), state_home()
    with sandbox():
        if from_state.is_dir():
            shutil.copytree(from_state, state_home(), ignore=shutil.ignore_patterns('runs-archive'))
        shutil.copytree(from_home, home(), ignore=shutil.ignore_patterns('.env', 'interfaces', 'themes'))
        for name in ('interfaces', 'themes'):
            if (from_home / name).is_dir():
                (home() / name).symlink_to((from_home / name).absolute(), target_is_directory=True)
        # A contract names the folder of its memory and marks by its full path: without this the copy writes to the real one.
        for number, path in enumerate(sorted((home() / 'contracts').glob('*.json'))):
            doc = read_json(path)
            real, own = Path(doc['memory']['directory']).expanduser(), state_home() / 'copied' / str(number)
            if real.is_dir():
                shutil.copytree(real, own)
            write_json(path, {**doc, 'memory': {**{k: v for k, v in doc['memory'].items() if k != 'mirror'}, 'directory': str(own)}})
        yield


def serve_copy(run_id, view_id, interface=None, theme=None, mode=None, launch=False):
    """Serve the reader's own stories from a throwaway copy, in another interface or theme if one is named."""
    view_id = view_id or live_view(run_id)
    design = themes.resolve(theme)[0] if theme else None
    with throwaway_copy():
        if interface:
            interfaces.use(interface, view_id)
        if design:
            themes.preview(design, mode or 'system', (view_id,))
        return feed_server.serve(run_id, view_id, preview='Your own stories', launch=launch, copy=True)


def live_view(run_id):
    view = config.load('run', run_id)['view']
    return view if config.load('view', view).get('target') == 'server' else run_id + '-feed'


def preview(spec, page=None, reader='feed'):
    """Create a finished local run from synthetic items without calling any source. Returns its state."""
    run = install(spec, preview=True, page=page, reader=reader)
    state = pipeline.new_state(run)
    stories = read_json(ROOT / spec['id'] / 'preview.json')
    stories.append({'source': 'sample', 'title': 'Which story should we discuss on Friday?',
                    'text': 'A sample request from your reading group. Try Snooze or Done.'})
    records = []
    for key, entry in state['lists'].items():
        name = entry['list']
        items = [{'identifier': f'preview-{i}', 'author': 'Reading group' if name == 'sample' else 'Sample story',
                  'title': s['title'], 'text': s['text'],
                  'published': datetime.fromtimestamp(state['started'] - 1800 * (i + 1), timezone.utc).isoformat()}
                 for i, s in enumerate(stories) if s['source'] == name]
        require(items, 'Missing preview item for ' + name)
        pipeline.decide(state, key, items)
        entry['status'] = 'done'
        for record in entry['records']:
            record['reason'] = 'Pinned as a request for you.' if name == 'sample' else spec['focus']
            records.append(record)
    traces.write(state['contracts'][run['id']], state['sources'], Path(state['dir']).name, records,
                 {r['key'] for r in records})
    state['refresh'] = 'done'
    pipeline.save(state)
    return state


def show_layout(view_id, file):
    """Show a preview's live view through a layout file; a reload draws it again, with its last edit."""
    view = {k: v for k, v in config.load('view', view_id).items() if k != 'interface'}
    config.install_document('view', {**view, 'template': 'custom', 'template_path': str(file)})


def preview_page(state, theme=None):
    """The page a full check of this preview would write, with the theme as it is now."""
    ident = state['run']['id']
    notices = ['Preview with fictional stories. Marks you make here are not used.']
    try:
        theme and themes.resolve(theme)
    except (ValueError, OSError, RecursionError) as error:  # a half-finished edit: say why the page shows its own look
        notices.append(f'The theme {theme} cannot be shown yet: {error}')
    return views.build(config.load('view', ident), pipeline.kept_records(state), pipeline.held_counts(state), notices,
                       run=Path(state['dir']).name, contracts=state['contracts'])['html']


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='For feed designs, run start.py theme --help. To bring feeds you already follow, run start.py import --help.')
    parser.add_argument('action', choices=['list', 'connectors', 'preview', 'draft', 'adopt', 'refresh', 'finish', 'open'])
    parser.add_argument('name', nargs='?', help='preset, custom, or installed run ID for open/refresh/finish')
    parser.add_argument('--sources', action='extend', nargs='+', help='replace public sources with these catalog IDs')
    parser.add_argument('--url', action='extend', nargs='+', help='add public HTTPS feed URLs (URL or "Site name=URL")')
    parser.add_argument('--import', dest='imported', metavar='ID', help='add the feeds of an import (see start.py import)')
    parser.add_argument('--group', action='extend', nargs='+', help='with --import: only these groups, by id (default: all)')
    parser.add_argument('--gmail', help='add read-only Gmail inbox coverage for this account email')
    parser.add_argument('--gmail-query', default='in:inbox newer_than:2d', help='Gmail search query (default: in:inbox newer_than:2d)')
    parser.add_argument('--gmail-max', type=int, default=20, help='max Gmail threads per check (default: 20)')
    parser.add_argument('--parallel', action='extend', nargs='+', help='add Parallel web search queries (1 to 5)')
    parser.add_argument('--parallel-objective', help='Parallel search objective')
    parser.add_argument('--connector', action='append', nargs='+', metavar=('SOURCE', 'VALUE'),
                        help='add a stream of any installed source: its id, then what to read (a query, an account, a channel)')
    parser.add_argument('--account', action='append', metavar='SOURCE=ACCOUNT',
                        help='the account a --connector source checks every item against')
    parser.add_argument('--connector-max', type=int, help='items per check for --connector streams (default: 10)')
    parser.add_argument('--review', action='store_true', help='draft: include pre-read source, scope, storage and cost summary')
    parser.add_argument('--try', dest='trial', action='store_true',
                        help='draft: read the public sources once and show what this filter would keep. Installs and remembers nothing')
    parser.add_argument('--id', help='install under a different name')
    parser.add_argument('--focus', action='append', help="what deserves attention, in the reader's words: one subject each, repeat it for more")
    parser.add_argument('--filter', action='store_true', help='kept for older commands: a new feed is always filtered (needs OPENROUTER_API_KEY)')
    parser.add_argument('--classifier', help="draft, adopt: a ready-made classifier (default: the preset's own)")
    parser.add_argument('--exclude', action='extend', nargs='+', help='draft, adopt: what the reader is tired of, one phrase each')
    parser.add_argument('--interface', '--page', choices=interfaces.known(), metavar='INTERFACE',
                        help='how to read it: ' + ', '.join(live()) + ' for the live feed (default: feed); ' + ', '.join(pages())
                             + ' to have a full check write that page as well. preview shows the one you name')
    parser.add_argument('--stories', choices=interface_samples.SAMPLES, help='preview of a live interface: show it with this feed instead of the usual one')
    parser.add_argument('--view', help='open an existing feed view (default: RUN-feed)')
    parser.add_argument('--theme', help='preview: try this theme. adopt: use it for the new feed and its page')
    parser.add_argument('--mode', choices=themes.MODES, help='with --theme: light, dark or your system setting (default)')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--no-serve', action='store_true', help='adopt: install and refresh public feeds without starting the HTTP server')
    parser.add_argument('--yes', action='store_true', help='approve the reviewed starter and fetch its public feeds')
    args = parser.parse_args()
    require(not args.view or args.action == 'open', '--view is only for opening an installed run')
    require(not args.theme or args.action in ('preview', 'adopt'), '--theme is for preview and adopt. Use theme use ID --view VIEW for an installed feed.')
    require(not args.mode or args.theme, '--mode goes with --theme')
    require(not args.interface or args.action in ('preview', 'draft', 'adopt', 'finish'),
            '--interface is for preview, draft, adopt and finish. Use interface use ID --view VIEW for an installed feed.')
    require(not args.stories or args.action == 'preview' and args.interface not in pages(), '--stories is for the preview of a live interface')
    page = args.interface if args.interface in pages() else None
    reader = args.interface if args.interface in live() else 'feed'
    require(not args.review or args.action == 'draft', '--review is only for draft')
    require(not args.trial or args.action == 'draft', '--try is only for draft')
    require(not args.no_serve or args.action == 'adopt', '--no-serve is only for adopt')
    require(args.action in ('draft', 'adopt') or not (args.classifier or args.exclude), '--classifier and --exclude are for draft and adopt')
    require(args.imported or not args.group, '--group goes with --import')
    if args.action == 'connectors':
        available = json.load(sys.stdin)
        require(isinstance(available, list) and all(isinstance(t, str) for t in available), 'Supply tool names as a JSON array')
        print(json.dumps(connectors(available), indent=2))
        return
    if args.action == 'list':
        print(json.dumps(offers(), indent=2))
        return
    require(args.name, 'Specify a preset or starter ID')
    if args.action in ('open', 'preview', 'finish', 'refresh'):
        require(not (args.id or args.sources or args.focus or args.url or args.imported or args.gmail or args.parallel or args.connector or args.filter),
                'Customize with draft or adopt')
    if args.action == 'refresh':
        run = config.load('run', args.name)
        result = pipeline.refresh(run, connected=refresh_api.connect)
        for notice in result['notices']:
            print(notice, file=sys.stderr)
        print(json.dumps(result, indent=2))
        return
    if args.action == 'finish':
        doc = config.load('contract', args.name)
        require(traces.enabled(doc), 'Enable memory.traces through a reviewed proposal first')
        print(json.dumps(finish(documents(doc, args.name.replace('-', ' ').title(), page=page, reader=reader))))
        return
    if args.action == 'open':
        return feed_server.serve(args.name, args.view or live_view(args.name), launch=not args.no_browser)
    choices = bundled()
    if args.action == 'preview':
        if args.name not in choices and config.path_for('run', args.name).is_file():
            require(args.interface not in pages() and not args.stories, 'With your own feed, preview shows a live interface and your own stories')
            return serve_copy(args.name, args.view, args.interface, args.theme, args.mode, not args.no_browser)
        require(args.name in choices, 'Choose a bundled preset, or a feed of your own')
        design = themes.resolve(args.theme)[0] if args.theme else None
        # The preview has a config home of its own, so an interface of yours goes in by its file.
        mine = interfaces.layout_of(reader) if interfaces.entry_of(reader)['pages'][0]['template'].startswith('own:') else None
        with sandbox():
            if design:
                themes.preview(design, args.mode or 'system', (args.name, args.name + '-feed'))
            spec = choices[args.name]
            state = preview(spec, page, 'feed' if mine else reader)
            if mine:
                show_layout(args.name + '-feed', mine)
            if args.interface in pages():
                return feed_server.run_server(feed_server.make_page_server(lambda: preview_page(state, args.theme)), launch=not args.no_browser)
            return feed_server.serve(args.name, args.name + '-feed', preview=spec['title'], launch=not args.no_browser,
                                     sample=interface_samples.SAMPLES.get(args.stories))
    if args.name == 'custom':
        require((args.sources or args.url or args.imported or args.gmail or args.parallel or args.connector) and args.focus,
                'Use --sources, --url, --import, --gmail, --parallel or --connector together with --focus for a custom feed')
        spec = dict(schema='attention-preset/1', id='custom', title='My feed', sources=[], suggestions=[])
    else:
        require(args.name in choices, 'Unknown preset')
        spec = dict(choices[args.name])
    for field in ('id', 'sources'):
        if getattr(args, field):
            spec[field] = getattr(args, field)
    if args.focus:
        spec['focus'] = '; '.join(args.focus)
    gmail_spec = {'account': args.gmail, 'query': args.gmail_query, 'max': args.gmail_max} if args.gmail else None
    parallel_spec = {'query': args.parallel, 'objective': args.parallel_objective} if args.parallel else None
    accounts = dict(pair.split('=', 1) for pair in args.account or () if '=' in pair)
    require(len(accounts) == len(args.account or ()), 'Write --account as SOURCE=ACCOUNT')
    streams = [{'source': c[0], 'values': c[1:], 'account': accounts.get(c[0]), 'max': args.connector_max}
               for c in args.connector or ()]
    judge = {'classifier': args.classifier or spec.get('classifier'), 'focus': args.focus,
             'exclude': args.exclude}  # a new feed always has a filter; feeds installed without one keep running
    imported = import_feeds.chosen(args.imported, args.group) if args.imported else None
    if args.action == 'draft':
        doc = draft(spec, custom_urls=args.url, gmail=gmail_spec, parallel=parallel_spec, judge=judge, connectors=streams,
                    imported=imported)
        out = {'contract': doc, 'review': review_summary(doc)} if args.review else doc
        if args.trial:
            keys.require_working()
            tried = try_out(spec, custom_urls=args.url, judge=judge, imported=imported)
            out = {**out, 'trial': tried} if args.review else {'trial': tried}
        print(json.dumps(out, indent=2))
        return
    require(args.yes, 'Review draft first. Adoption stores article text and feedback locally. Use --yes to approve.')
    if args.theme:
        themes.resolve(args.theme)  # an unknown theme stops here, before anything is installed
    draft(spec, custom_urls=args.url, gmail=gmail_spec, parallel=parallel_spec, judge=judge, connectors=streams, imported=imported)
    keys.require_working()  # one tiny call: a feed that cannot filter is not set up
    run = install(spec, custom_urls=args.url, gmail=gmail_spec, parallel=parallel_spec, judge=judge, page=page, reader=reader,
                  connectors=streams, imported=imported)
    if args.theme:
        for view_id in (run['id'], run['id'] + '-feed'):
            themes.select({'id': args.theme, 'mode': args.mode or 'system'}, view_id)
    doc = config.load('contract', run['id'])
    summary_info = review_summary(doc)
    result = pipeline.refresh(run)
    for notice in result['notices']:
        print(notice, file=sys.stderr)
    if args.no_serve:
        print(json.dumps({'run': run['id'], 'refresh': result, 'review': summary_info}, indent=2))
        return
    if summary_info['refresh_behavior']['needs_agent_check']:
        has_public = any(s['reads_by'] == 'python' for s in summary_info['sources'])
        msg = ('Public feeds refreshed. Run a full agent check to read connected accounts.'
               if has_public else 'Run a full agent check to read connected accounts.')
        print(msg, file=sys.stderr)
    feed_server.serve(run['id'], run['id'] + '-feed', launch=not args.no_browser)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.exit(str(error))
