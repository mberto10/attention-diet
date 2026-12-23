"""One story per event: what is compared, what the feed then shows, and that nothing disappears. No network."""
from datetime import datetime, timezone
import re
import threading
import unittest

from helpers import NOW, Homes, common

import ranking
import same_event
import views
import test_runtime  # the module: its classes must not run here again
from test_runtime import SAMPLES, sync_playwright

VIEW = {'id': 'feed', 'sections': [{'from': 'c.web.news', 'label': 'News'}, {'from': 'c.web.all', 'label': 'All'}]}
CONTRACT = {'id': 'c', 'classifiers': {'k': {'model': 'typesafe/jev-1.16'}}}


def story(key, title, text='', score=0.9, list_key='c.web.news', classifier='k', **more):
    return {'key': key, 'list': list_key, 'title': title, 'text': text, 'url': f'https://{key}.example.org/', 'kept': True,
            'published': '2027-01-14T10:00:00+00:00', 'classifier': classifier,
            'scores': {'relevance': score} if classifier else None, 'reason': 'r', **more}


def answering(same):
    """A decisions endpoint that knows which headlines report one event: groups of words found in the headline."""
    def http(url, key_env, body):
        http.sent.append(body)
        mine, answers = body['state']['item']['title'], {}
        for name, q in body['questions'].items():
            other = q['instructions'].split(': ', 1)[1]
            hit = any(re.search(g, mine) and re.search(g, other) for g in same)
            answers[name] = {'type': 'noul', 'noul': 0.95 if hit else 0.05}
        return {'model': body['model'], 'answers': answers, 'usage': {'cost': 0.00001}}
    http.sent = []
    return http


class SameEventTests(Homes):
    def run_state(self, records, **more):
        lists = {}
        for r in records:
            lists.setdefault(r['list'], {'contract': 'c', 'records': []})['records'].append(r)
        return {'run': {'id': 'daily'}, 'test': False, 'started': NOW, 'rendered': True, 'lists': lists, 'lines': {},
                'contracts': {'c': CONTRACT}, 'charged_micro': 0, 'budget': {'usd': 1.0, 'minutes': 10}, **more}

    def finished(self, state, name='1-daily'):
        common.write_json(common.state_home() / 'runs' / name / 'state.json', state)

    def ranked(self, **more):
        return ranking.order('daily', VIEW, NOW + 60, {'c': CONTRACT}, **more)['ranked']

    def test_reports_of_one_event_become_one_story_with_the_others_under_it(self):
        records = [story('a', 'New berth opens in the port of Koper', score=0.8), story('b', 'Port of Koper opens its twelfth berth', score=0.95),
                   story('c', 'Port of Koper hires twelve crane drivers')]
        state = self.run_state(records)
        self.assertEqual(same_event.apply(state, VIEW, answering(['(?i)opens']), NOW), 1)
        self.assertGreater(state['charged_micro'], 0)
        self.finished(state)
        ranked = self.ranked()
        self.assertEqual([r['key'] for r in ranked], ['b', 'c'])
        self.assertEqual([o['title'] for o in ranked[0]['alternatives']], [records[0]['title']])
        self.assertEqual({r['key'] for r in self.ranked(fold=False)}, {'a', 'b', 'c'})

    def test_a_later_report_goes_under_the_story_the_reader_saw_and_is_marked_new(self):
        first = self.run_state([story('a', 'New berth opens in the port of Koper', score=0.7)], started=NOW - 7200)
        self.finished(first)
        later = self.run_state([story('b', 'Port of Koper opens a berth', score=0.99)])
        self.assertEqual(same_event.apply(later, VIEW, answering(['(?i)opens']), NOW), 1)
        self.finished(later, '2-daily')
        ranked = self.ranked()
        self.assertEqual([r['key'] for r in ranked], ['a'])
        card = views.feed_block(VIEW, {'pinned': [], 'ranked': ranked}, {}, {}, common_time(NOW), looked=NOW - 3600)['feed'][0]
        self.assertNotIn('fresh', card)
        self.assertTrue(card['alternatives'][0]['fresh'])

    def test_when_the_first_report_leaves_the_others_still_show(self):
        gone = story('b', 'Port of Koper opens a berth', same_as='a')
        self.finished(self.run_state([gone, story('d', 'Koper: a new berth opens', same_as='a', score=0.7)]))
        ranked = self.ranked()
        self.assertEqual(([r['key'] for r in ranked], len(ranked[0]['alternatives'])), (['b'], 1))

    def test_a_missing_answer_or_one_doubt_leaves_both_stories(self):
        def down(url, key_env, body):
            raise ValueError('no')

        def doubt(url, key_env, body):
            return {'model': body['model'], 'usage': {}, 'answers': {
                n: {'type': 'noul', 'noul': 0.95 if n[0] == 's' else 0.4} for n in body['questions']}}
        for http in (down, doubt):
            state = self.run_state([story('a', 'New berth opens in Koper'), story('b', 'Koper opens a new berth')])
            self.assertEqual(same_event.apply(state, VIEW, http, NOW), 0)
            self.assertFalse(any('same_as' in r for e in state['lists'].values() for r in e['records']))

    def test_only_judged_stories_of_near_days_and_like_words_are_sent(self):
        http = answering([''])
        private = story('p', 'Koper opens a new berth', list_key='c.web.all', classifier=None)
        old = story('o', 'Koper opens a new berth soon', published='2027-01-02T10:00:00+00:00')
        other = story('q', 'Bees in winter')
        state = self.run_state([story('a', 'New berth opens in Koper'), private, old, other])
        self.assertEqual(same_event.apply(state, VIEW, http, NOW), 0)
        self.assertEqual(http.sent, [])
        self.assertEqual(same_event.apply({**state, 'contracts': {'c': {**CONTRACT, 'feed': {'mode': 'cross_source'}}}}, VIEW, http, NOW), 0)

    def test_a_spent_budget_asks_nothing(self):
        http = answering([''])
        state = self.run_state([story('a', 'New berth opens in Koper'), story('b', 'Koper opens a new berth')], charged_micro=2_000_000)
        self.assertEqual((same_event.apply(state, VIEW, http, NOW), http.sent), (0, []))

    def test_what_a_comparison_cost_counts_before_the_next_one_starts(self):
        answer, first, sent = answering([]), threading.Event(), []

        def slow_first(url, key_env, body):
            sent.append(1)
            if len(sent) == 1:
                first.wait(1)
            return answer(url, key_env, body)
        state = self.run_state([story(f's{n}', f'Koper opens berth number {n}') for n in range(25)], budget={'usd': 0.000015, 'minutes': 10})
        same_event.apply(state, VIEW, slow_first, NOW)
        self.assertLess(len(sent), 24)

    def test_a_page_that_does_not_list_the_others_gets_every_story(self):
        for path in SAMPLES:
            self.assertTrue(views.shows_others({'id': 'v', 'template': 'custom', 'template_path': str(path)}), path)
        for name in ('feed', 'one-at-a-time'):
            self.assertTrue(views.shows_others({'id': 'v', 'template': 'custom', 'template_path': 'plugin:' + name}), name)
        bare = common.state_home() / 'layout.html'
        bare.parent.mkdir(parents=True, exist_ok=True)
        bare.write_text('<script>Attention.interface(function (feed, page) { feed.stories.forEach(function () {}); });</script>')
        self.assertFalse(views.shows_others({'id': 'v', 'template': 'custom', 'template_path': str(bare)}))


