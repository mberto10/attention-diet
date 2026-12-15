"""Preview a bundled preset or adopt a selection of public feeds."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile

import adapters
import contract as config
from common import PLUGIN, read_json, require, state_home
import feed_server
import pipeline
import themes
import traces
import validation

ROOT = PLUGIN / 'presets'


def catalog():
    return read_json(ROOT / 'catalog.json')


def bundled():
    result = {}
    for path in sorted(ROOT.glob('*/preset.json')):
        spec = validation.validate(read_json(path), 'preset.schema.json')
        require(spec['id'] == path.parent.name, 'Preset id must match its folder')
        require(set(spec['sources']) <= catalog().keys(), 'Unknown catalog source in ' + spec['id'])
        result[spec['id']] = spec
    return result


def connectors(available):
    """Match the tool names the host advertises: the pinned ones, or the same tools under a namespace
    that names the connector (`found` says which). Never invoke a connector."""
    rows = []
    for ident in config.listed('source'):
        access = config.load('source', ident)['access']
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


def draft(spec, preview=False):
    """Expand only trusted catalog IDs. Suggestions never grant access to connectors."""
    validation.validate(spec, 'preset.schema.json')
    sources = catalog()
    require(set(spec['sources']) <= sources.keys(), 'Unknown source. Run list for available source IDs.')
    ident = spec['id']
    require(config.load('source', 'feed') == read_json(PLUGIN / 'sources/feed.json'),
            'The public starter needs the bundled feed adapter. A local override is installed.')
    doc = config.blank(ident)
    doc.update(note=spec['focus'], feed=spec.get('feed', {}),
               memory={'traces': True, 'directory': str(state_home().resolve() / ident)})
    # A starting rubric for later tuning. No starter list calls a model.
    doc['classifiers']['interesting']['interests'][0]['focus'] = spec['focus']
    lists = {k: {'fetch': {'url': sources[k]['url'], 'max': 5}, 'keep': 'every_post'} for k in spec['sources']}
    if preview:
        lists['sample'] = {'fetch': {'url': 'https://example.invalid/'}, 'keep': 'every_post'}
    doc['coverage_threads'] = {'feeds': {'source': 'feed', 'lists': lists}}
    return config.check('contract', doc)


def documents(doc, title, preview=False):
    ident = doc['id']
    sources = catalog()
    sections = []
    for thread, coverage in doc['coverage_threads'].items():
        for name in coverage['lists']:
            source = sources.get(name, {}) if coverage['source'] == 'feed' else {}
            label = source.get('name', name.replace('-', ' ').title())
            section = {'from': f'{ident}.{thread}.{name}', 'label': label}
            if (preview and name == 'sample') or (coverage['source'] == 'gmail' and name == 'inbox'):
                section.update(label='Needs you', layout='box')
            sections.append(section)
    edition = {'schema': 'attention-view/2.0', 'id': ident, 'title': title,
               'template': 'front-page', 'sections': sections}
    timeline = dict(edition, id=ident + '-feed', template='custom', template_path='plugin:feed', target='server')
    run = {'schema': 'attention-run/2.0', 'id': ident, 'view': ident, 'contracts': [ident],
           'budget': {'usd': 0.15, 'minutes': 2}, 'out': str(state_home().resolve() / 'latest' / (ident + '.html'))}
    for view in (edition, timeline):
        config.check_view_against(config.check('view', view), [doc])
    return [('view', edition), ('view', timeline), ('run', config.check('run', run))]


def install(spec, preview=False):
    doc = draft(spec, preview)
    docs = documents(doc, spec['title'], preview=preview)
    for kind, body in docs:
        require(not config.path_for(kind, body['id']).exists(), 'Name already in use. Choose another --id.')
    patch = [{'op': 'add', 'path': '/' + k, 'value': doc[k]}
             for k in ('note', 'memory', 'classifiers', 'coverage_threads', 'feed')]
    proposal = config.prepare({'reason': 'Create ' + spec['title'], 'patch': patch}, doc['id'], new=True)
    config.apply_proposal(proposal['proposal'])
    return finish(docs)


def finish(docs):
    # Also used after an agent applies a reviewed connector-inclusive proposal.
    with config.edit_lock():
        for kind, body in docs:
            path = config.path_for(kind, body['id'])
            require(not path.exists() or read_json(path) == body, 'Run or view already installed')
        for kind, body in docs:
            if not config.path_for(kind, body['id']).exists():
                config.install_document(kind, body)
    return docs[-1][1]


@contextmanager
def sandbox():
    keys = ('ATTENTION_DIET_HOME', 'ATTENTION_DIET_STATE')
    original = {key: os.getenv(key) for key in keys}
    with tempfile.TemporaryDirectory(prefix='attention-preview-') as base:
        try:
            for key in keys:
                os.environ[key] = str(Path(base) / key)
            yield
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


def preview(spec):
    """Create a finished local run from synthetic items without calling any source."""
    run = install(spec, preview=True)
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


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog='For feed designs, run start.py theme --help.')
    parser.add_argument('action', choices=['list', 'connectors', 'preview', 'draft', 'adopt', 'refresh', 'finish', 'open'])
    parser.add_argument('name', nargs='?', help='preset, custom, or installed starter ID for open')
    parser.add_argument('--sources', nargs='+', help='replace public sources with these catalog IDs')
    parser.add_argument('--id', help='install under a different name')
    parser.add_argument('--focus')
    parser.add_argument('--view', help='open an existing feed view (default: RUN-feed)')
    parser.add_argument('--theme', help='try a theme ID on a fictional preview')
    parser.add_argument('--no-browser', action='store_true')
    parser.add_argument('--yes', action='store_true', help='approve the reviewed starter and fetch its public feeds')
    args = parser.parse_args()
    require(not args.view or args.action == 'open', '--view is only for opening an installed run')
    require(not args.theme or args.action == 'preview', '--theme is for previews. Use theme use ID to change your default.')
    if args.action == 'connectors':
        available = json.load(sys.stdin)
        require(isinstance(available, list) and all(isinstance(t, str) for t in available), 'Supply tool names as a JSON array')
        print(json.dumps(connectors(available), indent=2))
        return
    if args.action == 'list':
        print(json.dumps({'presets': bundled(), 'catalog': catalog()}, indent=2))
        return
    require(args.name, 'Specify a preset or starter ID')
    if args.action in ('open', 'preview', 'finish', 'refresh'):
        require(not (args.id or args.sources or args.focus), 'Customize with draft or adopt')
    if args.action == 'refresh':
        run = config.load('run', args.name)
        result = pipeline.refresh(run)
        for notice in result['notices']:
            print(notice, file=sys.stderr)
        print(json.dumps(result, indent=2))
        return
    if args.action == 'finish':
        doc = config.load('contract', args.name)
        require(traces.enabled(doc), 'Enable memory.traces through a reviewed proposal first')
        print(json.dumps(finish(documents(doc, args.name.replace('-', ' ').title()))))
        return
    if args.action == 'open':
        view_id = args.view
        if not view_id:
            run = config.load('run', args.name)
            run_view = config.load('view', run['view'])
            view_id = run['view'] if run_view.get('target') == 'server' else args.name + '-feed'
        return feed_server.serve(args.name, view_id, launch=not args.no_browser)
    choices = bundled()
    if args.action == 'preview':
        require(args.name in choices, 'Choose a bundled preset')
        design = themes.resolve(args.theme)[0] if args.theme else None
        with sandbox():
            if design:
                themes.preview(design)
            spec = choices[args.name]
            preview(spec)
            return feed_server.serve(args.name, args.name + '-feed', preview=spec['title'], launch=not args.no_browser)
    if args.name == 'custom':
        require(args.sources and args.focus, 'Use --sources and --focus for a custom feed')
        spec = dict(schema='attention-preset/1', id='custom', title='My feed', suggestions=[])
    else:
        require(args.name in choices, 'Unknown preset')
        spec = choices[args.name]
    for field in ('id', 'sources', 'focus'):
        if getattr(args, field):
            spec[field] = getattr(args, field)
    if args.action == 'draft':
        print(json.dumps(draft(spec), indent=2))
        return
    require(args.yes, 'Review draft first. Adoption stores article text and feedback locally. Use --yes to approve.')
    run = install(spec)
    result = pipeline.refresh(run)
    for notice in result['notices']:
        print(notice, file=sys.stderr)
    feed_server.serve(run['id'], run['id'] + '-feed', launch=not args.no_browser)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as error:
        sys.exit(str(error))
