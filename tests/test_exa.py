"""The exa adapter: search lists judged like any entries, watch lists answered by Exa Decisions. No network."""
from pathlib import Path
import unittest

from helpers import NOW, Homes, contract_api, decider, example, pipeline
import adapters
import exa_source

WATCH = {'questions': {
    'shipped': {'type': 'noul', 'instructions': 'Did a lab release a new frontier model in the window?'},
    'stage': {'type': 'choice', 'instructions': 'How far along is it?',
              'criteria': {'preview': 'A preview or waitlist.', 'general': 'Generally available.'}},
    'fit': {'type': 'score', 'instructions': 'How relevant for agent builders?',
            'criteria': ['Not relevant.', 'Somewhat relevant.', 'Directly relevant.']}},
    'show_when': 'shipped', 'show_at': 0.8, 'decision_prompt': 'Treat anything older than the window as old.'}


def page(n, published='2027-01-14T10:00:00.000Z'):
    return {'url': f'https://lab{n}.example/news/model', 'title': f'Lab {n} ships a model', 'publishedDate': published,
            'author': None, 'highlights': [f'Lab {n} released', 'a new model for agents'], 'image': 'https://lab.example/a.png'}


def answers(shipped=0.93, refused=False):
    out = {'stage': {'type': 'choice', 'choice': 'general', 'probabilities': {'preview': 0.2, 'general': 0.8}},
           'fit': {'type': 'score', 'score': 1.6, 'legend': {'0': 'a', '1': 'b', '2': 'c'}}}
    out['shipped'] = {'type': 'refusal'} if refused else {'type': 'noul', 'noul': shipped}
    return out


def exa(replies, judge=None):
    """A fake Exa (and decisions endpoint): /search answers from replies by query, records every body."""
    sent = []

    def http(url, key_env, body):
        if url != exa_source.SEARCH_URL:
            return judge(url, key_env, body)
        sent.append(body)
        reply = replies[body['query']]
        return {'requestId': 'req_' + body['query'][:4], 'costDollars': {'total': 0.007}, **reply}

    http.sent = sent
    return http


def contract_with(lists):
    contract = example('contracts/morning_attention.json')
    contract['coverage_threads'] = {'web': {'source': 'exa', 'lists': lists}}
    return contract


class ExaFetchTests(unittest.TestCase):
    def test_a_search_asks_for_the_window_domains_and_highlights(self):
        payload = exa_source.body('agent memory', 48, 10, {'domains': ['simonwillison.net'], 'search_type': 'lite'}, NOW)
        self.assertEqual(payload['startPublishedDate'], '2027-01-13T08:00:00.000Z')
        self.assertEqual(payload['includeDomains'], ['simonwillison.net'])
        self.assertEqual((payload['type'], payload['contents']), ('lite', {'highlights': True}))
        self.assertNotIn('decisions', payload)

    def test_query_lists_read_every_query_once_per_page_and_skip_shown_pages(self):
        source = adapters.load('exa')
        self.assertEqual(adapters.reads_by(source), 'python')
        http = exa({'a': {'results': [page(1), page(2)]}, 'b': {'results': [page(2), page(3), {'url': 'http://x'}]}})
        shown = {pipeline.identity.count_key('https://lab3.example/news/model')}
        got = adapters.fetch(source, {'fetch': {'query': ['a', 'b'], 'max': 5}}, seen=shown, now=NOW, http=http)
        self.assertEqual([e['title'] for e in got['entries']], ['Lab 1 ships a model', 'Lab 2 ships a model'])
        self.assertEqual(got['entries'][0]['text'], 'Lab 1 released a new model for agents')
        self.assertEqual((got['entries'][0]['author'], got['entries'][0]['via']), ('lab1.example', 'exa'))
        self.assertEqual(got['charged_micro'], 14000)
        self.assertEqual(got['coverage']['unidentified'], 1)

    def test_a_page_reported_with_http_is_kept_with_an_https_link(self):
        entry = exa_source.entry(dict(page(1), url='http://lab1.example/news'), 'req')
        self.assertEqual((entry['identifier'], entry['url']), ('https://lab1.example/news',) * 2)

    def test_a_watch_sends_its_questions_as_decisions(self):
        http = exa({'model release': {'results': [page(1)], 'decisions': {'answers': answers()}}})
        got = adapters.fetch(adapters.load('exa'), {'fetch': {'watch': 'model release'}, 'watch': WATCH}, now=NOW, http=http)
        sent = http.sent[0]['decisions']
        self.assertEqual(set(sent['questions']), {'shipped', 'stage', 'fit'})
        self.assertEqual(sent['decisionPrompt'], WATCH['decision_prompt'])
        self.assertEqual((got['entries'], len(got['pages']), got['answers']['shipped']['noul']), ([], 1, 0.93))


class WatchValidationTests(Homes):
    def check(self, lists):
        return contract_api.check_contract(contract_with(lists))

    def test_a_watch_list_validates_without_a_keep_rule(self):
        self.check({'models': {'fetch': {'watch': 'model release', 'domains': ['anthropic.com']}, 'watch': WATCH}})

    def test_a_watch_list_takes_no_keep_rule_and_shows_on_its_own_question(self):
        with self.assertRaisesRegex(ValueError, 'no keep'):
            self.check({'models': {'fetch': {'watch': 'q'}, 'watch': WATCH, 'keep': 'every_post'}})
        with self.assertRaisesRegex(ValueError, 'show_when'):
            self.check({'models': {'fetch': {'watch': 'q'}, 'watch': dict(WATCH, show_when='nope')}})
        with self.assertRaisesRegex(ValueError, 'show_on'):
            self.check({'models': {'fetch': {'watch': 'q'}, 'watch': dict(WATCH, show_when='stage')}})
        self.check({'models': {'fetch': {'watch': 'q'}, 'watch': dict(WATCH, show_when='stage', show_on=['general'])}})

    def test_exa_options_belong_to_exa_sources_and_other_lists_still_need_keep(self):
        contract = example('contracts/morning_attention.json')
        thread = next(t for t in contract['coverage_threads'].values() if t['source'] == 'x-treg')
        name = next(iter(thread['lists']))
        thread['lists'][name]['fetch']['domains'] = ['x.com']
        with self.assertRaisesRegex(ValueError, 'exa source only'):
            contract_api.check_contract(contract)
        with self.assertRaisesRegex(ValueError, 'keep rule'):
            self.check({'pages': {'fetch': {'query': 'q'}, 'classify': 'agent-builders'}})


