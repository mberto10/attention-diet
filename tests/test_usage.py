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
