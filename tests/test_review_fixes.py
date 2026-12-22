"""Cases a review of 2.58.1 found: odd answers, lost work, and feedback that counted wrongly. No network."""
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from helpers import NOW, ROOT, Homes, adapters, classify, common, contract_api, decider, example, pipeline
from test_feedback import FEEDBACK_VIEW, FeedbackRun, xonly
import calibrate
import contract_view
import cross_source
import exa_source
import feed
import history
import labels as labels_cli
import presets
import proposals
import traces
import treg_source


def rss(*items):
    return ('<rss><channel><title>F</title><link>https://f.example</link>' + ''.join(
        f'<item><guid>{g}</guid><link>{l}</link><title>t</title></item>' for g, l in items) + '</channel></rss>').encode()


class AnswerTests(Homes):
    def test_an_answer_cut_off_is_a_lost_connection_and_a_paid_one_is_not_asked_twice(self):
        calls = []

        def cut():
            calls.append(1)
            raise IncompleteRead(b'x')
        with patch('common.sleep'):
            with self.assertRaises(ConnectionError):
                common.again(cut)
            self.assertEqual(len(calls), 2)
            with self.assertRaises(ConnectionError):
                common.again(cut, passing=common.refused_for_now)
        self.assertEqual(len(calls), 3)

    def test_odd_dates_and_encodings_are_values_not_crashes(self):
        self.assertIsNone(feed.timestamp('0001-01-01T00:00:00+01:00'))
        with self.assertRaises(ValueError):
            feed.parse(b'<?xml version="1.0" encoding="made-up"?><rss><channel/></rss>')

    def test_one_source_that_fails_oddly_does_not_end_the_run(self):
        run = presets.install(dict(presets.bundled()['builder'], sources=['github', 'rust']))
        state = pipeline.new_state(run, now=NOW)
        with patch('adapters.fetch', side_effect=RuntimeError('odd')):
            pipeline.collect(state, now=NOW)
        self.assertEqual({e['status'] for e in state['lists'].values()}, {'unavailable'})

    def test_a_short_guid_does_not_stand_for_another_feeds_entry(self):
        ids = [e['identifier'] for e in feed.parse(rss(('101', 'https://a.example/1'), ('102', 'https://a.example/2')))['entries']]
        self.assertEqual(ids, ['https://a.example/1', 'https://a.example/2'])
        same = [e['identifier'] for e in feed.parse(rss(('1', 'https://a.example/'), ('2', 'https://a.example/')))['entries']]
        self.assertEqual(len(set(same)), 2)
        self.assertEqual(feed.parse(rss(('yt:video:abc', 'https://a.example/1')))['entries'][0]['identifier'], 'yt:video:abc')

    def test_the_links_inside_a_post_are_not_the_posts(self):
        post = {'id': '1', 'text': 'hi', 'created_at': NOW, 'entities': {'urls': [{'url': f'https://e.example/{n}'} for n in range(5)]}}
        self.assertEqual([r['id'] for r in treg_source.rows({'data': [post]})], ['1'])

    def test_accounts_read_elsewhere_are_left_out_with_or_without_an_at(self):
        got = adapters.value_sets('accounts', {'per': 'group'}, ['@Ann', 'bo'], ['ann'])
        self.assertEqual(got, [{'from_accounts': '(from:bo)'}])

    def test_a_failed_search_keeps_what_the_others_found_and_cost(self):
        def http(payload):
            if payload['query'] == 'two':
                raise ValueError('Exa answered 500')
            return {'requestId': 'r', 'results': [{'url': 'https://a.example/1', 'title': 'A'}], 'costDollars': {'total': 0.005}}
        got = exa_source.fetch('query', ['one', 'two'], 24, 5, {}, http=http, now=NOW)
        self.assertEqual((len(got['entries']), got['charged_micro'], len(got['coverage']['failed'])), (1, 5000, 1))
        with self.assertRaises(ValueError):
            exa_source.fetch('query', ['two'], 24, 5, {}, http=http, now=NOW)


