"""What a reader must be able to rely on: no story comes back, none is lost, and a failure is named as what it is. No network."""
from datetime import datetime
from email.utils import formatdate
from io import BytesIO
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from helpers import NOW, ROOT, Homes, classify, common, decider, pipeline
import feed
import feed_server
import keys
import presets
import proposals
import refresh
import themes

DAY = 86400
SPEC = {'schema': 'attention-preset/1', 'id': 'mine', 'title': 'My feed', 'focus': 'methods', 'sources': ['github'], 'suggestions': []}
JUDGE = {'focus': ['Repeatable methods']}


def page(*entries):
    items = ''.join(f'<item><guid>https://a.example/{n}</guid><link>https://a.example/{n}</link><title>Story {n}</title>'
                    + (f'<pubDate>{formatdate(at, usegmt=True)}</pubDate>' if at else '') + '</item>' for n, at in entries)
    return ('<rss><channel><title>T</title>' + items + '</channel></rss>').encode()


class Site:
    """One feed for every address."""
    def __init__(self, *entries):
        self.body = page(*entries)

    def open(self, request, timeout):
        return BytesIO(self.body)


class Broken:
    def open(self, request, timeout):
        raise OSError('offline')


class Checks(Homes):
    def setUp(self):
        super().setUp()
        self.run = presets.install(SPEC, judge=JUDGE)

    def check(self, at, site, http=None):
        result = pipeline.refresh(self.run, now=at, opener=site, http=http or decider({'': 0.9}))
        return pipeline.load_state(result['dir'])

    def titles(self, state):
        return sorted(r['title'] for r in pipeline.kept_records(state))


class ReadingTests(Checks):
    def test_a_story_dated_ahead_does_not_silence_its_feed(self):
        with patch.object(feed, 'download', return_value=page((9, NOW + 300 * DAY), (4, NOW), (3, NOW - 5 * DAY))):
            got = feed.fetch_url('https://a.example/feed', 5, {'https://a.example/9', 'https://a.example/3'}, now=NOW + 60)
        self.assertEqual([e['title'] for e in got['entries']], ['Story 4'])
        self.assertEqual(sorted(got['listed']), ['https://a.example/3', 'https://a.example/9'])

    def test_a_judged_story_does_not_come_back_while_it_is_in_reach(self):
        self.assertEqual(self.titles(self.check(NOW, Site((1, NOW - DAY)))), ['Story 1'])
        for days in (13, 15, 28):
            with self.subTest(days=days):
                self.assertEqual(self.titles(self.check(NOW + days * DAY, Site((1, NOW - DAY)))), [])

    def test_an_undated_story_does_not_come_back_as_long_as_its_feed_lists_it(self):
        self.assertEqual(self.titles(self.check(NOW, Site((1, None)))), ['Story 1'])
        for days in (60, 120, 180):
            with self.subTest(days=days):
                self.assertEqual(self.titles(self.check(NOW + days * DAY, Site((1, None)))), [])

    def refusing(self, code, title):
        fine = decider({'': 0.9})

        def http(url, key, body):
            if title in json.dumps(body['state']):
                raise classify.Refused(f'{url} answered {code}: no', code)
            return fine(url, key, body)
        return http

    def test_a_story_the_model_left_unanswered_is_asked_about_again(self):
        site = Site((2, NOW - 3600), (1, NOW - 5 * DAY))
        with patch('common.sleep'):
            first = self.check(NOW, site, self.refusing(402, 'Story 1'))
        self.assertEqual(self.titles(first), ['Story 2'])
        self.assertIn('credit', pipeline.unjudged(first)['unjudged']['why'])
        self.assertEqual(self.titles(self.check(NOW + 3600, site)), ['Story 1'])

    def test_the_page_blames_the_model_and_not_the_site(self):
        site = Site((2, NOW - 3600), (1, NOW - 7200))
        with patch('common.sleep'):
            self.check(NOW, site, self.refusing(402, 'Story'))
        host = feed_server.Feed('mine', 'mine-feed', clock=lambda: NOW + 60).data()['host']
        self.assertEqual(host['unjudged']['items'], 2)
        self.assertIn('credit', host['unjudged']['why'])
        self.assertEqual([(row['status'], row['unjudged']) for row in host['coverage']], [('unjudged', 2)])

    def test_each_reason_is_said_in_plain_words(self):
        said = {code: keys.why_unanswered([f'model x answered {code}: no']) for code in (401, 402, 500)}
        self.assertEqual(len(set(said.values())), 3)
        self.assertIn('credit', said[402])
        self.assertIn('key', said[401])


