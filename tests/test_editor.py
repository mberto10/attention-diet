"""The feed's stream editor: preview from traces, new wording, save and undo. No network."""
import unittest

from helpers import NOW, common, contract_api, decider
import editor
import feed_server
import traces
from test_feedback import FeedbackRun, xonly
from test_feed_server import FEED_VIEW, RUN

KEY = 'xonly.x.search'


class EditorTests(FeedbackRun):
    def setUp(self):
        super().setUp()
        self.run_once()
        self.install('view', FEED_VIEW)
        self.install('run', RUN)
        self.feed = feed_server.Feed('daily', 'feed', clock=lambda: NOW + 3600)
        self.editor = self.feed.editor

    def edit(self, **change):
        return {'list': KEY, 'base': self.editor.open({'list': KEY})['base'], **change}

    def installed(self):
        return contract_api.load('contract', 'xonly')

    def test_the_form_opens_on_what_the_run_decided(self):
        form = self.editor.open({'list': KEY})
        rows = traces.load(self.contract, KEY)
        self.assertEqual([i['state'] == 'shown' for i in form['items']], [r['kept'] for r in rows])
        self.assertEqual((form['shown'], form['was'], form['changes'], form['old_scores'], form['checks']), (2, 2, [], 0, 1))
        self.assertEqual(form['fields']['reads'], {'kind': 'query', 'values': ['agents']})
        self.assertEqual(form['fields']['keep'], {'least': 0, 'most': 2, 'share': None, 'by': 'relevance'})

    def test_a_preview_replays_the_keep_rule_and_rules_and_changes_nothing(self):
        before = common.read_json(contract_api.path_for('contract', 'xonly'))
        out = self.editor.preview(self.edit(keep={'least': 0.92, 'most': 5, 'share': None, 'by': 'relevance'}))
        self.assertEqual((out['shown'], len(out['added']), len(out['gone'])), (2, 0, 0))
        out = self.editor.preview(self.edit(keep={'least': 0.94, 'most': 2, 'share': None, 'by': 'relevance'}))
        self.assertEqual((out['shown'], out['gone']), (1, ['ROADMAP hype thread on agents']))
        out = self.editor.preview(self.edit(rules={'add': [{'field': 'text', 'word': 'roadmap', 'then': 'drop'}]}))
        self.assertEqual((out['added'], out['gone']), (['agent workflow I built, results inside'], ['ROADMAP hype thread on agents']))
        self.assertIn('hidden', [i['state'] for i in out['items']])
        self.assertEqual(out['changes'], ['Always hides “roadmap” in the text'])
        self.assertEqual(common.read_json(contract_api.path_for('contract', 'xonly')), before)

    def test_new_wording_is_scored_only_when_asked_and_then_remembered(self):
        looks = [{'focus': 'Recipes for bread'}]
        out = self.editor.preview(self.edit(looks=looks))
        self.assertEqual((out['old_scores'], out['shown'], out['gone']), (out['different'], 2, []))
        self.editor.http = decider({'sourdough': 0.97})
        out = self.editor.score(self.edit(looks=looks))
        self.assertEqual((out['old_scores'], out['unanswered']), (0, 0))
        self.assertIn('sourdough at home', out['added'])
        self.editor.http = None  # a second call would fail
        self.assertEqual(self.editor.score(self.edit(looks=looks))['shown'], out['shown'])
        self.assertEqual(self.installed(), self.contract)

    def test_saving_makes_a_revision_and_undo_takes_it_back(self):
        out = self.editor.save(self.edit(name='Agents', reads=['agents', 'evals'], keep={'least': 0.5, 'most': 4, 'share': None, 'by': 'relevance'}))
        saved = self.installed()
        lists = saved['coverage_threads']['x']['lists']['search']
        self.assertEqual((saved['revision'], lists['fetch']['query'], lists['keep']),
                         (self.contract['revision'] + 1, ['agents', 'evals'], {'top': 4, 'min': 0.5}))
        self.assertEqual(contract_api.load('view', 'feed')['sections'][0]['label'], 'Agents')
        self.assertEqual((out['fields']['name'], len(out['saved']), out['changes']), ('Agents', 4, []))
        self.assertFalse(list((common.home() / 'proposals').glob('*.json')))
        back = self.editor.undo(out['undo'])
        again = self.installed()
        self.assertEqual({k: v for k, v in again.items() if k != 'revision'}, {k: v for k, v in self.contract.items() if k != 'revision'})
        self.assertEqual(back['fields']['name'], FEED_VIEW['sections'][0]['label'])

    def test_a_form_that_is_out_of_date_or_wrong_saves_nothing(self):
        stale = self.edit(name='Later')
        self.editor.save(self.edit(name='First'))
        with self.assertRaisesRegex(ValueError, 'Open it again'):
            self.editor.save(stale)
        for wrong in ({'reads': []}, {'looks': [{'focus': ' '}]}, {'name': ''}, {'keep': {'least': 2, 'most': None, 'share': None, 'by': None}},
                      {'rules': {'add': [{'field': 'body', 'word': 'x', 'then': 'drop'}]}}, {'model': 'x'}, {}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.editor.save(self.edit(**wrong))
        with self.assertRaises(ValueError):
            self.editor.open({'list': 'other.x.search'})
        self.feed.preview = True
        for action in (self.editor.save, self.editor.score):
            with self.assertRaisesRegex(ValueError, 'preview'):
                action(self.edit(name='Preview'))
        self.assertEqual(self.installed(), self.contract)

    def test_shared_wording_changes_one_stream_or_all_of_them(self):
        shared = xonly()
        lists = shared['coverage_threads']['x']['lists']
        lists['second'] = dict(lists['search'], fetch={'query': 'other'})
        view = {'sections': [{'from': KEY, 'label': 'Search'}, {'from': 'xonly.x.second', 'label': 'Second'}]}
        self.assertEqual(editor.fields(shared, view, KEY)['shared'], ['Second'])
        looks = [{'id': shared['classifiers']['agent-builders']['interests'][0]['id'], 'focus': 'Only this'}]
        here = editor.changed(shared, view, {'list': KEY, 'looks': looks})
        names = {n: s['classify'] for n, s in here['coverage_threads']['x']['lists'].items()}
        self.assertEqual(names, {'search': 'agent-builders-search', 'second': 'agent-builders'})
        self.assertEqual(here['classifiers']['agent-builders'], shared['classifiers']['agent-builders'])
        both = editor.changed(shared, view, {'list': KEY, 'looks': looks, 'scope': 'all'})
        self.assertEqual(both['classifiers']['agent-builders']['interests'], looks)

    def test_what_the_form_does_not_show_stays(self):
        old = {'top_share': 0.2, 'min_evidence': 1.0}
        self.assertEqual(editor.keep_rule(old, {'least': 0.4, 'most': None, 'share': 30, 'by': 'relevance'}),
                         {'top_share': 0.3, 'min': 0.4, 'min_evidence': 1.0})
        self.assertEqual(editor.keep_rule({'top': 3, 'min': 0.5}, {'least': 0.5, 'most': None, 'share': None, 'by': None}), {'threshold': 0.5})
        self.assertEqual(editor.normalized('url', 'example.com/feed'), 'https://example.com/feed')
        self.assertEqual(editor.normalized('subreddits', 'python'), 'r/python')


if __name__ == '__main__':
    unittest.main()