def common_time(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc)


OTHERS = [{'title': 'The same event <b>elsewhere</b>', 'section': 'Harbour Review', 'author': None, 'published': None, 'update': False,
           'url': 'https://example.com/other', 'fresh': True},
          {'title': 'No safe link', 'section': 'Small Print', 'author': None, 'published': None, 'update': False, 'url': None}]


@unittest.skipUnless(sync_playwright, 'Playwright is not installed')
class SameEventBrowserTests(test_runtime.RuntimeBrowserTests):
    """Only the tests below: the ones inherited run in test_runtime."""

    def test_every_live_page_lists_the_others(self):
        def change(block):
            first = next(i for i in block['feed'] if not i['needs_you'])
            first.pop('fresh', None)
            return dict(block, feed=[dict(first, alternatives=OTHERS)])
        for path in ['plugin:feed', 'plugin:one-at-a-time'] + SAMPLES:
            with self.subTest(str(path)):
                page = self.open(path, change)
                if page.locator('[data-open]').count():
                    page.locator('[data-open]').first.click()
                box = page.locator('details:has-text("2 more on this")').first
                box.locator('summary').click()
                self.assertEqual(box.locator('a').count(), 1)
                self.assertIn('<b>elsewhere</b>', box.inner_text())
                self.assertIn('No safe link', box.inner_text())
                self.assertEqual(self.errors, [])

    def test_another_report_goes_under_a_story_already_on_the_page(self):
        shown = {}

        def change(block):
            first = next(i for i in block['feed'] if not i['needs_you'])
            shown.update(block, feed=[dict(first, alternatives=OTHERS[:1])])
            return dict(shown)
        page = self.open('plugin:feed', change)
        page.route('**/feed', lambda route: route.fulfill(json=dict(shown, feed=[dict(shown['feed'][0], alternatives=OTHERS)])))
        page.clock.install()
        page.reload()
        page.locator('.others summary').click()
        page.clock.fast_forward(61000)  # the page asks for the feed once a minute
        page.wait_for_selector('.others[open] summary:has-text("2 more on this")')
        self.assertEqual(page.locator('.post').count(), 1)
        self.assertEqual(self.errors, [])


for name in [n for n in dir(test_runtime.RuntimeBrowserTests) if n.startswith('test_')]:
    setattr(SameEventBrowserTests, name, None)

if __name__ == '__main__':
    unittest.main()
