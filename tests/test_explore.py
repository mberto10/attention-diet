"""Explore: angles are tried as a test run, wait side by side, and change the contract only when the reader adds one."""
import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from helpers import NOW, common, contract_api, pipeline
import explore
import feed_server
import ranking
from test_feedback import FEEDBACK_VIEW, TEXTS, FeedbackRun

FEED_VIEW = {'schema': 'attention-view/2.0', 'id': 'feed', 'title': 'Feed', 'template': 'custom', 'template_path': 'plugin:feed',
             'target': 'server', 'sections': [{'from': 'xonly.x.search', 'label': 'Search'}]}
RUN = {'schema': 'attention-run/2.0', 'id': 'daily', 'contracts': ['xonly'], 'view': 'feed', 'budget': {'usd': 1.0, 'minutes': 10}}
NEW_LIST = {'fetch': {'query': 'agents evals', 'max': 30}, 'classify': 'agent-builders', 'keep': {'top': 1}}
ADD = {'title': 'Agent evals in practice', 'why': 'You marked eval posts as good and no list searches for them.',
       'kind': 'add', 'contract': 'xonly', 'list': 'xonly.x.evals', 'section': 'Evals',
       'patch': [{'op': 'add', 'path': '/coverage_threads/x/lists/evals', 'value': NEW_LIST}],
       'facts': {'source': 'X search', 'per_week': 3, 'cost_week_usd': 0.02, 'trial_kept': 1, 'trial_judged': 6},
       'samples': [{'title': 'agent memory paper with numbers', 'url': 'https://x.com/a0/status/1'}]}
TIGHTEN = {'title': 'Fewer search posts', 'why': 'You marked most of them as not for you.', 'kind': 'change',
           'contract': 'xonly', 'list': 'xonly.x.search',
           'patch': [{'op': 'replace', 'path': '/coverage_threads/x/lists/search/keep', 'value': {'top': 1}}]}
DROP = {'title': 'Drop the search', 'why': 'It keeps little.', 'kind': 'drop', 'contract': 'xonly', 'list': 'xonly.x.evals',
        'patch': [{'op': 'remove', 'path': '/coverage_threads/x/lists/evals'}]}


