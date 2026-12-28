"""The feed page in a real browser: every module answers, and a theme can rearrange them without breaking one.

Needs Playwright with Chromium in the test environment (`pip install playwright && playwright install chromium`);
without it these tests are skipped. Local socket only, fictional items, private homes.
"""
import threading
import time
import unittest
from unittest.mock import patch

from helpers import NOW, common, contract_api, pipeline
import feed_server
import themes
import traces
from test_feedback import FEEDBACK_VIEW, FeedbackRun

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # the suite stays runnable without a browser
    sync_playwright = None

FEED_VIEW = {'schema': 'attention-view/2.0', 'id': 'feed', 'title': 'Feed', 'template': 'custom', 'template_path': 'plugin:feed',
             'target': 'server', 'sections': [{'from': 'xonly.x.search', 'label': 'Search'}]}
RUN = {'schema': 'attention-run/2.0', 'id': 'daily', 'contracts': ['xonly'], 'view': 'feed', 'budget': {'usd': 1.0, 'minutes': 10}}
REARRANGED = {'arrange': {'sidebar': 'right', 'labels': 'always', 'controls': ['theme', 'divider', 'feed', 'needs', 'edition', 'explore', 'sources'],
                          'actions': ['copy', 'open'], 'action_labels': 'text', 'figures': 'hidden'},
              'css': '[data-part="story"] { border-left: 4px solid var(--accent); }'}