class RunTests(FeedbackRun):
    def test_two_runs_in_one_second_have_their_own_folders(self):
        common.write_json(contract_api.path_for('view', FEEDBACK_VIEW['id']), FEEDBACK_VIEW)
        made = [pipeline.new_state(contract_ids=['xonly'], view_id='labelled', now=NOW)['dir'] for _ in range(3)]
        self.assertEqual(len(set(made)), 3)

    def test_a_budget_of_zero_still_reads_free_sources(self):
        run = presets.install(dict(presets.bundled()['builder'], sources=['rust']))
        run['budget']['usd'] = 0
        state = pipeline.new_state(run, now=NOW)
        with patch('adapters.fetch', return_value={'entries': [], 'charged_micro': 0, 'coverage': {'identified': 0}}):
            pipeline.collect(state, now=NOW)
        self.assertEqual([e['status'] for e in state['lists'].values()], ['done'])
        self.assertTrue(pipeline.over_budget(state, NOW))

    def test_an_update_and_a_mail_are_not_held_as_a_story_already_shown(self):
        state, _ = self.run_once()
        key = 'xonly.x.search'
        state['shown_stories'] = [{'key': 'k', 'title': 'Acme recalls the blue heater over fire risk', 'url': 'https://a.example/1'}]
        item = {'identifier': 'https://b.example/2', 'url': 'https://b.example/2'}
        title = 'Acme recalls the blue heater over fire risk'
        self.assertTrue(pipeline.repeats(state, key, [dict(item, title=title)])[0])
        self.assertIsNone(pipeline.repeats(state, key, [dict(item, title='Update: ' + title)])[0])
        state['sources']['x-treg'] = dict(state['sources']['x-treg'], content='private_communication')
        self.assertIsNone(pipeline.repeats(state, key, [dict(item, title=title)])[0])

    def test_streams_handed_over_at_once_are_all_kept(self):
        contract = example('contracts/morning_attention.json')
        contract['coverage_threads'] = {'web': {'source': 'agent-web', 'lists': {
            f's{n}': {'fetch': {'query': f'q{n}', 'max': 5}, 'keep': 'every_post'} for n in range(4)}}}
        contract = self.install('contract', contract)
        state = pipeline.new_state(contract_ids=[contract['id']], test=True)
        pipeline.collect(state)
        pipeline.save(state)

        def hand_over(n):
            return subprocess.run([sys.executable, str(ROOT / 'scripts/pipeline.py'), 'ingest', '--dir', state['dir'], '--list',
                                   f'{contract["id"]}.web.s{n}', '--unavailable', 'no tool'], capture_output=True, text=True)
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual([r.returncode for r in pool.map(hand_over, range(4))], [0] * 4)
        self.assertEqual({e['status'] for e in history.load(state['dir'])['lists'].values()}, {'unavailable'})


class FeedbackTests(FeedbackRun):
    def test_a_repeated_story_does_not_count_as_an_unanswered_item(self):
        state, _ = self.run_once()
        repeat = dict(next(iter(state['lists'].values()))['records'][0], key='again', held='Shown before', kept=False,
                      classifier=None, scores=None, answers=None)
        traces.write(self.contract, state['sources'], Path(state['dir']).name, [repeat])
        self.assertNotIn('again', {r['key'] for r in calibrate.judged_rows(self.contract, 'xonly.x.search')})

    def test_an_older_label_that_arrives_later_does_not_win(self):
        self.run_once()
        key = traces.load(self.contract)[0]['key']
        traces.add_labels(self.contract, [{'key': key, 'label': 'dislike', 'comment': 'hype', 'at': '2027-01-20T10:00:00+00:00'}])
        traces.add_labels(self.contract, [{'key': key, 'label': 'like', 'at': '2027-01-10T10:00:00.000Z'}])
        self.assertEqual([r['label'] for r in traces.labels(self.contract).values()], ['dislike'])

    def test_a_file_with_a_label_that_fits_nothing_saves_the_others_once(self):
        self.run_once()
        key, folder = traces.load(self.contract)[0]['key'], self.state / 'down'
        rows = [{'key': key, 'list': 'xonly.x.search', 'label': 'like'}, {'key': 'x', 'list': 'gone.x.y', 'label': 'like'}]
        common.write_json(folder / 'labels-a.json', {'schema': 'attention-labels/1', 'labels': rows})
        got = labels_cli.collect(folder)
        self.assertEqual((got['labels'], got['files'], len(got['errors'])), (1, ['labels-a.json'], 1))
        self.assertEqual(labels_cli.collect(folder)['labels'], 0)
        with self.assertRaises((ValueError, OSError)):
            labels_cli.add(rows)
        self.assertEqual(len((traces.folder(self.contract) / 'labels.jsonl').read_text().splitlines()), 1)

    def test_a_line_separator_in_a_name_does_not_break_the_traces(self):
        state, _ = self.run_once()
        record = dict(next(iter(state['lists'].values()))['records'][0], author='Ann\u2028Lee')
        traces.write(self.contract, state['sources'], 'r', [record])
        self.assertEqual(traces.load(self.contract)[-1]['author'], 'Ann\u2028Lee')

    def test_an_outdated_proposal_is_not_measured(self):
        def change(top):
            return proposals.prepare({'reason': 'r', 'patch': [{'op': 'replace', 'path': '/coverage_threads/x/lists/search/keep',
                                                                'value': {'top': top}}]}, 'xonly',
                                     expected_digest=common.digest(contract_api.load('contract', 'xonly')))['proposal']
        old, new = change(5), change(3)
        args = type('A', (), {'file': None, 'proposal': old})
        self.assertEqual(calibrate.proposed_contract(args)['revision'], 2)
        proposals.apply_proposal(new)
        with self.assertRaisesRegex(ValueError, 'prepare it again'):
            calibrate.proposed_contract(args)


