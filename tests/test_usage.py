"""Usage: what a run's streams judged and kept, and how their decision model did. No network."""
import unittest

from helpers import example
import usage


class UsageTests(unittest.TestCase):
    def test_a_stream_says_how_often_a_second_model_answered_and_how_often_none_did(self):
        contract = example('contracts/morning_attention.json')
        key = 'morning_attention.x.agent-search'
        judged = {'classifier': 'c', 'scores': {'relevance': 0.9}, 'kept': True}
        records = [judged, dict(judged, fallback=True), dict(judged, fallback=True, kept=False),
                   {'classifier': 'c', 'scores': None, 'kept': False, 'held': 'No answer'},
                   {'classifier': None, 'scores': None, 'kept': True, 'sorted': 'always'},   # a rule decided: no model was asked
                   {'classifier': None, 'scores': None, 'kept': True}]                         # every_post
        states = [{'started': 1000.0, 'lists': {key: {'status': 'done', 'records': records}}}]
        report = usage.report({'id': 'morning'}, None, {contract['id']: contract}, states, now=2000.0)
        row = next(r for r in report['lists'] if r['list'] == key)
        self.assertEqual((row['judged'], row['fallback'], row['unanswered']), (6, 2, 1))
        self.assertEqual((report['fallback'], report['unanswered']), (2, 1))

    def test_partial_reads_are_not_quiet_and_do_not_replace_the_last_success(self):
        contract = example('contracts/morning_attention.json')
        key = 'morning_attention.x.people'
        states = [{'started': n, 'lists': {key: {'status': 'done', 'records': []}}} for n in range(1, 5)]
        states[-1]['lists'][key]['coverage'] = {'failed_calls': [{'call': {}, 'error': 'down'}]}
        report = usage.report({'id': 'morning'}, None, {contract['id']: contract}, states, now=5)
        row = next(r for r in report['lists'] if r['list'] == key)
        self.assertEqual((row['status'], row['partial'], row['checked'], row['quiet']), ('partial', 1, 3, False))

    def test_a_stream_that_is_read_and_never_finds_anything_is_named_and_so_is_one_never_readable(self):
        contract = example('contracts/morning_attention.json')
        quiet, down, fine = (f'morning_attention.x.{n}' for n in ('agent-search', 'off-map', 'following'))
        self.assertTrue({quiet, down, fine} <= {f'morning_attention.{t}.{n}' for t, c in contract['coverage_threads'].items()
                                                for n in c['lists']})
        one = {'lists': {quiet: {'status': 'done', 'records': [], 'coverage': {'calls': 1, 'identified': 0}},
                         down: {'status': 'unavailable', 'records': [], 'reason': 'treg is not signed in'},
                         fine: {'status': 'done', 'records': [], 'coverage': {'calls': 1, 'identified': 4}}}}
        states = [dict(one, started=1000.0 + n) for n in range(3)]
        report = usage.report({'id': 'morning'}, None, {contract['id']: contract}, states, now=2000.0)
        rows = {r['list']: r for r in report['lists']}
        self.assertEqual((rows[quiet]['quiet'], rows[down]['quiet'], rows[fine]['quiet']), (True, False, False))
        self.assertEqual((rows[down]['unavailable'], rows[fine]['read']), (3, 12))
        self.assertEqual((report['quiet'], report['unavailable']), ([rows[quiet]['name']], [rows[down]['name']]))
        self.assertFalse(usage.report({'id': 'morning'}, None, {contract['id']: contract}, states[:2], now=2000.0)['quiet'])
