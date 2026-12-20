"""Choosing a decision model: the catalog, the check before a model is saved, and aliases. No network."""
from helpers import Homes, classify, decider, example
import models
import unittest

FITS = {'open model': 0.95}


def refuses_scores(http):
    def wrapped(url, key_env, body):
        if any(q['type'] == 'score' for q in body['questions'].values()):
            raise ValueError('does not accept score questions')
        return http(url, key_env, body)
    return wrapped


class AliasTests(unittest.TestCase):
    ENTRIES = [{'identifier': 'a', 'text': 'open model'}]

    def judge(self, model, served):
        return classify.judge({**models.SAMPLE, 'model': model}, 'public_posts', self.ENTRIES, decider(FITS, model=served))

    def test_an_alias_accepts_the_makers_current_model(self):
        for model, served in (('~google/gemini-decision-latest', 'google/gemini-decision-2-20261215'),
                              ('~perplexity/guardian-decider-latest', 'perplexity/guardian-1-decider-20261216'),
                              ('~perplexity/pplx-decider-latest:free', 'perplexity/pplx-decider-v1.3-20261112')):
            judged, _, errors = self.judge(model, served)
            self.assertEqual((errors, judged[0][1]['relevance']), ([], 0.95))

    def test_an_alias_refuses_another_maker_and_the_charge_still_counts(self):
        judged, charged, errors = self.judge('~google/gemini-decision-latest', 'googleish/other-1')
        self.assertIsNone(judged[0][1])
        self.assertEqual((charged, len(errors)), (20, 1))


class ModelTests(Homes):
    def test_list_is_cheapest_first_and_leaves_out_other_endpoints(self):
        data = [{'id': 'a/dear', 'pricing': {'prompt': '0.0000002'}, 'endpoints': [models.ENDPOINT]},
                {'id': 'a/per-call', 'pricing': {'prompt': '0', 'request': '0.001'}},
                {'id': 'a/extract', 'pricing': {'prompt': '0'}, 'endpoints': ['/api/alpha/extractions']},
                {'id': '~a/latest', 'pricing': {'prompt': '0.00000002'}}]
        rows = models.listing(lambda url: {'data': data})
        self.assertEqual([r['id'] for r in rows], ['~a/latest', 'a/dear', 'a/per-call'])
        self.assertEqual((rows[0]['alias'], rows[1]['usd_per_million_input_tokens'], rows[2]['usd_per_call']), (True, 0.2, 0.001))

    def test_a_model_that_tells_the_items_apart_works(self):
        result = models.test('a/b', http=decider(FITS))
        self.assertTrue(result['works'])
        self.assertEqual(result['charged_usd'], 0.00004)
        self.assertFalse(models.test('a/b', http=decider({}))['works'])

    def test_a_model_without_score_questions_is_named_as_such(self):
        result = models.test('a/b', http=refuses_scores(decider(FITS)))
        self.assertFalse(result['works'])
        self.assertIn('score questions', result['error'])
        self.assertTrue(result['works_without_evidence'])

    def test_a_contracts_own_questions_are_asked(self):
        self.install('contract', example('contracts/morning_attention.json'))
        classifier, content = models.classifier_of('morning_attention', 'needs-me')
        http = decider({})
        self.assertTrue(models.test('a/b', classifier, content, http)['works'])
        self.assertEqual(http.sent[0]['model'], 'a/b')
        self.assertNotIn('ev', http.sent[0]['questions'])  # mail sets evidence: false
        with self.assertRaisesRegex(ValueError, 'no classifier nope'):
            models.classifier_of('morning_attention', 'nope')


if __name__ == '__main__':
    unittest.main()
