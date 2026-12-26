"""The shared runtime: an interface of your own holds only its layout, and everything else keeps working."""
from pathlib import Path
import tempfile
import threading
import unittest

from helpers import contract_api
import interface_samples
import interfaces
import traces
from test_browser import sync_playwright
from test_one_at_a_time import Reading

SAMPLES = [interfaces.PLUGIN / 'interfaces' / name / 'template.html' for name in ('posters', 'running', 'museum', 'playbill')]


class WrapTests(unittest.TestCase):
    def test_a_layout_gets_the_page_and_the_runtime_around_it(self):
        for path in SAMPLES:
            with self.subTest(path.parent.name):
                text = interfaces.template_text(path)
                self.assertNotIn('@runtime', text)
                self.assertNotIn('<!--@interface-->', text)
                for name in ('$data', '$theme', '$scheme', 'data.feed'):
                    self.assertIn(name, text)
                self.assertEqual(text.count('$${'), path.read_text().count('${')  # a template literal survives the page's own placeholders
                                 + (interfaces.PLUGIN / 'interfaces/runtime/runtime.js').read_text().count('${'))


@unittest.skipUnless(sync_playwright, 'Playwright is not installed')
class RuntimeBrowserTests(Reading):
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

    def open(self, path, change=None, width=1280):
        view = {k: v for k, v in contract_api.load('view', 'feed').items() if k not in ('interface', 'template_path')}
        contract_api.install_document('view', {**view, 'template': 'custom', 'template_path': str(path)})
        server = self.server()
        if change:
            read = server.feed.data
            server.feed.data = lambda: change(read())
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        page = self.browser.new_page(viewport={'width': width, 'height': 800})
        self.addCleanup(page.close)
        self.errors = []
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        page.goto(f'http://127.0.0.1:{server.server_address[1]}/')
        return page

    def written(self, text):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'mine.html'
        path.write_text(text)
        return path

    def test_marks_are_saved_and_taken_back_in_every_sample(self):
        for path in SAMPLES:
            with self.subTest(path.parent.name):
                page = self.open(path)
                page.locator('[data-open]').first.click()
                like = page.locator('[data-feedback="like"]').first
                like.click()
                page.wait_for_selector('[data-feedback="like"][aria-pressed="true"]')
                self.assertEqual([r['label'] for r in traces.labels(self.contract).values()], ['like'])
                note = page.get_by_label('Why? (optional)').first
                note.fill('first-hand')
                note.press('Enter')
                page.wait_for_timeout(300)  # the page's policy allows no eval, so no wait_for_function
                self.assertEqual([r['comment'] for r in traces.labels(self.contract).values()], ['first-hand'])
                like.click()
                page.wait_for_selector('[data-feedback="like"][aria-pressed="false"]')
                self.assertEqual(traces.labels(self.contract), {})
                self.assertEqual(self.errors, [])

    def test_every_sample_says_why_a_story_is_there(self):
        for path in SAMPLES:
            with self.subTest(path.parent.name):
                page = self.open(path, lambda data: dict(data, feed=[dict(i, reason='Because it has numbers', needs_you=False) for i in data['feed']]))
                page.locator('[data-open]').first.click()
                self.eventually_shows(page, 'Because it has numbers')
                self.assertEqual(self.errors, [])

    def eventually_shows(self, page, text):
        page.get_by_text(text).locator('visible=true').first.wait_for(timeout=5000)

    def test_what_every_sample_says_in_its_bar_can_be_read(self):
        contrast = '''() => { const s = getComputedStyle(document.querySelector("[data-part=bar]"));
            const light = c => { const p = document.createElement("canvas").getContext("2d"); p.fillStyle = c; p.fillRect(0, 0, 1, 1);
                const v = Array.from(p.getImageData(0, 0, 1, 1).data).slice(0, 3).map(n => { n /= 255; return n <= .04045 ? n / 12.92 : ((n + .055) / 1.055) ** 2.4; });
                return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]; };
            const a = light(s.backgroundColor), b = light(s.color); return (Math.max(a, b) + .05) / (Math.min(a, b) + .05); }'''
        for path in SAMPLES:
            page = self.open(path)
            for scheme in ('light', 'dark'):
                with self.subTest(path.parent.name, scheme=scheme):
                    page.emulate_media(color_scheme=scheme)
                    page.wait_for_timeout(100)
                    self.assertGreaterEqual(page.evaluate(contrast), 4.5)

    def test_a_page_whose_server_is_gone_says_so(self):
        page = self.open(SAMPLES[0])
        page.route('**/feed', lambda route: route.abort())
        page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
        page.get_by_text('This feed has closed').wait_for(timeout=8000)

    def test_a_failed_save_is_said_above_whatever_the_interface_has_open(self):
        for path in SAMPLES:
            with self.subTest(path.parent.name):
                page = self.open(path)
                page.route('**/labels', lambda route: route.abort())
                page.locator('[data-open]').first.click()
                page.locator('[data-feedback="like"]').first.click()
                page.get_by_text('Couldn’t save').wait_for()
                self.assertEqual(page.locator('[data-feedback="like"]').first.get_attribute('aria-pressed'), 'false')
                self.assertTrue(page.evaluate('document.querySelector("[data-part=bar]").matches(":popover-open")'))

    def test_a_file_the_interface_names_must_be_there(self):
        with self.assertRaisesRegex(ValueError, 'not there'):
            interfaces.template_text(self.written('<style>b{background:url(./gone.png)}</style>'))

    def test_awkward_feeds_fit_the_page(self):
        def none(data):
            return dict(data, feed=[])

        def many(data):
            one = data['feed'][0]
            return dict(data, feed=[dict(one, key=f'k{i}', section=f'Section {i % 4}', title='Anunbrokenword' * 12 if i == 1 else one['title'],
                                         needs_you=i == 0) for i in range(100)])
        for path in SAMPLES:
            for width in (390, 1280):
                with self.subTest(path.parent.name, width=width):
                    empty = self.open(path, none, width)
                    said = 'Nothing new' if path.parent.name == 'running' else 'all caught up'  # Running says it in its own words
                    self.assertIn(said, empty.locator('[data-part="page"]').inner_text())
                    page = self.open(path, many, width)
                    self.assertEqual(page.locator('[data-part="story"]').count(), 100)
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
                    self.assertEqual(self.errors, [])

    def test_every_contract_shows_all_its_stories(self):
        for path in SAMPLES:
            for name, sample in interface_samples.CONTRACTS.items():
                with self.subTest(f'{path.parent.name}, {name}'):
                    page = self.open(path, sample, width=390)
                    count = page.evaluate('JSON.parse(document.getElementById("attention-data").textContent).feed.length')
                    self.assertEqual(page.locator('[data-part="story"]').count(), count)
                    self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390)
                    self.assertEqual(self.errors, [])
                    page.close()

    def test_the_playbill_sets_every_line_to_the_measure(self):
        page = self.open(SAMPLES[-1], interface_samples.many)
        page.locator('.line').first.wait_for()
        lines = page.evaluate('''() => [...document.querySelectorAll('.line:not(.short)')].map(line => {
          const text = document.createRange(); text.selectNodeContents(line); return text.getBoundingClientRect().width / line.clientWidth; })''')
        self.assertGreater(len(lines), 9)
        self.assertTrue(all(.96 < share < 1.01 for share in lines), lines)
        sizes = page.evaluate('''() => ['one', 'two', 'three'].map(name => parseFloat(getComputedStyle(document.querySelector('.' + name + ' .line')).fontSize))''')
        self.assertEqual(sizes, sorted(sizes, reverse=True))

    def test_names_texts_and_ages_read_well(self):
        page = self.open(self.written('<script>Attention.interface(() => {});</script>'))
        said = lambda call: page.evaluate(f'Attention.{call}')  # noqa: E731
        self.assertEqual(said("who({author: 'Mara Lind <mara@example.com>'})"), 'Mara Lind')
        self.assertEqual(said("who({author: 'A. One, B. Two, C. Three and 4 others'})"), 'A. One, B. Two, C. Three and 4 others')
        self.assertEqual(said("who({author: 'A. One, B. Two, C. Three, D. Four'})"), 'A. One and others')
        self.assertEqual(said('who({author: null})'), '')
        self.assertEqual(said("detail({title: 'All of it', text: 'All of it.'})"), '')
        self.assertEqual(said("detail({title: 'Three questions we ask be…', text: 'Three questions we ask before lunch'})"), '…before lunch')
        self.assertEqual(said("detail({title: 'Three questions…', text: 'Three questions we ask'})"), '…we ask')
        self.assertEqual(said("detail({title: 'Bees', text: 'Bees are back.'})"), 'Bees are back.')
        self.assertEqual(said('ago(new Date(Date.now() - 2 * 864e5).toISOString())'), '2 days ago')

    def test_new_stories_wait_until_the_reader_asks(self):
        hold = {'on': True}
        page = self.open(SAMPLES[0], lambda data: dict(data, feed=data['feed'][:1] if hold['on'] else data['feed'],
                                                       host=dict(data['host'], refresh=True)))
        self.assertEqual(page.locator('[data-part="story"]').count(), 1)
        hold['on'] = False
        page.route('**/refresh', lambda route: route.fulfill(json={'running': False, 'last': None}))
        page.locator('[data-part="refresh"]').click()
        page.wait_for_selector('[data-part="new"]:not([hidden])')
        self.assertEqual(page.locator('[data-part="story"]').count(), 1)
        page.locator('[data-part="new"]').click()
        self.assertEqual(page.locator('[data-part="story"]').count(), 2)

    def test_what_floats_over_a_whole_window_layout_takes_its_colours(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'template.html'
            path.write_text('<style>:root{color-scheme:light dark}body{background:light-dark(#faf0dc,#221a14);color:light-dark(#301c10,#eee0cc)}</style>'
                            '<script>Attention.interface((feed, page) => { page.textContent = feed.title }, { bare: true })</script>')
            page = self.open(path)
            read = "s => { const c = getComputedStyle(document.querySelector(s)); return [c.backgroundColor, c.color] }"
            for scheme, ground in (('light', 'rgb(250, 240, 220)'), ('dark', 'rgb(34, 26, 20)')):
                page.emulate_media(color_scheme=scheme)
                page.wait_for_timeout(100)
                self.assertEqual(page.evaluate(read, '[data-part=bar]'), page.evaluate(read, 'body'))
                self.assertEqual(page.evaluate(read, 'body')[0], ground)
            self.assertFalse(self.errors)

    def test_a_broken_interface_still_shows_the_stories(self):
        for name, text in (('throws', '<script>Attention.interface(() => { nothing.here(); });</script>'),
                           ('does not parse', '<script>Attention.interface((</script>'),
                           ('never starts', '<p>Hello</p>'),
                           ('unknown piece', '<script>Attention.interface((f, p) => p.append(Attention.story(f.stories[0], ["poster"])));</script>')):
            with self.subTest(name):
                page = self.open(self.written(text))
                page.wait_for_selector('[data-part="broken"]')
                self.assertEqual(page.locator('[data-part="story"]').count(), 2)


if __name__ == '__main__':
    unittest.main()
