"""Classifiers and keep rules. The decision endpoint is a fake; no network."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from helpers import classify, decider, example

CLASSIFIERS = example('contracts/morning_attention.json')['classifiers']


def judged(*values, excluded=()):
    return [({'identifier': str(i)}, None if v is None else
             {'relevance': v, 'best_interest': 'topic', 'excluded_by': ['spam'] if i in excluded else [], 'evidence': None, 'rank': v})
            for i, v in enumerate(values)]


class QuestionTests(unittest.TestCase):
    def test_interests_exclusions_and_evidence_only_where_asked(self):
        asked = classify.questions(CLASSIFIERS['agent-builders'], 'public_posts')
        self.assertEqual([q['name'] for q in asked], ['i1', 'i2', 'x1', 'x2', 'x3', 'ev'])
        mail = classify.questions(CLASSIFIERS['needs-me'], 'private_communication')
        self.assertNotIn('ev', [q['name'] for q in mail])

    def test_body_escapes_quoted_text_and_lists_score_levels(self):
        asked = classify.questions(CLASSIFIERS['agent-builders'], 'public_posts')
        body = classify.body('typesafe/jev-1.16', {'identifier': 'a', 'text': 'a <b> & c', 'basis': 'hidden'}, asked)
        self.assertEqual(body['state']['item']['text'], 'a &lt;b&gt; &amp; c')
        self.assertNotIn('basis', body['state']['item'])
        self.assertTrue(body['questions']['ev']['criteria'][2].startswith('First-hand: '))


class KeepTests(unittest.TestCase):
    def kept(self, rule, items):
        return [d['kept'] for d in classify.keep(rule, items)]

    def test_threshold(self):
        self.assertEqual(self.kept({'threshold': 0.7}, judged(0.9, 0.5, 0.95, None, excluded=(2,))),
                         [True, False, False, False])

    def test_top_share_with_a_floor(self):
        items = judged(0.9, 0.4, 0.2, 0.95, 0.1, excluded=(3,))
        self.assertEqual(self.kept({'top_share': 0.4}, items), [True, True, False, False, False])
        self.assertEqual(self.kept({'top_share': 0.4, 'min': 0.5}, items), [True, False, False, False, False])
        reasons = [d['reason'] for d in classify.keep({'top_share': 0.4, 'min': 0.5}, items)]
        self.assertIn('top 40%', reasons[0])
        self.assertTrue(reasons[1].startswith('Weak match'))
        self.assertTrue(reasons[3].startswith('Excluded'))

    def test_top_n_and_every_post(self):
        self.assertEqual(self.kept({'top': 2, 'min': 0.3}, judged(0.5, 0.9, 0.2, 0.7)), [False, True, False, True])
        self.assertEqual(self.kept('every_post', judged(None, None)), [True, True])


class JudgeTests(unittest.TestCase):
    def test_any_openrouter_model_one_call_per_item(self):
        http = decider({'memory': 0.9}, excluded=('Giveaway',), model='google/gemini-decision-1-20261111')
        classifier = dict(CLASSIFIERS['agent-builders'], model='google/gemini-decision-1')
        entries = [{'identifier': 'a', 'text': 'agent memory file'}, {'identifier': 'b', 'text': 'Giveaway now'}]
        result, charged, errors = classify.judge(classifier, 'public_posts', entries, http)
        self.assertEqual((len(http.sent), charged, errors), (2, 40, []))
        self.assertEqual(result[0][1]['relevance'], 0.9)
        self.assertTrue(result[1][1]['excluded_by'])

    def test_another_model_answering_leaves_the_item_unjudged(self):
        http = decider({}, model='someone/else')
        result, _, errors = classify.judge(CLASSIFIERS['agent-builders'], 'public_posts', [{'identifier': 'a', 'text': 't'}], http)
        self.assertIsNone(result[0][1])
        self.assertIn('someone/else', errors[0])

    def judge_with(self, http, **changes):
        entries = [{'identifier': str(n), 'text': 'agent memory file'} for n in range(changes.pop('items', 1))]
        with mock.patch.object(classify, 'sleep') as slept:
            result, charged, errors = classify.judge(dict(CLASSIFIERS['agent-builders'], **changes), 'public_posts', entries, http)
        return result, charged, errors, [call.args[0] for call in slept.call_args_list]

    def test_a_passing_failure_is_tried_again_after_a_pause(self):
        answer, calls = decider({'memory': 0.9}), []

        def http(url, key_env, body):
            calls.append(body['model'])
            if len(calls) == 1:
                raise classify.Busy('answered 429', 7)
            if len(calls) == 2:
                raise TimeoutError('timed out')
            return answer(url, key_env, body)

        result, _, errors, slept = self.judge_with(http)
        self.assertEqual((result[0][1]['relevance'], result[0][1]['model'], errors), (0.9, 'typesafe/jev-1.16', []))
        self.assertEqual(slept, [7, 4])  # the endpoint's Retry-After, then the second pause

        def refused(url, key_env, body):
            calls.append('refused')
            raise ValueError('answered 400: no such model')

        del calls[:]
        result, _, errors, slept = self.judge_with(refused)
        self.assertEqual((result[0][1], len(calls), slept), (None, 1, []))  # a refusal is final
        self.assertIn('no such model', errors[0])

    def test_invalid_or_mistyped_exclusions_cannot_pass_as_negative_answers(self):
        for invalid in ({'type': 'score', 'score': 0}, {'type': 'noul', 'noul': -1},
                        {'type': 'noul', 'noul': False}, {'type': 'refusal'}):
            def http(url, key, body):
                reply = decider({'memory': 0.9})(url, key, body)
                reply['answers']['x1'] = invalid
                return reply

            result, charged, errors, _ = self.judge_with(http)
            self.assertEqual((result[0][1], charged, len(errors)), (None, 20, 1))

    def test_a_retry_checks_the_budget_after_waiting(self):
        calls = []

        def busy(url, key, body):
            calls.append(body['model'])
            raise classify.Busy('try later')

        with mock.patch.object(classify, 'sleep'):
            result, _, errors = classify.judge(CLASSIFIERS['agent-builders'], 'public_posts', [{'identifier': 'a'}],
                                               busy, over_budget=lambda cost: 'time budget' if calls else None)
        self.assertEqual((len(calls), result[0][1]), (1, None))
        self.assertIn('time budget', errors[0])

    def test_partial_answers_try_the_fallback_or_hold_without_bypassing_filters(self):
        for missing in ('x1', 'ev'):
            with self.subTest(missing=missing):
                answer = decider({'memory': 0.99})

                def partial(url, key_env, body):
                    reply = answer(url, key_env, body)
                    if body['model'] != 'other/model':
                        del reply['answers'][missing]
                    return reply

                result, charged, errors, _ = self.judge_with(partial, fallback_model='other/model')
                self.assertEqual((result[0][1]['model'], charged, errors), ('other/model', 40, []))
                result, charged, errors, _ = self.judge_with(partial)
                self.assertEqual((result[0][1], charged, len(errors)), (None, 20, 1))
                self.assertEqual(classify.keep({'threshold': 0.7, 'min_evidence': 1}, result)[0]['held'], 'No answer')

    def test_stored_scores_without_evidence_cannot_pass_an_evidence_floor(self):
        self.assertEqual(classify.keep({'top': 1, 'min_evidence': 1}, judged(0.99))[0]['held'], 'No answer')

    def test_the_fallback_model_answers_what_the_model_left_unanswered(self):
        answer, asked = decider({'memory': 0.9}), []

        def http(url, key_env, body):
            asked.append(body['model'])
            if body['model'] == 'typesafe/jev-1.16':
                raise ValueError('answered 404: no such model')
            return answer(url, key_env, body)

        result, charged, errors, _ = self.judge_with(http, fallback_model='google/gemini-decision-1')
        self.assertEqual((result[0][1]['model'], result[0][1]['relevance'], charged, errors),
                         ('google/gemini-decision-1', 0.9, 20, []))
        self.assertEqual(asked, ['typesafe/jev-1.16', 'google/gemini-decision-1'])

    def test_jev_falls_back_to_typesafe_itself_when_its_key_is_set(self):
        answer, asked = decider({'memory': 0.9}), []

        def http(url, key_env, body):
            asked.append((url, key_env, body['model']))
            if url == classify.DECISIONS_URL:
                raise ValueError('answered 502')
            reply = answer(url, key_env, body)
            return dict(reply, model='jev-1.16.0', usage={'input_tokens': 300, 'output_tokens': 20})

        with mock.patch.dict(os.environ, {'TYPESAFE_API_KEY': ''}):
            self.assertIsNone(classify.fallback_of({'model': 'typesafe/jev-1.16'}))
            result, _, errors, _ = self.judge_with(http)
            self.assertEqual((result[0][1], len(asked)), (None, 1))  # no key: no second route
        del asked[:]
        with mock.patch.dict(os.environ, {'TYPESAFE_API_KEY': 'k'}):
            self.assertEqual(classify.fallback_of({'model': 'typesafe/jev-1.16:free'}), 'typesafe:jev-1.16.0')
            self.assertEqual(classify.fallback_of({'model': 'typesafe/jev-1.16.0'}), 'typesafe:jev-1.16.0')
            self.assertIsNone(classify.fallback_of({'model': 'google/gemini-decision-1'}))
            self.assertEqual(classify.fallback_of({'model': 'typesafe/jev-1.16', 'fallback_model': 'a/b'}), 'a/b')
            result, charged, errors, _ = self.judge_with(http)
            only = classify.judge(dict(CLASSIFIERS['agent-builders']), 'public_posts',
                                  [{'identifier': '1', 'text': 'agent memory file'}], http, fallback=False)
        self.assertEqual(asked[:2], [(classify.DECISIONS_URL, 'OPENROUTER_API_KEY', 'typesafe/jev-1.16'),
                                     ('https://api.typesafe.ai/v1/systemone', 'TYPESAFE_API_KEY', 'jev-1.16.0')])
        # the maker counts tokens: 300 at its list price is 12.6 micro-dollars, charged as 13
        self.assertEqual((result[0][1]['model'], result[0][1]['relevance'], charged, errors), ('typesafe:jev-1.16.0', 0.9, 13, []))
        self.assertIsNone(only[0][0][1])  # asked alone, the model is not helped out

    def test_a_model_named_at_its_maker_is_asked_there_and_must_be_the_one_that_answers(self):
        answer = decider({'memory': 0.9})

        def http(url, key_env, body):
            return dict(answer(url, key_env, body), model='jev-1.16.0', usage={'input_tokens': 100, 'output_tokens': 5})

        result, charged, errors, _ = self.judge_with(http, model='typesafe:jev-latest')
        self.assertEqual((result[0][1]['model'], charged, errors), ('typesafe:jev-latest', 5, []))
        with mock.patch.dict(os.environ, {'TYPESAFE_USD_PER_MILLION_TOKENS': '0.021'}):  # the reader's own price
            _, cheaper, _, _ = self.judge_with(http, model='typesafe:jev-latest')
        with mock.patch.dict(os.environ, {'TYPESAFE_USD_PER_MILLION_TOKENS': 'free'}):   # not a number: the list price
            _, listed, _, _ = self.judge_with(http, model='typesafe:jev-latest')
        self.assertEqual((cheaper, listed), (3, 5))
        result, _, errors, _ = self.judge_with(http, model='typesafe:jev-1.14.0')
        self.assertIsNone(result[0][1])
        self.assertIn('not typesafe:jev-1.14.0', errors[0])

    def test_a_model_that_keeps_failing_is_left_alone_for_the_rest_of_the_stream(self):
        asked = []

        def http(url, key_env, body):
            asked.append(body['model'])
            raise ValueError('answered 503')

        with mock.patch.object(classify, 'WORKERS', 1):
            result, _, errors, _ = self.judge_with(http, items=6)
        self.assertEqual((len(asked), [s for _, s in result]), (classify.GIVE_UP_AFTER, [None] * 6))
        self.assertIn('not asked again', errors[-1])

        def empty(url, key_env, body):  # the model answers, but not the interests
            asked.append(body['model'])
            return {'model': body['model'], 'answers': {}, 'usage': {'cost': 0.00002}}

        del asked[:]
        with mock.patch.object(classify, 'WORKERS', 1):
            result, charged, errors, _ = self.judge_with(empty, items=6)
        self.assertEqual((len(asked), charged, [s for _, s in result]), (classify.GIVE_UP_AFTER, 60, [None] * 6))

    def test_free_model_ids_match_their_dated_answer(self):
        http = decider({'t': 0.8}, model='perplexity/pplx-decider-v1.3-20261112')
        classifier = dict(CLASSIFIERS['inspiring'], model='perplexity/pplx-decider-v1.3:free')
        result, _, errors = classify.judge(classifier, 'public_posts', [{'identifier': 'a', 'text': 't'}], http)
        self.assertEqual((errors, result[0][1]['relevance']), ([], 0.8))

    def test_the_key_comes_from_the_environment_else_the_key_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / '.env'
            path.write_text('# keys\nexport OPENROUTER_API_KEY="sk-file"\n')
            with mock.patch.dict(os.environ, {}, clear=True):
                self.assertEqual(classify.api_key('OPENROUTER_API_KEY', path), 'sk-file')
            with mock.patch.dict(os.environ, {'OPENROUTER_API_KEY': 'sk-env'}):
                self.assertEqual(classify.api_key('OPENROUTER_API_KEY', path), 'sk-env')


if __name__ == '__main__':
    unittest.main()


class RankByUpvotesTests(unittest.TestCase):
    def test_the_most_upvoted_of_the_items_that_pass_come_first(self):
        import classify

        def scored(relevance):
            return {'relevance': relevance, 'best_interest': 'ai', 'excluded_by': [], 'evidence': None, 'rank': relevance}

        judged = [({'engagement': {'likes': 10}}, scored(0.97)), ({'engagement': {'likes': 900}}, scored(0.93)),
                  ({'engagement': {'likes': 5000}}, scored(0.40)), ({'engagement': {'stars': 300}}, scored(0.95)),
                  ({}, scored(0.99))]
        decisions = classify.keep({'top': 2, 'min': 0.7, 'rank_by': 'upvotes'}, judged)
        self.assertEqual([d['kept'] for d in decisions], [False, True, False, True, False])  # 5000 is below min
        self.assertEqual(decisions[1]['reason'], 'In the best 2 by upvotes of this stream: ai (0.93), 900 upvotes')
        relevance_first = classify.keep({'top': 2, 'min': 0.7}, judged)
        self.assertEqual([d['kept'] for d in relevance_first], [True, False, False, False, True])

    def test_the_rule_is_described_and_validated(self):
        import contract_view
        self.assertEqual(contract_view.keep_words({'top': 5, 'min': 0.7, 'rank_by': 'upvotes'}),
                         'the best 5 by upvotes, none below 0.7')
        contract = example('contracts/morning_attention.json')
        contract['coverage_threads']['x']['lists']['agent-search']['keep'] = {'threshold': 0.7, 'rank_by': 'upvotes'}
        import contract as contract_api
        with self.assertRaises(ValueError):  # a threshold keeps everything above it; there is nothing to order
            contract_api.check('contract', contract)