class ExploreTests(FeedbackRun):
    def setUp(self):
        super().setUp()
        common.write_json(contract_api.path_for('view', FEEDBACK_VIEW['id']), FEEDBACK_VIEW)
        self.install('view', FEED_VIEW)
        self.install('run', RUN)

    def lists(self):
        return sorted(contract_api.load('contract', 'xonly')['coverage_threads']['x']['lists'])

    def test_a_trial_reads_the_patched_list_and_installs_nothing(self):
        result = explore.trial('daily', {'contract': 'xonly', 'patch': ADD['patch'], 'list': 'xonly.x.evals'},
                               runner=self.runner, http=self.http, now=NOW)
        self.assertTrue(result['test'])
        self.assertEqual(list(result['lists']), ['xonly.x.evals'])
        self.assertEqual((result['lists']['xonly.x.evals']['looked_at'], result['lists']['xonly.x.evals']['kept']), (6, 1))
        self.assertEqual([k['text'] for k in result['kept']], ['agent memory paper with numbers'])
        self.assertEqual(self.lists(), ['search'])
        self.assertEqual(ranking.run_states('daily'), [])  # a trial is no run of the feed
        with self.assertRaisesRegex(ValueError, 'Only a test run'):
            pipeline.new_state(contract_ids=['xonly'], view_id='labelled', drafts={'xonly': self.contract})

    def test_an_angle_must_do_what_its_kind_says(self):
        for row, message in ((dict(ADD, kind='change'), 'does not change'), (dict(TIGHTEN, kind='add'), 'does not add'),
                             (dict(ADD, contract='other'), 'contract of this run'), (dict(ADD, extra=1), 'only'),
                             (dict(TIGHTEN, section='Search'), 'for kind add only'),
                             (dict(ADD, samples=[{'title': 'x', 'url': 'http://plain'}]), 'https'),
                             (dict(ADD, patch=[{'op': 'add', 'path': '/coverage_threads/x/lists/evals', 'value': {}}]), '')):
            with self.assertRaisesRegex(ValueError, message):
                explore.propose('daily', row, NOW)
        self.assertEqual(explore.listing('daily', NOW)['angles'], [])

    def test_angles_wait_side_by_side_and_each_applies_to_the_contract_as_it_is_then(self):
        first, second = explore.propose('daily', ADD, NOW), explore.propose('daily', TIGHTEN, NOW)
        self.assertNotIn('patch', first)
        with self.assertRaisesRegex(ValueError, 'already wants to add'):
            explore.propose('daily', ADD, NOW)
        added = explore.add('daily', first['id'], now=NOW)
        self.assertEqual((added['status'], added['revision'], added['views']), ('added', self.contract['revision'] + 1, ['feed']))
        self.assertEqual(self.lists(), ['evals', 'search'])
        self.assertEqual(contract_api.load('view', 'feed')['sections'][-1], {'from': 'xonly.x.evals', 'label': 'Evals'})
        changed = explore.add('daily', second['id'], now=NOW)  # prepared against the contract the first one left
        self.assertEqual(changed['revision'], self.contract['revision'] + 2)
        contract = contract_api.load('contract', 'xonly')
        self.assertEqual(contract['coverage_threads']['x']['lists']['search']['keep'], {'top': 1})
        log = (contract_api.history_dir('contract', 'xonly') / 'changelog.md').read_text()
        self.assertIn('Explore: Agent evals in practice', log)
        with self.assertRaisesRegex(ValueError, 'No open angle'):
            explore.add('daily', first['id'], now=NOW)
        dropped = explore.add('daily', explore.propose('daily', DROP, NOW)['id'], now=NOW)
        self.assertEqual((dropped['views'], self.lists()), (['feed'], ['search']))
        self.assertEqual([s['from'] for s in contract_api.load('view', 'feed')['sections']], ['xonly.x.search'])

    def test_an_angle_that_no_longer_fits_stays_open_and_a_dismissed_one_is_remembered(self):
        angle = explore.propose('daily', TIGHTEN, NOW)
        stale = self.install('contract', dict(self.contract, revision=self.contract['revision'] + 1, coverage_threads={
            'x': {'source': 'x-treg', 'lists': {'other': self.contract['coverage_threads']['x']['lists']['search']}}}))
        self.assertEqual(sorted(stale['coverage_threads']['x']['lists']), ['other'])
        with self.assertRaises(ValueError):
            explore.add('daily', angle['id'], now=NOW)
        self.assertEqual([a['status'] for a in explore.listing('daily', NOW)['angles']], ['open'])
        self.assertEqual(explore.dismiss('daily', angle['id'], NOW)['status'], 'dismissed')
        self.assertEqual([a['status'] for a in explore.context('daily', NOW)['angles']], ['dismissed'])
        self.assertEqual(explore.listing('daily', NOW + 61 * 86400)['angles'], [])  # and forgotten after two months

    def test_context_gives_an_agent_the_lists_usage_and_marks(self):
        state, _ = self.run_once()
        import labels as labels_cli
        row = state['page'][0]
        labels_cli.add(labels_cli.normalize_rows([dict(row, label='like', comment='more of this')]))
        context = explore.context('daily', NOW)
        self.assertEqual([(entry['list'], entry['service'], entry['agent']) for entry in context['lists']], [('xonly.x.search', 'x', False)])
        self.assertEqual(context['contracts']['xonly']['digest'], common.digest(self.contract))
        mark, = context['marks']
        self.assertEqual((mark['label'], mark['comment'], mark['list']), ('like', 'more of this', 'xonly.x.search'))
        self.assertIn(mark['text'], TEXTS)
        self.assertEqual(context['usage']['run'], 'daily')

    def test_the_feed_lists_open_angles_and_adds_one_on_the_readers_click(self):
        state = pipeline.new_state(contract_api.load('run', 'daily'), now=NOW)
        pipeline.collect(state, runner=self.runner, http=self.http, now=NOW)
        pipeline.render(state, http=self.http, now=NOW)
        pipeline.save(state)
        angle, other = explore.propose('daily', ADD, NOW), explore.propose('daily', TIGHTEN, NOW)
        server = feed_server.make_server('daily', 'feed', clock=lambda: NOW + 3600)
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f'http://127.0.0.1:{server.server_address[1]}'

        def call(method, path, body=None, token=server.feed.token):
            request = Request(base + path, method=method, headers={'Content-Type': 'application/json', 'X-Attention-Token': token},
                              data=json.dumps(body).encode() if body is not None else None)
            try:
                with urlopen(request, timeout=5) as response:
                    return response.status, json.loads(response.read())
            except HTTPError as error:
                return error.code, json.loads(error.read())

        self.assertEqual(call('GET', '/feed')[1]['host']['explore'], 2)
        self.assertEqual([a['id'] for a in call('GET', '/explore')[1]['angles']], [angle['id'], other['id']])
        self.assertEqual(call('POST', '/explore', {'id': angle['id'], 'action': 'add'}, token='guess')[0], 403)
        self.assertEqual(call('POST', '/explore', {'id': angle['id'], 'action': 'apply'})[0], 400)
        status, added = call('POST', '/explore', {'id': angle['id'], 'action': 'add'})
        self.assertEqual((status, added['status'], added['views']), (200, 'added', ['feed']))
        self.assertEqual(self.lists(), ['evals', 'search'])
        self.assertEqual(call('POST', '/explore', {'id': other['id'], 'action': 'dismiss'})[1]['status'], 'dismissed')
        feed = call('GET', '/feed')  # the feed still serves, now with the new section in its view
        self.assertEqual((feed[0], feed[1]['host']['explore']), (200, 0))
        self.assertEqual(call('GET', '/explore')[1]['angles'], [])
        self.assertEqual(call('POST', '/explore', {'id': angle['id'], 'action': 'add'})[0], 400)
