"""Frozen ranking comparisons on synthetic inputs. No connectors or user state."""
from copy import deepcopy
import json
import threading
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from helpers import Homes, ROOT, common
import benchmark as b
import ranking


def vote(key, grade='worth', same_as=None, discovery=False):
    return {'key': key, 'grade': grade, 'same_as': same_as, 'discovery': discovery}


class BenchmarkTests(Homes):
    def setUp(self):
        super().setUp()
        fixture = common.read_json(ROOT / 'evals/feed/fixture.json')
        self.states, self.view = fixture['states'], fixture['view']
        self.bundle = b.freeze(self.states, self.view, days=3, holdout=1)
        self.case = self.bundle['review'][0]

    def test_equal_candidates_wildcards_replay_and_privacy(self):
        c = self.case
        self.assertEqual(len(c['orders']['ranked']), 12)
        self.assertEqual(c['pinned'], 1)
        self.assertNotIn('Sample pinned request', json.dumps(self.bundle))
        self.assertEqual(b.replay(c), c['orders']['ranked'])
        for ids in c['orders'].values():
            self.assertCountEqual(ids, c['orders']['ranked'])
            self.assertTrue(set(ids).isdisjoint(c['held']))
        self.assertEqual(c['orders']['newest'][0], common.digest('day-1-1'))
        self.assertEqual(len(c['held']), 2)
        by_list = {i['id']: i['list'] for i in c['inputs']}
        self.assertEqual(len({by_list[k] for k in c['orders']['rotation'][:3]}), 3)
        self.assertEqual(len(b.review_ids(c)), len(set(b.review_ids(c))))
        self.assertEqual(b.review_ids(c), b.review_ids(deepcopy(c)))
        self.assertEqual(b.day_report(c, {})['methods']['ranked']['lists'], 3)

    def test_replay_preserves_distinct_places_beyond_the_card_excerpt(self):
        state = self.states[0]
        prefix = 'City officials publish the transport plan after extensive consultations. ' * 5
        for i, city in enumerate(('Hamburg', 'Munich')):
            row = state['lists']['example.read.blogs']['records'][i]
            row.update(title=prefix + city, url=f'https://news{i}.example.org/news', scores={'relevance': 1.0})
        case = json.loads(json.dumps(b.snapshot([state], self.view, candidate='cross_source')))
        for method in ('ranked', 'cross_source'):
            self.assertEqual(b.replay(case, mode=method), case['orders'][method])
        self.assertTrue(all(len(card['title']) <= 240 for card in case['cards'].values()))

    def test_a_replay_mismatch_blocks_freezing_and_older_reviews_still_open(self):
        with patch.object(b, 'replay', return_value=[]), self.assertRaisesRegex(ValueError, 'replay differs'):
            b.freeze(self.states, self.view, days=3, holdout=1)
        self.assertEqual(self.bundle['schema'], 'attention-benchmark/2')
        b.save('earlier', dict(self.bundle, schema='attention-benchmark/1'))
        self.assertTrue(b.Review('earlier').blind())

    def test_earlier_essentials_earn_more_discounted_gain(self):
        case = self.case
        top = case['orders']['ranked'][:10]
        case['orders']['newest'] = top[::-1]
        votes = {k: vote(k, 'essential' if k == top[0] else 'pass') for k in b.review_ids(case)}
        methods = b.day_report(case, votes)['methods']
        self.assertEqual(methods['ranked']['worthwhile'], methods['newest']['worthwhile'])
        self.assertEqual(methods['ranked']['dcg_at_10'], 2)
        self.assertGreater(methods['ranked']['dcg_at_10'], methods['newest']['dcg_at_10'])

    def test_repeated_key_across_boundary_purges_day_and_held_control(self):
        second = self.states[1]['lists']['example.read.blogs']['records']
        second[0]['key'] = 'day-3-1'
        first = self.states[0]['lists']['example.read.blogs']['records']
        first[-1]['key'] = 'day-3-2'
        out = b.freeze(self.states, self.view, 3, 1)
        self.assertEqual(out['buffer'], ['2026-01-03'])
        self.assertTrue(set(out['review'][0]['cards']).isdisjoint(out['holdout'][0]['cards']))
        self.assertEqual(len(out['review'][0]['held']), 1)

    def test_utc_cutoff_and_no_future_items(self):
        states = deepcopy(self.states)
        states[0]['contracts']['example']['feed']['days'] = 7
        out = b.freeze(states, self.view, 2, 1, through='2026-01-03')
        self.assertEqual(out['holdout'][0]['day'], '2026-01-03')
        self.assertEqual(out['review'][0]['orders'], self.case['orders'])
        with self.assertRaises(ValueError):
            b.freeze(states, self.view, 4, 1)
        with self.assertRaises(ValueError):
            b.freeze(states, self.view, 3, 0)

    def test_same_day_last_run_and_older_rolling_candidates(self):
        later = deepcopy(self.states[0])
        later['started'] += 10
        later['name'] += '-refresh'
        later['lists']['example.read.blogs']['records'] = []
        later['charged_micro'] = 1234
        out = b.freeze([self.states[0], later, *self.states[1:]], self.view, 3, 1)
        self.assertEqual(out['review'][0]['charged_micro'], 1234)
        self.assertEqual(len(out['review'][0]['orders']['ranked']), 12)

    def test_public_controls_ignore_exclusions_and_private_held_items(self):
        state = self.states[0]
        rows = state['lists']['example.read.blogs']['records']
        rows.append(dict(rows[0], key='excluded', kept=False, held='Excluded', rank=2))
        controls = b.controls(state, self.view, set())
        self.assertNotIn('excluded', [r['key'] for r in controls])
        state['sources']['feed']['content'] = 'private_communication'
        self.assertFalse(b.controls(state, self.view, set()))

    def test_wins_losses_ties_unknowns_and_missed_essentials(self):
        c = self.case
        ids = b.review_ids(c)
        votes = {k: vote(k, 'pass') for k in ids}
        winner = next(k for k in c['orders']['ranked'][:10] if k not in c['orders']['newest'][:10])
        loser = next(k for k in c['orders']['newest'][:10] if k not in c['orders']['ranked'][:10])
        votes[c['held'][0]] = vote(c['held'][0], 'essential')
        votes[winner] = vote(winner, 'worth', discovery=True)

        def score():
            return b.report(self.bundle, 'review', {c['day']: votes})

        r = score()
        self.assertEqual(r['comparable_days'], 1)
        self.assertEqual(r['pending_days'], 1)
        self.assertEqual(r['complete_totals']['ranked']['discoveries'], 1)
        self.assertEqual(r['complete_totals']['ranked']['missed_essentials'], 1)
        self.assertEqual(r['days'][0]['held_essentials'], 1)
        self.assertEqual(r['ranked_vs']['newest'], {'win': 1, 'tie': 0, 'loss': 0})
        votes[loser] = vote(loser)
        self.assertEqual(score()['ranked_vs']['newest']['tie'], 1)
        votes[winner] = vote(winner, 'pass')
        self.assertEqual(score()['ranked_vs']['newest']['loss'], 1)
        votes[winner] = vote(winner, 'unsure')
        self.assertEqual(score()['inconclusive_days'], 1)
        self.assertIsNone(score()['complete_totals']['ranked'])

    def test_duplicates_only_count_inside_the_ten(self):
        ids = b.review_ids(self.case)
        top = self.case['orders']['ranked'][:10]
        first, second, third = [k for k in ids if k in top][:3]
        votes = {k: vote(k) for k in ids}
        votes[second] = vote(second, same_as=first)
        votes[third] = vote(third, same_as=second)
        result = b.day_report(self.case, votes)['methods']['ranked']
        self.assertEqual(result['repeats'], 2)
        for key in (first, second, third):
            votes[key]['same_as'] = None
        self.assertGreater(b.day_report(self.case, votes)['methods']['ranked']['dcg_at_10'], result['dcg_at_10'])

    def test_incomplete_top_ten_cannot_win(self):
        c = self.case
        for method in b.METHODS:
            c['orders'][method] = c['orders'][method][:6]
        self.assertEqual(b.day_report(c, {k: vote(k) for k in b.review_ids(c)})['status'], 'inconclusive')

    def test_frozen_set_cannot_be_overwritten_and_answers_are_isolated(self):
        b.save('trial', self.bundle)
        with self.assertRaises(ValueError):
            b.save('trial', self.bundle)
        with self.assertRaises(ValueError):
            b.folder('../escape')
        review = b.Review('trial')
        self.assertEqual((review.path / 'snapshot.json').stat().st_mode & 0o777, 0o600)
        day = self.case['day']
        key, other = b.review_ids(self.case)[:2]
        for bad in [vote(key, same_as=other), vote(other, 'pass', discovery=True), vote('unknown'), vote(key, 'like')]:
            with self.assertRaises(ValueError):
                review.judge({'day': day, 'vote': bad})
        with self.assertRaises(ValueError):
            review.results()
        for case in self.bundle['review']:
            for k in b.review_ids(case):
                review.judge({'day': case['day'], 'vote': vote(k)})
        before = b.Review('trial').results()
        self.assertEqual(before['comparable_days'], 2)
        review.judge({'day': day, 'vote': vote(key, 'essential')})
        self.assertEqual(b.Review('trial').votes()[day][key]['grade'], 'essential')
        self.assertEqual(common.read_json(review.report_file), review.results())
        self.assertFalse(b.Review('trial', 'holdout').votes())
        self.assertFalse(self.home.exists())

    def test_private_review_http_session_is_blind_and_has_no_live_actions(self):
        card = self.case['cards'][b.review_ids(self.case)[0]]
        card['title'] = '</script><img src=x>'
        b.save('trial', self.bundle)
        review = b.Review('trial')
        server = b.make_server(review)
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f'http://127.0.0.1:{server.server_port}'
        with urlopen(url, timeout=3) as response:
            html = response.read().decode()
        self.assertNotIn('</script><img', html)
        payload = json.loads(html.split('id="data">')[1].split('</script>')[0])
        first = payload['days'][0]
        self.assertEqual(set(first['cards'][0]), {'key', 'section', 'text', 'title'})
        self.assertNotIn('2026-01-05', html)
        data = json.dumps({'day': first['day'], 'vote': vote(first['cards'][0]['key'])}).encode()
        headers = {'X-Attention-Token': payload['token']}
        for path, req_headers, status in [('/judge', {}, 403), ('/state', headers, 404),
                                          ('/judge', {**headers, 'Host': 'example.org'}, 403)]:
            with self.assertRaises(HTTPError) as err:
                urlopen(Request(url + path, data=data, headers=req_headers), timeout=3)
            self.assertEqual(err.exception.code, status)
        with urlopen(Request(url + '/judge', data=data, headers=headers), timeout=3) as response:
            self.assertEqual(json.load(response)['answered'], 1)
