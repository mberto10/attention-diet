"""One at a time: the reader's place on the server, and the page in a real browser."""
import threading
import unittest

from helpers import NOW, common, contract_api, pipeline
import feed_server
import interfaces
import themes
import traces
from test_browser import RUN, sync_playwright
from test_feedback import FEEDBACK_VIEW, FeedbackRun

VIEW = {'schema': 'attention-view/2.0', 'id': 'feed', 'title': 'My reading', 'interface': 'one-at-a-time', 'target': 'server',
        'sections': [{'from': 'xonly.x.search', 'label': 'Search'}]}


class Reading(FeedbackRun):
    section = {}

    def setUp(self):
        super().setUp()
        common.write_json(contract_api.path_for('view', FEEDBACK_VIEW['id']), FEEDBACK_VIEW)
        self.install('view', dict(VIEW, sections=[dict(VIEW['sections'][0], **self.section)]))
        run = self.install('run', RUN)
        state = pipeline.new_state(run, now=NOW)
        pipeline.collect(state, runner=self.runner, http=self.http, now=NOW)
        pipeline.render(state, http=self.http, now=NOW)
        pipeline.save(state)

    def server(self, **options):
        return feed_server.make_server('daily', 'feed', clock=lambda: NOW + 3600, **options)


class PlaceTests(Reading):
    def test_the_place_is_kept_across_servers_and_only_for_stories_of_the_feed(self):
        server = self.server()
        self.addCleanup(server.server_close)
        feed = server.feed
        first, second = (i['key'] for i in feed.data()['feed'])
        self.assertEqual(feed.data()['host']['seen'], [])
        common.write_json(feed_server.seen_path('daily'), {'left-the-feed': '2027-01-01T00:00:00+00:00'})
        feed.set_seen({'key': first})
        again = self.server()
        self.addCleanup(again.server_close)
        self.assertEqual(again.feed.data()['host']['seen'], [first])
        self.assertEqual([i['key'] for i in again.feed.data()['feed']], [first, second])  # the order stays the server's
        self.assertEqual(list(common.read_json(feed_server.seen_path('daily'))), [first])
        for bad in ({}, [], {'key': 3}, {'key': 'left-the-feed'}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                feed.set_seen(bad)

    def test_an_installed_view_switches_interface_and_keeps_its_streams(self):
        self.assertEqual(interfaces.use('feed', 'feed'), {'view': 'feed', 'interface': 'feed', 'before': 'one-at-a-time'})
        self.assertEqual(contract_api.load('view', 'feed')['sections'], VIEW['sections'])
        server = self.server()
        self.addCleanup(server.server_close)
        self.assertNotIn('seen', server.feed.data()['host'])
        with self.assertRaisesRegex(ValueError, 'cannot be shown with target server'):
            interfaces.use('newspaper', 'feed')
        self.assertEqual(contract_api.load('view', 'feed')['interface'], 'feed')


@unittest.skipUnless(sync_playwright, 'Playwright is not installed')
class Browser(Reading):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch()
        except Exception as error:  # noqa: BLE001  no browser binary: skip, do not fail
            cls.playwright.stop()
            raise unittest.SkipTest(f'Chromium is not available: {error}')

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def open(self, server=None, **context):
        server = server or self.server()
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.running = server
        browser = self.browser.new_context(viewport={'width': 1100, 'height': 800}, **context)
        self.addCleanup(browser.close)
        page = browser.new_page()
        self.errors = []
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        page.goto(f'http://127.0.0.1:{server.server_address[1]}/')
        page.wait_for_selector('h2')
        return page

    def at(self, page, text):
        page.wait_for_selector(f'#count:text-is("{text}")')

    def says(self, page, text):
        page.wait_for_selector(f'#status:has-text("{text}")')


class PageTests(Browser):
    def test_keys_go_through_the_stories_rate_them_and_reach_an_end_that_is_remembered(self):
        themes.select({'id': 'folio', 'mode': 'dark'}, 'feed')
        page = self.open()
        self.assertEqual(page.evaluate('getComputedStyle(document.body).backgroundColor'), 'rgb(29, 27, 24)')
        self.at(page, '1 of 2')
        first = page.inner_text('h2')
        page.keyboard.press('ArrowLeft')  # nothing before the first
        page.keyboard.press('+')
        self.at(page, '2 of 2')
        self.assertIn('Saved: more like this', page.inner_text('#status'))
        self.assertEqual([r['label'] for r in traces.labels(self.contract).values()], ['like'])

        page.click('text=Say why')
        self.assertEqual((page.inner_text('h2'), page.evaluate('document.activeElement.id')), (first, 'comment'))
        page.keyboard.type('Has numbers - and + signs')
        page.click('button.main')  # a reason left in the field is saved, and the click still goes on
        self.at(page, '2 of 2')
        self.says(page, 'Reason saved.')
        self.assertEqual([r['comment'] for r in traces.labels(self.contract).values()], ['Has numbers - and + signs'])

        page.keyboard.press('ArrowRight')
        page.wait_for_selector('text=That’s everything')
        self.assertIn('You went through 2 stories: 1 more like this, 0 less.', page.inner_text('main'))
        self.running.shutdown()
        later = self.open()
        self.assertIn('Nothing new right now', later.inner_text('main'))
        self.assertEqual(self.errors, [])

    def test_the_same_mark_again_takes_it_back_and_the_story_stays(self):
        page = self.open()
        page.keyboard.press('-')
        self.at(page, '2 of 2')
        page.keyboard.press('ArrowLeft')
        page.keyboard.press('-')
        self.says(page, 'Mark removed.')
        self.at(page, '1 of 2')
        self.assertEqual(traces.labels(self.contract), {})

    def test_new_stories_wait_at_the_end_and_never_move_the_one_being_read(self):
        server = self.server()
        data, hidden = server.feed.data, [True]

        def partial():
            block = data()
            return dict(block, feed=block['feed'][:1]) if hidden[0] else block
        server.feed.data = partial

        def refresher(run):
            hidden[0] = False
            return {'kept': 1, 'notices': []}
        server.feed.refresher = refresher
        # the server kept the method it was made with, so its handler gets the patched one
        server.RequestHandlerClass = feed_server.local_handler(server.feed.token, server.feed.page, {'/feed': partial, '/refresh': server.feed.refresh_status},
                                                               {'/seen': server.feed.set_seen}, server.feed.refresh)
        page = self.open(server)
        self.at(page, '1 of 1')
        page.keyboard.press(' ')
        page.click('#check')
        page.wait_for_selector('text=Read 1 new story')
        self.assertIn('That’s everything', page.inner_text('main'))
        page.keyboard.press('ArrowRight')
        self.at(page, '2 of 2')
        self.assertEqual(self.errors, [])

    def test_a_page_whose_server_is_gone_says_so(self):
        page = self.open()
        page.route('**/feed', lambda route: route.abort())
        page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
        self.says(page, 'This feed has closed')

    def test_a_failed_save_keeps_the_story_and_says_so(self):
        page = self.open()
        page.route('**/labels', lambda route: route.abort())
        page.keyboard.press('+')
        self.says(page, 'Couldn’t save')
        self.at(page, '1 of 2')
        self.assertEqual(page.locator('[aria-pressed="true"]').count(), 0)

    def test_a_swipe_turns_the_page_and_everything_fits_a_phone(self):
        page = self.open(has_touch=True)
        page.set_viewport_size({'width': 360, 'height': 640})
        swipe = '''([from, to]) => { const t = document.getElementById("card"), p = x => new Touch({identifier: 1, target: t, clientX: x, clientY: 200});
            t.dispatchEvent(new TouchEvent("touchstart", {touches: [p(from)], changedTouches: [p(from)]}));
            t.dispatchEvent(new TouchEvent("touchend", {touches: [], changedTouches: [p(to)]})); }'''
        page.evaluate(swipe, [300, 100])
        self.at(page, '2 of 2')
        page.evaluate(swipe, [100, 300])
        self.at(page, '1 of 2')
        self.assertEqual(traces.labels(self.contract), {})
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 360)


class RequestTests(Browser):
    """The same page when its stories are requests that need the reader."""
    section = {'layout': 'box'}

    def test_a_request_stays_until_it_is_settled(self):
        page = self.open()
        self.assertIn('Needs you', page.inner_text('.from'))
        page.keyboard.press('ArrowRight')
        self.at(page, '2 of 2')
        page.keyboard.press('d')
        page.wait_for_selector('text=1 request still needs you')
        self.assertEqual([s['state'] for s in self.running.feed.states().values()], ['done'])
        page.click('text=Go to what needs you')
        self.at(page, '1 of 2')
        page.click('[data-state="snoozed"]')
        self.at(page, '2 of 2')
        self.assertEqual(sorted(s['state'] for s in self.running.feed.states().values()), ['done', 'snoozed'])
        self.assertEqual(self.errors, [])