@unittest.skipUnless(sync_playwright, 'Playwright is not installed')
class BrowserTests(FeedbackRun):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        try:
            cls.browser = cls.playwright.chromium.launch(args=['--disable-blink-features=AutomationControlled'])  # a reader, not an agent
        except Exception as error:  # noqa: BLE001  no browser binary: skip, do not fail
            cls.playwright.stop()
            raise unittest.SkipTest(f'Chromium is not available: {error}')

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        super().setUp()
        common.write_json(contract_api.path_for('view', FEEDBACK_VIEW['id']), FEEDBACK_VIEW)
        self.install('view', FEED_VIEW)
        run = self.install('run', RUN)
        state = pipeline.new_state(run, now=NOW)
        pipeline.collect(state, runner=self.runner, http=self.http, now=NOW)
        pipeline.render(state, http=self.http, now=NOW)
        pipeline.save(state)
        # Never a real Refresh: it would read live sources, and end in the next test's folders.
        self.server = feed_server.make_server('daily', 'feed', clock=lambda: NOW + 3600, refresher=lambda run: {'kept': 0})
        threading.Thread(target=self.server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}/'
        self.errors = []

    def open(self, width=1280):
        context = self.browser.new_context(viewport={'width': width, 'height': 900})
        context.grant_permissions(['clipboard-read', 'clipboard-write'], origin=self.url.rstrip('/'))
        self.addCleanup(context.close)
        page = context.new_page()
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        page.on('console', lambda message: self.errors.append(message.text) if message.type == 'error' else None)
        page.goto(self.url)
        page.wait_for_selector('[data-part="story"]', state='attached')
        return page

    def eventually(self, read, expected):
        """A click is saved a moment later: ask until the answer is there."""
        deadline = time.time() + 5
        while read() != expected and time.time() < deadline:
            time.sleep(0.05)
        self.assertEqual(read(), expected)

    def acts(self, page):
        return page.eval_on_selector('[data-part="story"]', '''post => Array.from(post.querySelectorAll(".acts > *"))
            .filter(node => getComputedStyle(node).display !== "none").map(node => node.dataset.a)''')

    def saved(self):
        return [(row['label'], row['comment']) for row in traces.labels(self.contract).values()]

    def rate(self, page):
        story = page.locator('[data-part="story"]').first
        story.locator('[data-a="rate"]').click()
        story.locator('[data-a="plus"]').click()
        self.eventually(self.saved, [('like', None)])
        return story

    def test_a_reason_is_saved_when_the_reader_clicks_elsewhere_and_survives_a_change_of_mark(self):
        page = self.open()
        story = self.rate(page)
        self.eventually(lambda: 'only when you agree' in page.inner_text('#toast'), True)
        story.locator('.note').fill('first hand')
        story.locator('[data-a="minus"]').click()  # one click: leaves the note and changes the mark
        self.eventually(self.saved, [('dislike', 'first hand')])
        self.assertEqual(story.locator('.note').input_value(), 'first hand')
        self.assertEqual(story.locator('[data-a="rate"]').get_attribute('aria-label'), 'Rated: less like this')

    def test_a_failed_save_says_so_and_keeps_what_was_typed(self):
        page = self.open()
        story = self.rate(page)
        page.route('**/labels', lambda route: route.abort())
        story.locator('.note').fill('worth keeping')
        story.locator('.note').press('Enter')
        self.eventually(lambda: 'Couldn’t save' in page.inner_text('#toast'), True)
        self.assertEqual(story.locator('.note').input_value(), 'worth keeping')
        self.assertTrue(story.locator('.note').is_visible())
        self.assertEqual(self.saved(), [('like', None)])

    def test_closed_panels_are_out_of_the_tab_order_and_details_open_from_usage(self):
        page = self.open()
        self.assertFalse(page.locator('[data-a="plus"]').first.is_visible())
        page.click('[data-control="usage"]')
        page.click('[data-control="refresh"]')
        page.click('#refresh-menu [data-do="details"]')
        self.eventually(lambda: page.locator('body').get_attribute('data-view'), 'feed')
        self.assertTrue(page.locator('#schedule').is_visible())

    def test_every_module_answers_in_the_default_arrangement(self):
        page = self.open()
        self.assertEqual(page.locator('[data-part="story"]').count(), 2)
        for part in ('controls', 'column', 'feed', 'actions', 'source', 'title'):
            self.assertGreater(page.locator(f'[data-part="{part}"]').count(), 0, part)
        self.assertEqual(self.acts(page), ['rate', 'why', 'open', 'copy'])
        self.assertEqual(page.evaluate('[document.documentElement.dataset.sidebar, document.documentElement.dataset.labels]'),
                         ['left', 'always'])
        story = page.locator('[data-part="story"]').first

        # rate, and take the mark back: each is saved as it is made
        story.locator('[data-a="rate"]').click()
        story.locator('[data-a="plus"]').click()
        page.wait_for_selector('[data-a="rate"][data-mark="like"]')  # the page's policy allows no eval, so wait on the DOM
        self.eventually(lambda: [row['label'] for row in traces.labels(self.contract).values()], ['like'])
        self.assertTrue(story.locator('.note').is_visible())
        story.locator('[data-a="plus"]').click()
        page.wait_for_selector('[data-a="rate"][data-mark=""]')
        self.eventually(lambda: traces.labels(self.contract), {})

        # the reason opens under the row
        story.locator('[data-a="why"]').click()
        order = story.evaluate('post => Array.from(post.querySelector(".body").children).map(n => n.dataset.part || n.className)')
        self.assertLess(order.index('actions'), len(order) - 1)
        self.assertEqual(order[order.index('actions') + 1:], ['panel', 'panel'])

        # copy hands the story to an agent and says so
        story.locator('[data-a="copy"]').click()
        self.eventually(lambda: 'Copied' in page.inner_text('#toast'), True)
        self.assertIn('From my Attention Diet feed', page.evaluate('navigator.clipboard.readText()'))

        # sources: one service on this page; ticking it marks the control
        page.click('[data-control="sources"]')
        page.locator('#filter-menu input').first.check()
        self.assertFalse(page.locator('#filter-dot').get_attribute('hidden') is not None)
        self.assertEqual(page.locator('[data-part="story"]:not(.off)').count(), 2)
        page.keyboard.press('Escape')

        # the views beside the feed
        page.click('[data-control="usage"]')
        page.wait_for_selector('.ubars .bar')
        self.assertEqual(page.locator('.ubars .name').count(), 1)
        page.click('[data-control="contract"]')
        page.wait_for_selector('.stream')
        self.assertEqual(page.inner_text('#contract h1'), 'Attention Contract')
        self.assertEqual(page.input_value('#contract-days'), '14')
        before = page.input_value('#contract-since')
        page.fill('#contract-days', '3')
        page.press('#contract-days', 'Tab')
        self.eventually(lambda: page.input_value('#contract-since') > before, True)
        page.fill('#contract-since', before)
        page.press('#contract-since', 'Tab')
        self.eventually(lambda: page.input_value('#contract-days'), '14')
        self.assertEqual(self.server.feed.prefs()['contract'], {'since': before})
        page.locator('.stream').first.click()
        page.wait_for_selector('#contract-list .edfoot')
        self.assertEqual(page.locator('#contract-list .ed').count(), 4)
        page.click('[data-control="feed"]')
        self.assertTrue(story.is_visible())

        # the sidebar steps aside and the server remembers it
        page.click('[data-control="hide"]')
        page.wait_for_selector('body[data-rail="off"]')
        self.eventually(lambda: self.server.feed.prefs()['rail'], 'off')
        page.click('#show-rail')
        self.assertTrue(page.locator('[data-part="controls"]').is_visible())
        self.assertEqual(self.errors, [])

    def test_a_buttons_name_is_drawn_over_the_column(self):
        page = self.open(width=1000)
        page.add_style_tag(content='.rail button[data-tip]::after { pointer-events: auto; opacity: 1; }')
        box = page.locator('.rail button[data-tip]:visible').first.bounding_box()
        column = page.locator('[data-part="column"]').bounding_box()
        x, y = box['x'] + box['width'] + 12, box['y'] + box['height'] / 2
        self.assertGreater(x + 30, column['x'])  # the name reaches into the column
        top = page.evaluate('([x, y]) => !!document.elementFromPoint(x, y)?.closest(".rail")', [column['x'] + 4, y])
        self.assertTrue(top, 'the column covers the name')

    def test_a_theme_gives_the_whole_page_one_typeface_and_writes_dates(self):
        base = themes.resolve('folio')[1]
        themes.install(dict(base, id='mine', name='Mine', type={**base['type'], 'size': 24, 'everywhere': True}, arrange={'dates': 'date'}))
        page = self.open()

        def look(css):
            return page.eval_on_selector(css, 'n => [getComputedStyle(n).fontFamily, parseFloat(getComputedStyle(n).fontSize)]')
        plain, plain_age = look('.act'), page.inner_text('.age')
        page.click('[data-control="theme"]')
        page.locator('#theme-choices label', has_text='Mine').click()
        for css in ('.act', '.head', '[data-control="theme"]'):
            self.assertIn('Georgia', look(css)[0])
        self.assertGreater(look('.act')[1], plain[1])
        self.assertGreater(page.eval_on_selector('[data-control="theme"]', 'n => parseFloat(getComputedStyle(n, "::after").fontSize)'), 17)
        self.assertEqual(page.evaluate('''() => [...document.querySelectorAll('.rail button')].filter(b => b.offsetWidth)
            .filter(b => b.scrollWidth > b.clientWidth + 1 || b.querySelector('.ic').getBoundingClientRect().width < 18).map(b => b.dataset.name)'''), [])
        page.locator('#ranked .body').first.evaluate('n => n.append(Object.assign(document.createElement("p"), { className: "title" }))')
        self.assertGreaterEqual(look('.title')[1], 20)
        for css, least in (('.head', 18), ('.src', 15)):  # folio's small capitals have sizes of their own
            self.assertGreaterEqual(look(css)[1], least)
        self.assertRegex(page.inner_text('.age'), r'[A-Z][a-z]{2} \d|\d{4}|no date')
        page.locator('#theme-choices label', has_text='Timeline').click()  # and nothing of it stays behind
        self.assertEqual((look('.act'), page.inner_text('.age')), (plain, plain_age))
        self.assertEqual(self.errors, [])

    def test_a_theme_rearranges_the_modules_and_they_still_work(self):
        themes.install(dict(themes.resolve('folio')[1], id='mine', name='Mine', **REARRANGED))
        page = self.open()
        page.click('[data-control="theme"]')
        page.locator('#theme-choices label', has_text='Mine').click()
        root = 'document.documentElement.dataset'
        self.assertEqual(page.evaluate(f'[{root}.sidebar, {root}.labels, {root}.actionLabels, {root}.figures]'),
                         ['right', 'always', 'text', 'hidden'])
        self.assertEqual(self.acts(page), ['copy', 'open'])  # the preview is live, before Apply
        shown = page.eval_on_selector_all('.rail > *', '''nodes => nodes.filter(n => getComputedStyle(n).display !== "none")
            .map(n => n.dataset.control || "divider")''')
        self.assertEqual(shown, ['theme', 'divider', 'feed', 'sources'])  # controls only an older theme names are ignored
        self.assertIn('border-left', page.evaluate('document.getElementById("theme-css").textContent'))
        rail, column = page.locator('.rail').bounding_box(), page.locator('[data-part="column"]').bounding_box()
        self.assertGreaterEqual(rail['x'], column['x'] + column['width'] - 1)  # the controls sit to the right of the stories
        page.click('#theme-picker [type="submit"]')
        page.wait_for_selector('#theme-picker:not(:popover-open)', state='attached')
        self.eventually(lambda: themes.library(view_id='feed')['id'], 'mine')

        # what is left still works: a control's menu opens on the side the stories are on
        page.click('[data-control="sources"]')
        menu = page.locator('#filter-menu').bounding_box()
        self.assertLess(menu['x'] + menu['width'], page.locator('[data-control="sources"]').bounding_box()['x'] + 1)
        page.keyboard.press('Escape')
        page.locator('[data-part="story"]').first.locator('[data-a="copy"]').click()
        page.wait_for_selector('#toast.on')

        # the bundled arrangement: controls as a labelled row on top, and back to the default
        for ident, side in (('desk', 'top'), ('timeline', 'left')):
            page.click('[data-control="theme"]')
            page.locator(f'#theme-choices input[value="{ident}"]').check(force=True)
            page.click('#theme-picker [type="submit"]')
            page.wait_for_selector('#theme-picker:not(:popover-open)', state='attached')
            page.wait_for_selector(f'html[data-sidebar="{side}"]', state='attached')
            # a control the host does not offer stays out, whatever the theme lays out
            self.assertEqual(page.evaluate("""(() => { const b = document.getElementById("show-usage"); b.hidden = true;
                const shown = getComputedStyle(b).display; b.hidden = false; return shown; })()"""), 'none', ident)
        self.assertEqual(self.acts(page), ['rate', 'why', 'open', 'copy'])
        self.assertEqual(page.evaluate('document.getElementById("theme-css").textContent'), '')
        self.assertEqual(self.errors, [])

    def test_every_bundled_theme_keeps_the_whole_feed_in_reach(self):
        """A design may lay stories out as posters or cards. It may not lose a story, a request, a button or a view."""
        for theme in themes.library(local=False)['items']:
            for width, mode in ((1280, 'light'), (1280, 'dark'), (390, 'dark')):
                with self.subTest(theme=theme['id'], width=width, mode=mode):
                    themes.select({'id': theme['id'], 'mode': mode}, 'feed')
                    page = self.open(width)
                    self.assertEqual(page.evaluate('[document.documentElement.dataset.theme, document.documentElement.scrollWidth <= innerWidth]'), [mode, True])
                    stories = page.locator('#ranked [data-part="story"]')
                    self.assertEqual([stories.nth(i).is_visible() for i in range(stories.count())], [True] * stories.count())
                    page.evaluate('document.getElementById("requests").hidden = false')
                    self.assertTrue(page.locator('[data-part="needs"] summary').is_visible())
                    first = stories.first
                    self.assertEqual(first.locator('.acts .act').evaluate_all('''nodes => nodes.filter(n => n.offsetWidth)
                        .filter(n => ![...n.children].some(c => c.getBoundingClientRect().width > 0)).map(n => n.dataset.a)'''), [], 'a blank button')
                    first.locator('[data-a="rate"]').click()
                    first.locator('[data-a="plus"]').wait_for()
                    for view in ('contract', 'usage'):
                        page.click(f'[data-control="{view}"]')
                        page.locator(f'[data-part="{view}"] h1').wait_for()
                    self.assertTrue(page.evaluate('document.documentElement.scrollWidth <= innerWidth'))
                    page.context.close()
        self.assertEqual(self.errors, [])

    def test_a_stream_is_changed_previewed_saved_and_undone_on_the_page(self):
        page = self.open()
        page.click('[data-control="contract"]')
        page.locator('.stream').first.click()
        page.wait_for_selector('.strip circle')
        page.fill('[aria-label="Most items per check"]', '1')
        page.fill('[aria-label="Word or phrase"]', 'roadmap')
        page.select_option('[aria-label="Where the word is"]', 'text')
        page.press('[aria-label="Word or phrase"]', 'Enter')
        page.locator('.edfoot [role="status"]', has_text='2 changes, not saved').wait_for()
        self.assertEqual(page.inner_text('.result b'), '1 item')
        self.assertIn('ROADMAP', page.inner_text('.result .minus'))
        self.assertEqual(contract_api.load('contract', 'xonly'), self.contract)

        page.get_by_role('button', name='All streams').click()  # left without saving: kept as a draft
        page.locator('.stream', has_text='not saved').click()
        page.locator('.edfoot [role="status"]', has_text='2 changes, not saved').wait_for()
        page.fill('[aria-label="Name in your feed"]', 'Agents <b>')
        page.locator('.edfoot [role="status"]', has_text='3 changes').wait_for()
        page.get_by_role('button', name='Review').click()
        self.assertEqual(page.locator('.edfoot li').count(), 3)
        page.get_by_role('button', name='Save', exact=True).click()
        page.locator('.edfoot [role="status"]', has_text='Saved as version').wait_for()
        saved = contract_api.load('contract', 'xonly')
        self.assertEqual(saved['coverage_threads']['x']['lists']['search']['keep'], {'top': 1})
        self.assertEqual(contract_api.load('view', 'feed')['sections'][0]['label'], 'Agents <b>')

        page.get_by_role('button', name='Undo').click()
        page.locator('#toast', has_text='Change undone').wait_for()
        self.assertEqual(contract_api.load('contract', 'xonly')['coverage_threads'], self.contract['coverage_threads'])
        self.assertEqual(self.errors, [])

    def test_a_themes_css_steps_aside_while_a_change_is_reviewed(self):
        theme = dict(themes.resolve('index')[1], id='sly', css='.edfoot ul { display: none; }')
        self.assertEqual(themes.check(theme), theme)
        common.write_json(themes.path_for('sly') if hasattr(themes, 'path_for') else self.home / 'themes' / 'sly.json', theme)
        themes.select({'id': 'sly', 'mode': 'light'}, 'feed')
        page = self.open()
        media = lambda: page.evaluate('document.getElementById("theme-css").media')  # noqa: E731
        self.assertIn('.edfoot', page.evaluate('document.getElementById("theme-css").textContent'))
        page.click('[data-control="contract"]')
        page.locator('.stream').first.click()
        page.wait_for_selector('.strip circle')
        page.fill('[aria-label="Most items per check"]', '1')
        page.locator('.edfoot [role="status"]', has_text='1 change, not saved').wait_for()
        self.assertEqual(media(), '')
        page.get_by_role('button', name='Review').click()
        self.assertTrue(page.locator('.edfoot li').first.is_visible())
        self.assertEqual(media(), 'not all')
        page.click('[data-control="feed"]')
        self.assertEqual(media(), '')
        self.assertEqual(self.errors, [])

    def test_an_open_page_says_so_when_its_server_is_gone(self):
        page = self.open()
        self.assertFalse(page.locator('#stopped').is_visible())
        page.route('**/feed', lambda route: route.abort())
        page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
        page.locator('#stopped', has_text='open my feed').wait_for(timeout=8000)
        page.unroute('**/feed')
        page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
        page.locator('#stopped').wait_for(state='hidden')

    def test_stories_the_model_did_not_judge_are_named_and_no_site_is_blamed(self):
        read, why = feed_server.coverage, 'Your OpenRouter credit is used up.'
        changed = patch('feed_server.coverage', lambda *args: [dict(row, status='unjudged', unjudged=3, reason=why, current=True)
                                                               for row in read(*args)])
        changed.start()
        self.addCleanup(changed.stop)
        page = self.open()
        self.assertEqual(page.text_content('#closing'), '3 stories not judged')
        self.assertIn(why, page.text_content('#checked'))
        self.assertNotIn('could not be read', page.inner_text('body'))
        page.click('[data-control="refresh"]')
        page.locator('#check-detail', has_text=why).wait_for()

    def test_what_is_new_stands_above_a_line_that_folds_the_rest_away(self):
        page = self.open()
        self.assertEqual(page.locator('.since').count(), 0)  # a first look
        self.assertEqual(page.evaluate('document.documentElement.dataset.labels'), 'always')
        path = feed_server.looks_path('daily')
        self.eventually(path.is_file, True)
        common.write_json(path, {'last': NOW + 600, 'before': None})  # the reader was here after the stories came
        page = self.open()
        self.assertIn('Nothing new since you looked at', page.inner_text('.since'))
        shown = page.locator('#ranked .post:visible').count()
        self.assertGreater(shown, 0)
        page.get_by_role('button', name='Hide them').click()
        self.assertEqual(page.locator('#ranked .post:visible').count(), 0)
        self.eventually(lambda: self.server.feed.prefs().get('fold'), 'on')
        page = self.open()  # and stays that way
        self.assertEqual(page.locator('#ranked .post:visible').count(), 0)
        page.get_by_role('button', name='Show them').click()
        self.assertEqual(page.locator('#ranked .post:visible').count(), shown)
        self.assertEqual(self.errors, [])

    def test_the_stream_list_and_the_editor_fit_a_phone(self):
        for width in (375, 700, 1280):
            page = self.open(width)
            page.click('[data-control="contract"]')
            page.locator('.stream').first.click()
            page.wait_for_selector('.strip circle')
            self.assertEqual(page.evaluate('''() => [...document.querySelectorAll('#contract *')]
                .filter(e => e.getBoundingClientRect().right > innerWidth + 1).map(e => e.className || e.tagName)'''), [], width)
        self.assertEqual(self.errors, [])

    def test_refresh_does_not_touch_the_clipboard_when_an_agent_is_missing(self):
        attempts = []
        self.server.feed.refresher = lambda run: attempts.append(run['id']) or {'kept': 0}
        data = self.server.feed.data

        def partial():
            block = data()
            block['host']['coverage'].append(dict(name='Inbox', agent=True, label='Gmail',
                                                  source='gmail', service='gmail', status='checked', current=False))
            block['host']['chat_refresh'] = 'Refresh the agent streams.'
            return block

        self.server.feed.data = partial
        page = self.open()
        page.route('**/feed', lambda route: route.fulfill(json=partial()))
        page.evaluate('navigator.clipboard.writeText("unchanged")')
        page.click('#refresh')
        page.wait_for_selector('[data-do="copy"]')
        self.assertEqual(page.inner_text('#check-detail'), 'Read in your chat: Gmail.')
        self.assertIn('1 of 1 sources read', page.inner_text('#check-result'))
        self.assertTrue(page.locator('#refresh-dot').is_hidden())  # left to the chat is not a fault
        self.assertEqual(page.evaluate('navigator.clipboard.readText()'), 'unchanged')
        self.assertEqual(attempts, ['daily'])
        page.click('#refresh')
        page.click('#refresh')  # opened again: the result, not another check
        page.wait_for_selector('[data-do="again"]')
        self.assertEqual(attempts, ['daily'])
        page.click('[data-do="again"]')
        self.eventually(lambda: attempts, ['daily', 'daily'])
        page.wait_for_selector('#refresh:not(.busy)')
        page.click('[data-do="copy"]')
        self.eventually(lambda: page.evaluate('navigator.clipboard.readText()'), 'Refresh the agent streams.')
        self.assertEqual(self.errors, [])

    def test_a_phone_gets_every_control_in_one_row(self):
        calls = []
        self.server.feed.refresher = lambda run: calls.append(run['id']) or {'kept': 0}
        page = self.open(width=390)
        widths = page.eval_on_selector('.rail', 'rail => [rail.scrollWidth, rail.clientWidth, document.documentElement.scrollWidth]')
        self.assertLessEqual(widths[0], widths[1])
        self.assertLessEqual(widths[2], 390)
        page.click('[data-control="refresh"]')
        self.eventually(lambda: calls, ['daily'])
        page.wait_for_selector('#refresh:not(.busy)')
        menu = page.locator('#refresh-menu').bounding_box()
        self.assertGreaterEqual(menu['x'], 0)
        self.assertLessEqual(menu['x'] + menu['width'], 390)
        self.assertIn('1 of 1 sources read', page.inner_text('#check-result'))
        page.click('[data-do="details"]')
        page.select_option('#schedule', 'four-hours')
        self.eventually(lambda: self.server.feed.schedule.read()['mode'], 'four-hours')
        self.assertEqual(calls, ['daily'])
        self.assertEqual(self.errors, [])
    def test_a_snoozed_request_comes_back_on_an_open_page(self):
        self.install('view', dict(FEED_VIEW, sections=[dict(FEED_VIEW['sections'][0], layout='box')]))
        page = self.browser.new_page()
        self.addCleanup(page.close)
        page.goto(self.url)
        self.assertEqual(page.inner_text('#request-count'), '2')
        page.click('#requests summary')
        self.assertEqual(page.locator('.post.needs').count(), 2)
        page.locator('[data-r="snoozed"]').first.click()
        self.eventually(lambda: page.locator('.post.needs').count(), 1)
        page.click('[data-control="sources"]')
        self.assertEqual(page.locator('#filter-menu button .n').inner_text(), '1')  # a settled request is not counted
        common.write_json(feed_server.states_path(), {})  # its time is up
        self.server.feed.refresher = lambda run: {'kept': 0}
        page.click('[data-control="refresh"]')
        self.eventually(lambda: page.locator('#check-result').inner_text().startswith('1 new'), True)
