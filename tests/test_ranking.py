"""The feed's order: which run folders count, the score and its inputs, and the pinned items. No network."""
import unittest

from helpers import NOW, Homes, common

import ranking

HOUR, DAY = 3600, 86400
VIEW = {'id': 'feed', 'sections': [{'from': 'c.mail.inbox', 'label': 'Needs you', 'layout': 'box'},
                                   {'from': 'c.web.news', 'label': 'News'},
                                   {'from': 'c.code.repos', 'label': 'Tools'}]}


def record(key, list_key, relevance=0.9, stars=None, published=None, kept=True):
    return {'key': key, 'list': list_key, 'title': key, 'kept': kept, 'published': published,
            'scores': None if relevance is None else {'relevance': relevance},
            'engagement': None if stars is None else {'stars': stars}}


class RankingTests(Homes):
    def run_folder(self, hours_ago, records, run='morning', test=False, rendered=True, lines=None):
        started = NOW - hours_ago * HOUR
        lists = {}
        for r in records:
            lists.setdefault(r['list'], {'records': []})['records'].append(r)
        name = f'{int(started)}-{len(list((self.state / "runs").glob("*")))}-{run}'
        common.write_json(self.state / 'runs' / name / 'state.json', {
            'run': {'id': run}, 'test': test, 'started': started, 'rendered': rendered, 'lists': lists, 'lines': lines or {}})
        return name

    def keys(self, **kw):
        return [r['key'] for r in ranking.order('morning', VIEW, NOW, **kw)['ranked']]

    def test_the_same_fixture_gives_the_same_order_on_every_call(self):
        self.run_folder(30, [record('old', 'c.web.news', 0.95), record('repo-old', 'c.code.repos', 0.9, stars=10)])
        self.run_folder(2, [record('new', 'c.web.news', 0.85), record('repo-new', 'c.code.repos', 0.9, stars=500)])
        first = self.keys()
        self.assertEqual(first, ['repo-new', 'new', 'old', 'repo-old'])
        self.assertEqual([self.keys() for _ in range(3)], [first] * 3)

    def test_only_finished_real_runs_of_the_definition_inside_the_window_count(self):
        self.run_folder(2, [record('real', 'c.web.news')], lines={'real': 'A line'})
        self.run_folder(2, [record('test', 'c.web.news')], test=True)
        self.run_folder(2, [record('unrendered', 'c.web.news')], rendered=False)
        self.run_folder(2, [record('other-run', 'c.web.news')], run='evening')
        self.run_folder(4 * 24, [record('too-old', 'c.web.news')])
        self.run_folder(3, [record('held', 'c.web.news', kept=False), record('elsewhere', 'c.x.posts')])
        feed = ranking.order('morning', VIEW, NOW)
        self.assertEqual([r['key'] for r in feed['ranked']], ['real'])
        self.assertEqual((feed['ranked'][0]['line'], feed['ranked'][0]['section']), ('A line', 'News'))

    def test_an_item_kept_twice_shows_once_from_the_newest_run_and_ages_from_the_first(self):
        self.run_folder(48, [record('again', 'c.web.news')])
        newest = self.run_folder(1, [record('again', 'c.web.news'), record('fresh', 'c.web.news', 0.5)])
        ranked = ranking.order('morning', VIEW, NOW)['ranked']
        again = next(r for r in ranked if r['key'] == 'again')
        self.assertEqual([r['key'] for r in ranked].count('again'), 1)
        self.assertEqual((again['run'], again['first_found']), (newest, NOW - 48 * HOUR))
        self.assertEqual(again['parts']['freshness'], round(1 - 48 / 72, 3))

    def test_the_score_is_the_weighted_sum_of_relevance_freshness_and_engagement(self):
        self.run_folder(18, [record('a', 'c.code.repos', 0.8, stars=50), record('b', 'c.code.repos', 0.8, stars=5),
                             record('rule', 'c.web.news', None)])
        by_key = {r['key']: r for r in ranking.order('morning', VIEW, NOW)['ranked']}
        self.assertEqual(by_key['a']['parts'], {'relevance': 0.8, 'freshness': 0.75, 'engagement': 1.0})
        self.assertEqual(by_key['a']['score'], round(0.5 * 0.8 + 0.3 * 0.75 + 0.2 * 1.0, 4))
        self.assertEqual(by_key['b']['parts']['engagement'], 0.5)  # the worst of two gets 1/n
        self.assertEqual(by_key['rule']['parts'], {'relevance': 1.0, 'freshness': 0.75, 'engagement': 0.5})  # kept by a rule

    def test_each_further_item_of_a_list_found_the_same_day_is_decayed_once_more(self):
        self.run_folder(2, [record(k, 'c.web.news', 0.9) for k in ('n1', 'n2', 'n3')] + [record('repo', 'c.code.repos', 0.9)])
        ranked = ranking.order('morning', VIEW, NOW)['ranked']
        self.assertEqual([r['key'] for r in ranked], ['n1', 'repo', 'n2', 'n3'])
        full = ranked[0]['score']
        self.assertEqual([r['score'] for r in ranked], [full, full, round(full * 0.85, 4), round(full * 0.85 ** 2, 4)])

    def test_subjects_take_turns_whatever_site_they_come_from(self):
        def about(key, site, subject, score):
            row = record(key, f'c.{site}', score)
            row['scores'] = {'relevance': score, 'best_interest': subject}
            return row
        self.run_folder(2, [about('ham1', 'web.news', 'ham', 0.99), about('ham2', 'code.repos', 'ham', 0.98), about('lake', 'web.water', 'lake', 0.8)])
        view = dict(VIEW, sections=VIEW['sections'] + [{'from': 'c.web.water', 'label': 'Water'}])
        self.assertEqual([r['key'] for r in ranking.order('morning', view, NOW)['ranked']], ['ham1', 'lake', 'ham2'])

    def test_equal_scores_are_ordered_by_newer_publication_then_key(self):
        self.run_folder(2, [record('b', 'c.web.news', published='2027-01-14T10:00:00Z'),
                            record('a', 'c.web.news', published='2027-01-14T10:00:00Z'),
                            record('newer', 'c.web.news', published='2027-01-15T07:00:00+00:00'),
                            record('undated', 'c.web.news')])
        self.assertEqual(self.keys(contracts={'c': {'feed': {'repeat_decay': 1}}}), ['newer', 'a', 'b', 'undated'])

    def test_other_weights_give_another_order(self):
        self.run_folder(60, [record('relevant', 'c.web.news', 0.99)])
        self.run_folder(1, [record('fresh', 'c.web.news', 0.6)])
        self.assertEqual(self.keys(), ['fresh', 'relevant'])
        by_relevance = {'c': {'feed': {'weights': {'relevance': 1, 'freshness': 0, 'engagement': 0}}}}
        self.assertEqual(self.keys(contracts=by_relevance), ['relevant', 'fresh'])

    def test_each_contract_is_scored_and_windowed_by_its_own_feed_block(self):
        view = {'id': 'feed', 'sections': [{'from': 'c.web.news', 'label': 'News'}, {'from': 'd.web.news', 'label': 'Other'}]}
        self.run_folder(5 * 24, [record('c-old', 'c.web.news'), record('d-old', 'd.web.news')])
        self.run_folder(1, [record('c-new', 'c.web.news', 0.6), record('d-new', 'd.web.news', 0.6)])
        contracts = {'c': {'id': 'c'}, 'd': {'feed': {'days': 7, 'freshness_hours': 240, 'weights': {'freshness': 0}}}}
        by_key = {r['key']: r for r in ranking.order('morning', view, NOW, contracts)['ranked']}
        self.assertEqual(sorted(by_key), ['c-new', 'd-new', 'd-old'])  # c keeps the default three days
        self.assertEqual(by_key['c-new']['score'], round(0.5 * 0.6 + 0.3 * (1 - 1 / 72) + 0.2 * 0.5, 4))
        self.assertEqual(by_key['d-new']['score'], round(0.5 * 0.6 + 0.2 * 0.5, 4))
        self.assertEqual(by_key['d-old']['parts']['freshness'], 0.5)

    def test_items_of_a_box_section_are_pinned_newest_first_and_not_ranked(self):
        self.run_folder(30, [record('mail-old', 'c.mail.inbox', 0.99)])
        self.run_folder(2, [record('mail-new', 'c.mail.inbox', 0.7), record('post', 'c.web.news')])
        feed = ranking.order('morning', VIEW, NOW)
        self.assertEqual([r['key'] for r in feed['pinned']], ['mail-new', 'mail-old'])
        self.assertEqual([r['key'] for r in feed['ranked']], ['post'])

    def test_a_pinned_item_outlives_the_window_by_up_to_14_days(self):
        self.run_folder(13 * 24, [record('mail', 'c.mail.inbox'), record('post', 'c.web.news')])
        self.run_folder(15 * 24, [record('mail-gone', 'c.mail.inbox')])
        feed = ranking.order('morning', VIEW, NOW)
        self.assertEqual(([r['key'] for r in feed['pinned']], feed['ranked']), (['mail'], []))

    def test_a_section_may_name_a_whole_thread(self):
        view = {'id': 'feed', 'sections': [{'from': 'c.web.*', 'label': 'Web'}]}
        self.run_folder(2, [record('news', 'c.web.news'), record('blog', 'c.web.blogs', 0.5), record('repo', 'c.code.repos')])
        self.assertEqual([(r['key'], r['section']) for r in ranking.order('morning', view, NOW)['ranked']],
                         [('news', 'Web'), ('blog', 'Web')])

    def test_the_plain_order_is_newest_run_first_with_the_lists_taking_turns(self):
        self.run_folder(30, [record('old', 'c.web.news')])
        self.run_folder(2, [record('n1', 'c.web.news'), record('n2', 'c.web.news'), record('r1', 'c.code.repos')])
        posts = ranking.order('morning', VIEW, NOW)['ranked']
        self.assertEqual([r['key'] for r in ranking.plain(posts, VIEW)], ['n1', 'r1', 'n2', 'old'])


if __name__ == '__main__':
    unittest.main()
