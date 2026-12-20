"""Explore: the reader's profile, a stream tried as a test run, and the proposal that adds it to the feed."""
import json
import subprocess
import sys

from helpers import NOW, common, contract_api, pipeline
import explore
import history  # noqa: E402
import ranking
from test_feedback import FEEDBACK_VIEW, TEXTS, FeedbackRun
import proposals

FEED_VIEW = {'schema': 'attention-view/2.0', 'id': 'feed', 'title': 'Feed', 'template': 'custom', 'template_path': 'plugin:feed',
             'target': 'server', 'sections': [{'from': 'xonly.x.search', 'label': 'Search'}]}
RUN = {'schema': 'attention-run/2.0', 'id': 'daily', 'contracts': ['xonly'], 'view': 'feed', 'budget': {'usd': 1.0, 'minutes': 10}}
NEW_LIST = {'fetch': {'query': 'agents evals', 'max': 30}, 'classify': 'agent-builders', 'keep': {'top': 1}}
PATCH = [{'op': 'add', 'path': '/coverage_threads/x/lists/evals', 'value': NEW_LIST}]


class ExploreTests(FeedbackRun):
    def setUp(self):
        super().setUp()
        common.write_json(contract_api.path_for('view', FEEDBACK_VIEW['id']), FEEDBACK_VIEW)
        self.install('view', FEED_VIEW)
        self.install('run', RUN)

    def lists(self):
        return sorted(contract_api.load('contract', 'xonly')['coverage_threads']['x']['lists'])

    def test_a_trial_reads_the_patched_list_and_installs_nothing(self):
        result = explore.trial('daily', {'contract': 'xonly', 'patch': PATCH, 'list': 'xonly.x.evals'},
                               runner=self.runner, http=self.http, now=NOW)
        self.assertTrue(result['test'])
        self.assertEqual(list(result['lists']), ['xonly.x.evals'])
        self.assertEqual((result['lists']['xonly.x.evals']['looked_at'], result['lists']['xonly.x.evals']['kept']), (6, 1))
        self.assertEqual([k['text'] for k in result['kept']], ['agent memory paper with numbers'])
        self.assertEqual(self.lists(), ['search'])
        self.assertEqual(history.run_states('daily'), [])  # a trial is no run of the feed
        with self.assertRaisesRegex(ValueError, 'Only a test run'):
            pipeline.new_state(contract_ids=['xonly'], view_id='labelled', drafts={'xonly': self.contract})

    def test_a_trial_refuses_what_the_patched_contract_does_not_have(self):
        for row, message in (({'contract': 'other', 'patch': PATCH, 'list': 'other.x.evals'}, 'contract of this run'),
                             ({'contract': 'xonly', 'patch': PATCH, 'list': 'xonly.x.missing'}, 'patched contract has'),
                             ({'contract': 'xonly', 'patch': PATCH}, 'Supply contract, patch and list')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                explore.trial('daily', row, runner=self.runner, http=self.http, now=NOW)

    def prepare(self, *args):
        return subprocess.run([sys.executable, contract_api.__file__, 'prepare', '--id', 'xonly', '--expected-digest',
                               common.digest(self.contract), '--input', '-', *args], capture_output=True, text=True,
                              input=json.dumps({'reason': 'curious about agent evals', 'patch': PATCH}))

    def test_the_tried_stream_joins_the_contract_and_the_named_view_with_its_label(self):
        done = self.prepare('--label', 'xonly.x.evals=Evals', '--view', 'feed')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.lists(), ['search'])  # not before the reader agrees
        applied = proposals.apply_proposal(json.loads(done.stdout)['proposal'])
        self.assertEqual((applied['updated_views'], self.lists()), (['feed'], ['evals', 'search']))
        self.assertEqual(contract_api.load('view', 'feed')['sections'][-1], {'from': 'xonly.x.evals', 'label': 'Evals'})
        self.assertEqual(contract_api.load('view', FEEDBACK_VIEW['id']), FEEDBACK_VIEW)

    def test_prepare_refuses_a_label_or_view_that_names_nothing(self):
        for args in (('--label', 'Evals'), ('--label', 'xonly.x.missing=Evals'), ('--view', 'missing')):
            with self.subTest(args=args):
                self.assertEqual(self.prepare(*args).returncode, 1)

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