class ContractTests(Homes):
    def setUp(self):
        super().setUp()
        self.contract = self.install('contract', example('contracts/morning_attention.json'))
        self.id = self.contract['id']
        names = list(self.contract['coverage_threads']['x']['lists'])
        self.keys = [f'{self.id}.x.{n}' for n in names]
        self.view = self.install('view', {'schema': 'attention-view/2.0', 'id': 'v', 'title': 'V', 'interface': 'list',
                                          'sections': [{'from': self.keys[0], 'label': 'My people', 'layout': 'box'}]
                                          + [{'from': k, 'label': k[-20:]} for k in self.keys[1:]]})

    def drop_first(self):
        name = self.keys[0].split('.')[2]
        got = proposals.prepare({'reason': 'r', 'patch': [{'op': 'remove', 'path': f'/coverage_threads/x/lists/{name}'}]}, self.id,
                                expected_digest=common.digest(contract_api.load('contract', self.id)))
        proposals.apply_proposal(got['proposal'], approve_conflicts=True)

    def test_undoing_a_removal_brings_back_the_place_the_label_and_the_look(self):
        self.drop_first()
        got = proposals.prepare_undo(self.id, 2, common.digest(contract_api.load('contract', self.id)))
        proposals.apply_proposal(got['proposal'], approve_conflicts=True)
        self.assertEqual(contract_api.load('view', 'v')['sections'], self.view['sections'])
        now = contract_api.load('contract', self.id)
        self.assertEqual(list(now['coverage_threads']['x']['lists']), [k.split('.')[2] for k in self.keys])
        self.assertEqual(now['coverage_threads'], self.contract['coverage_threads'])

    def test_a_view_that_names_a_removed_stream_is_not_put_back(self):
        self.drop_first()
        with self.assertRaisesRegex(ValueError, 'no list'):
            contract_api.restore('view', 'v')

    def test_only_filters_in_use_are_described(self):
        doc = xonly()
        text = contract_view.describe(doc)
        self.assertIn('**agent-builders**', text)
        self.assertEqual(text.split('## Classifiers')[1].count('- **'), 1)
        doc['coverage_threads']['x']['lists']['search'] = {'fetch': {'query': 'a', 'max': 5}, 'keep': 'every_post'}
        self.assertIn('None in use', contract_view.describe(doc))

    def test_another_feed_does_not_take_a_catalog_name(self):
        lists = {'github': {'fetch': {'url': 'https://github.com/astral-sh/uv/releases.atom', 'max': 5}, 'keep': 'every_post'}}
        self.assertEqual(presets.view_sync.catalog_entry({'source': 'feed', 'lists': lists}, 'github'), {})
        lists['github']['fetch']['url'] = presets.catalog()['github']['url']
        self.assertEqual(presets.view_sync.catalog_entry({'source': 'feed', 'lists': lists}, 'github')['name'], 'GitHub Blog')


class RankingTests(unittest.TestCase):
    def test_one_contracts_cap_leaves_the_others_alone(self):
        import ranking
        own = {c: ranking.settings({'feed': {'mode': 'cross_source', **extra}}) for c, extra in (('a', {'max_items': 2}), ('b', {}))}
        words = 'amber birch cobalt dahlia ember fjord garnet heron indigo jasper'.split()
        records = [{'key': f'{c}{n}', 'list': f'{c}.t.l', 'run': 'r', 'title': ' '.join(w + str(i) for i in range(4)), 'text': '',
                    'url': f'https://{w}.example/1', 'author': w, 'service': 'web', 'kept': True, 'first_found': NOW, 'needs_you': False}
                   for (c, n), w in zip([(c, n) for c in 'ab' for n in range(5)], words)]
        got = [r['key'][0] for r in cross_source.rank(records, NOW, own)]
        self.assertEqual((got.count('a'), got.count('b')), (2, 5))


if __name__ == '__main__':
    unittest.main()