class ScheduleTests(Checks):
    def test_a_morning_check_without_a_network_is_tried_again(self):
        self.assertTrue(refresh.reached_nothing(self.check(NOW, Broken())))
        self.assertFalse(refresh.reached_nothing(self.check(NOW, Site((1, NOW)))))
        feed_ = feed_server.Feed('mine', 'mine-feed', clock=lambda: NOW)
        schedule = feed_.schedule
        morning = datetime(2027, 3, 2, 8).timestamp()
        schedule.set('morning', morning - 60)
        before = schedule.read()['last']
        self.assertTrue(schedule.due(morning, False, None))
        schedule.mark(morning)
        schedule.missed(morning, before)
        self.assertFalse(schedule.due(morning + 60, False, None))
        self.assertTrue(schedule.due(morning + 301, False, None))
        schedule.mark(morning + 301)
        schedule.reached()
        self.assertFalse(schedule.due(morning + 7200, False, None))


class ThemeTests(unittest.TestCase):
    def test_css_that_hides_from_the_check_is_refused(self):
        for css in ('a[title="/*"]{} .story{background:url(https://evil.example/x)} a[title="*/"]{}',
                    '.a{.b{color:red}content:"x"}', '.a{list-style-type:"Save nothing"}', '.a{text-overflow:"x"}',
                    '.a{color:red;/* " */content:"x"}', '.a{background:src("https://evil.example/x")}',
                    '@counter-style x{system:cyclic;symbols:"no"}', '.a{font-family:"x', '.a[title="\\"]{}'):
            with self.subTest(css=css), self.assertRaises(ValueError):
                themes.check_css(css)

    def test_ordinary_css_still_passes(self):
        for css in ('[data-part="story"]{color:red}', "[data-part='story' i]{margin:0}", '.a{font-family:"Gill Sans",sans-serif}',
                    '.a{font:italic 16px/1.4 "Gill Sans",serif}', '.a{grid-template-areas:"one two" "three four"}',
                    '.a{align-content:center;justify-content:end} /* it\'s fine */'):
            with self.subTest(css=css):
                themes.check_css(css)


class PlatformTests(Homes):
    def test_windows_is_told_what_to_do_instead_of_a_traceback(self):
        done = subprocess.run([sys.executable, '-c', 'import shutil, ssl, subprocess, sys, tempfile; sys.platform = "win32"; sys.path.insert(0, sys.argv[1]); import common',
                               str(ROOT / 'scripts')], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        self.assertIn('WSL', done.stderr)
        self.assertNotIn('Traceback', done.stderr)

    def test_a_profile_of_its_own_keeps_its_own_memory(self):
        self.assertTrue(proposals.blank('mine')['memory']['directory'].startswith(str(self.state)))


class ServerTests(Homes):
    def test_a_server_says_which_version_it_runs(self):
        self.assertEqual(feed_server.whoami('a', 'b')['version'], common.read_json(ROOT / '.claude-plugin/plugin.json')['version'])
        self.assertEqual(common.read_json(ROOT / '.claude-plugin/plugin.json')['version'],
                         common.read_json(ROOT / '.codex-plugin/plugin.json')['version'])


if __name__ == '__main__':
    unittest.main()