class WatchRunTests(Homes):
    def setUp(self):
        super().setUp()
        self.install('contract', contract_with({
            'models': {'fetch': {'watch': 'model release'}, 'watch': WATCH},
            'pages': {'fetch': {'query': 'agent memory', 'max': 5}, 'classify': 'agent-builders', 'keep': {'top': 1}}}))
        self.install('view', {'schema': 'attention-view/2.0', 'id': 'web', 'template': 'needs-you', 'empty_section': 'hide',
                              'sections': [{'from': 'morning_attention.web.models', 'label': 'Watch'},
                                           {'from': 'morning_attention.web.pages', 'label': 'Pages'}],
                              'item': {'line': 'text', 'reasons': 'toggle'}})

    def run_once(self, watch_reply, test=False):
        http = exa({'model release': watch_reply,
                    'agent memory': {'results': [dict(page(7), highlights=['agent memory across sessions']), page(8)]}},
                   judge=decider({'memory': 0.9}))
        state = pipeline.new_state(contract_ids=['morning_attention'], view_id='web', test=test, now=NOW)
        pipeline.collect(state, http=http, now=NOW)
        return state, pipeline.render(state, http=http, now=NOW)

    def watch(self, state):
        return state['lists']['morning_attention.web.models']['records'][0]

    def test_a_search_that_spends_the_budget_does_not_start_classification(self):
        judge = decider({'model': 0.99})
        http = exa({'agent memory': {'results': [page(1)]}}, judge)
        key = 'morning_attention.web.pages'
        state = pipeline.new_state(contract_ids=['morning_attention'], test=True, only=key, now=NOW)
        state['budget']['usd'] = 0.007
        pipeline.collect(state, http=http, now=NOW)
        self.assertEqual((len(http.sent), judge.sent, state['charged_micro']), (1, [], 7000))
        self.assertTrue(any(key in n and 'cost budget' in n for n in state['notices']))

    def test_a_settled_watch_shows_one_line_with_its_answers_and_the_new_page(self):
        state, result = self.run_once({'results': [page(1), page(2)], 'decisions': {'answers': answers()}})
        record = self.watch(state)
        self.assertTrue(record['kept'])
        self.assertEqual((record['title'], record['url']), ('Lab 1 ships a model', 'https://lab1.example/news/model'))
        self.assertEqual(record['reason'], 'shipped: 0.93; stage: general 0.80; fit: 1.60 of 2; 2 new of 2 pages')
        self.assertEqual(result['kept'], 2)  # the watch and the best page
        self.assertEqual(state['charged_micro'], 14000 + 40)  # two searches, two judged pages
        self.assertIn('Lab 1 ships a model', Path(result['out']).read_text())

    def test_shown_pages_are_remembered_so_the_same_news_does_not_show_twice(self):
        reply = {'results': [page(1)], 'decisions': {'answers': answers()}}
        _, first = self.run_once(reply)
        self.assertEqual(first['memory']['morning_attention']['added'], 2)  # the watch's page and the kept page
        state, _ = self.run_once(reply)
        self.assertEqual((self.watch(state)['kept'], self.watch(state)['held']), (False, 'Nothing new'))

    def test_a_refresh_does_not_show_the_same_watch_news_twice(self):
        self.install('run', {'schema': 'attention-run/2.0', 'id': 'watching', 'contracts': ['morning_attention'], 'view': 'web',
                             'budget': {'usd': 1, 'minutes': 5}})
        run = contract_api.load('run', 'watching')
        http = exa({'model release': {'results': [page(1)], 'decisions': {'answers': answers()}},
                    'agent memory': {'results': []}}, judge=decider({}))
        states = [pipeline.load_state(pipeline.refresh(run, now=NOW + i * 60, http=http, connected=lambda state: None)['dir'])
                  for i in range(2)]
        self.assertEqual([self.watch(state)['kept'] for state in states], [True, False])
        self.assertEqual(self.watch(states[1])['held'], 'Nothing new')

    def test_an_unsettled_or_refused_watch_is_held_back(self):
        state, _ = self.run_once({'results': [page(1)], 'decisions': {'answers': answers(shipped=0.4)}}, test=True)
        self.assertEqual(self.watch(state)['held'], 'Watch not settled')
        state, _ = self.run_once({'results': [page(1)], 'decisions': {'answers': answers(refused=True)}}, test=True)
        self.assertEqual(self.watch(state)['held'], 'No answer')
        self.assertTrue(self.watch(state)['reason'].startswith('shipped: no answer'))

    def test_a_failing_search_marks_the_watch_unread(self):
        def broken(url, key_env, body):
            raise ValueError('Exa answered 401: bad key')
        state = pipeline.new_state(contract_ids=['morning_attention'], view_id='web', test=True, now=NOW)
        pipeline.collect(state, http=broken, now=NOW)
        self.assertEqual(state['lists']['morning_attention.web.models']['status'], 'unavailable')
        self.assertIn('401', state['notices'][0])


if __name__ == '__main__':
    unittest.main()
