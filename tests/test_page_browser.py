"""The claude.ai page in Chromium, under the limits claude.ai sets: scripts from its CDN, data only from the page's own files.

Needs Playwright with Chromium, the network for Pyodide's script, and Python's data files in the folder ATTENTION_PAGE_PYTHON
names (`python3 scripts/page_build.py python --out FOLDER`); without them these tests are skipped. Claude and the page's
database are stand-ins, the stories fictional.
"""
import http.server
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

import helpers  # noqa: F401
import page_build
import page_check
from page_support import DRAFT, Host, judged

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

PYTHON = os.environ.get('ATTENTION_PAGE_PYTHON')
LIMITS = ("default-src 'none'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' https://cdn.jsdelivr.net/pyodide/; "
          "style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'self'")
FILES, INBOX = 'data/users/u1/feed/files/', 'data/users/u1/feed/inbox/'
CLAUDE = '''(() => {
  const rows = async c => ({ docs: (await __list(c + "/")).map(x => ({ id: x.id, exists: true, data: () => x.data })), metadata: { fromCache: false } });
  const doc = p => ({ collection: c => list(p + "/" + c), set: async d => { while (d.kind === "save" && window.hold) await new Promise(done => setTimeout(done, 50)); await __set(p, d); await new Promise(done => setTimeout(done, window.lag || 0)); }, delete: () => __delete(p) });
  const list = c => ({ where: (key, _, value) => ({ onSnapshot: next => list(c).onSnapshot(found => next({ docs: found.docs.filter(x => x.data()[key] === value) })) }), doc: i => doc(c + "/" + i), get: () => rows(c), onSnapshot: next => { const look = async () => next(await rows(c)); look(); const id = setInterval(look, 500); return () => clearInterval(id); } });
  const sample = async () => {};
  sample.json = (prompt, options) => __ask(prompt, options || {});
  const all = { db: { doc }, user: { id: async () => "u1" }, sample };
  window.claude = { use: async name => all[name] ?? null };
})()'''


@unittest.skipUnless(sync_playwright and PYTHON, 'Playwright or ATTENTION_PAGE_PYTHON is missing')
class PageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.site = Path(folder.name).resolve() / 'site'
        page_build.build(cls.site, PYTHON)

        class Handler(http.server.SimpleHTTPRequestHandler):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, directory=str(cls.site), **kwargs)

            def end_headers(self):
                self.send_header('Content-Security-Policy', LIMITS)
                super().end_headers()

            def log_message(self, *args):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f'http://127.0.0.1:{server.server_address[1]}/'
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.store, self.asked, self.errors = {}, [], []
        self.refusal = 'the database cannot be reached'
        self.writes = None  # how many more the database takes, or None for any number
        self.delay = 0  # seconds Claude takes for a search
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()

    def claude(self, prompt, options):
        self.asked.append(options)
        if options.get('webSearch'):
            time.sleep(self.delay)
            today = time.strftime('%Y-%m-%d')
            return [{'url': 'https://a.example.com/rust', 'title': 'Rust compiler, faster', 'published': today, 'text': 'How rust got faster.'},
                    {'url': 'https://b.example.com/cars', 'title': 'New cars', 'published': today, 'text': 'Cars.'}]
        if options.get('modelTier') == 'quick':
            return judged(prompt)
        if 'You set up a personal' in prompt:
            return {'say': 'Here is a draft.', 'draft': DRAFT}
        if 'no adverts' in prompt:
            return {'say': 'Adverts can go.', 'change': {'kind': 'rules', 'reason': 'no adverts', 'patch': [{'op': 'add', 'path': '/classifiers/mine/exclude/-', 'value': 'Adverts'}]}}
        return {'say': 'Rust can go.', 'change': {'kind': 'rules', 'reason': 'no rust', 'patch': [{'op': 'remove', 'path': '/classifiers/mine/interests/0'}]}}

    def write(self, path, data):
        if '/log/' not in path and self.writes is not None:
            if not self.writes:
                raise RuntimeError(self.refusal)
            self.writes -= 1
        self.store[path] = data

    def device(self, width=1200):
        """The page on one device; every device has the same database."""
        context = self.browser.new_context(viewport={'width': width, 'height': 850})
        self.addCleanup(context.close)
        context.expose_function('__ask', self.claude)
        context.expose_function('__set', self.write)
        context.expose_function('__delete', lambda path: self.store.pop(path, None))
        context.expose_function('__list', lambda start: [{'id': p[len(start):], 'data': d} for p, d in list(self.store.items()) if p.startswith(start)])
        context.add_init_script(CLAUDE)
        page = context.new_page()
        page.on('pageerror', lambda error: self.errors.append(str(error)))
        page.on('console', lambda message: self.errors.append(message.text) if message.type == 'error' else None)
        page.goto(self.url)
        return page

    def stories(self, page, count):  # polled from here: the page's limits stop Playwright's own waiting
        self.eventually(lambda: page.locator('.post').count() == count, f'{count} stories', page, 60)

    def files(self):
        """What the database holds, read as a computer reads it."""
        return page_check.assembled([d for p, d in list(self.store.items()) if p.startswith(FILES)])[0]

    def saved(self, name):
        return ''.join(text for path, text in self.files().items() if path.endswith(name))

    def eventually(self, read, what, page=None, seconds=15):
        deadline = time.time() + seconds
        while not read():
            self.assertLess(time.time(), deadline, what)
            (page or self.page).wait_for_timeout(100)

    def set_up(self):
        page = self.page = self.device()
        page.fill('#wish', 'rust and bread')
        page.click('#send')
        page.click('#start:not([disabled])', timeout=60000)
        self.stories(page, 1)
        self.eventually(lambda: 'Rust compiler' in self.saved('traces.jsonl'), 'the first check is saved')
        return page

    def rate(self, page, label):
        button = page.locator(f'.post button:has-text("{label}")').first
        if not button.is_visible():
            page.locator('.post [data-a="rate"]').first.click()
        button.click()

    def comes_back(self, page):
        page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')

    def test_set_up_change_undo_and_reopen(self):
        page = self.set_up()
        page.click('#ask')
        page.locator('#ideas button:has-text("Follow a site")').wait_for(timeout=15000)
        self.assertIn('check my page', page.locator('#helper').inner_text())
        page.fill('#message', 'no more rust')
        page.click('#submit')
        page.locator('.card').wait_for(timeout=30000)
        self.assertIn('1 would leave your feed', page.locator('.card').inner_text())
        page.locator('.card button.go').click()
        page.locator('.card button:has-text("Undo")').wait_for(timeout=30000)
        self.stories(page, 0)
        page.locator('.card button:has-text("Undo")').click()
        page.locator('.card :text("Undone.")').wait_for(timeout=30000)
        self.stories(page, 1)
        self.page.wait_for_timeout(500)
        asked = len(self.asked)
        page.reload()
        self.stories(page, 1)
        self.assertEqual(len(self.asked), asked, 'opening asks Claude nothing')
        self.assertEqual(self.errors, [])

    def test_a_computers_stories_arrive_in_the_open_page(self):
        page = self.set_up()
        home, reader = self.folder / 'computer', '/home/reader'
        host = Host(home, computer=True)
        self.addCleanup(host.close)
        host('restore', json.dumps(self.files()).replace(reader, str(home)))
        host('serve', ['Rust 1.101', 'Holiday photos'], time.time())
        before = host('files')
        host.run('check', {'search': False}, now=time.time())
        package = host('pack', before)
        text = json.dumps(package).replace(str(home), reader)
        half = len(text) // 2
        self.store[INBOX + package['id'] + '@0'] = {'package': package['id'], 'i': 0, 'count': 2, 'text': text[:half]}
        page.wait_for_timeout(1200)
        self.assertNotIn('Rust 1.101', self.saved('traces.jsonl'), 'half a package is left alone')
        self.store[INBOX + package['id'] + '@1'] = {'package': package['id'], 'i': 1, 'count': 2, 'text': text[half:]}
        self.eventually(lambda: not [p for p in self.store if p.startswith(INBOX)], 'the package goes once its stories are saved')
        self.assertIn('Rust 1.101', self.saved('traces.jsonl'))
        page.reload()
        self.stories(page, 2)
        self.assertEqual(self.errors, [])

    def test_ratings_from_two_devices_are_all_kept(self):
        desk = self.set_up()
        phone = self.device(390)
        self.stories(phone, 1)
        self.rate(phone, 'More')
        self.eventually(lambda: '"like"' in self.saved('labels.jsonl'), 'the phone saves its rating')
        self.comes_back(desk)
        desk.wait_for_timeout(1500)
        self.rate(desk, 'Less')
        self.eventually(lambda: '"dislike"' in self.saved('labels.jsonl'), 'the desk saves its rating')
        self.assertIn('"like"', self.saved('labels.jsonl'), 'the rating from the phone is still there')
        self.assertEqual(self.errors, [])

    def test_saves_that_overlap_both_count(self):
        desk = self.set_up()
        phone = self.device(390)
        self.stories(phone, 1)
        phone.evaluate('window.hold = true')  # its parts arrive, the save itself only after the desk has saved
        self.rate(phone, 'More')
        phone.wait_for_timeout(1000)
        self.rate(desk, 'Less')
        self.eventually(lambda: '"dislike"' in self.saved('labels.jsonl'), 'the desk saves its rating')
        phone.evaluate('window.hold = false')
        both = lambda: '"like"' in self.saved('labels.jsonl') and '"dislike"' in self.saved('labels.jsonl')
        self.eventually(both, 'both ratings are kept')
        phone.wait_for_timeout(1500)  # each has seen the other's by now, and saves again
        self.rate(desk, 'More')
        self.eventually(lambda: self.saved('labels.jsonl').count('"like"') == 2, 'the next rating is saved')
        self.assertTrue(both())
        self.assertEqual(self.errors, [])

    def test_a_change_of_the_rules_that_lost_is_told(self):
        desk = self.set_up()
        phone = self.device(390)
        self.stories(phone, 1)
        for page, message in ((desk, 'no more rust'), (phone, 'no adverts')):
            page.click('#ask')
            page.fill('#message', message)
            page.click('#submit')
            page.locator('.card button.go').wait_for(timeout=30000)
        for page in (desk, phone):
            page.evaluate('window.hold = true')
            page.locator('.card button.go').click()
        desk.wait_for_timeout(3000)  # both have changed the rules and written the parts
        for page in (desk, phone):
            page.evaluate('window.hold = false')
        told = [page.locator('#alert:has-text("on another device")') for page in (desk, phone)]
        self.eventually(lambda: any(one.is_visible() for one in told), 'one of them is told')
        desk.wait_for_timeout(1500)
        self.assertEqual(sum(one.is_visible() for one in told), 1)
        loser = desk if told[0].is_visible() else phone
        rules = self.saved('attention-diet/contracts/mine.json')
        loser.locator('.card button:has-text("Undo")').click()
        loser.locator('.card :text("no longer part of your rules")').wait_for(timeout=30000)
        loser.wait_for_timeout(500)
        self.assertEqual(self.saved('attention-diet/contracts/mine.json'), rules, "the other device's change is not undone")

    def test_two_devices_that_save_at_once_both_count(self):
        desk = self.set_up()
        phone = self.device(390)
        self.stories(phone, 1)
        rate = """label => { const post = document.querySelector(".post"); post.querySelector('[data-a="rate"]').click();
                 setTimeout(() => [...post.querySelectorAll("button")].find(b => b.textContent.includes(label)).click(), 100); }"""
        desk.evaluate(rate, 'More')
        phone.evaluate(rate, 'Less')
        self.eventually(lambda: '"like"' in self.saved('labels.jsonl') and '"dislike"' in self.saved('labels.jsonl'), 'both ratings are kept')

    def test_a_rating_from_the_phone_survives_a_check_on_the_desk(self):
        desk = self.set_up()
        phone = self.device(390)
        self.stories(phone, 1)
        self.delay = 3
        desk.evaluate('void fetch("/refresh", { method: "POST" })')
        self.rate(phone, 'More')
        self.eventually(lambda: '"like"' in self.saved('labels.jsonl'), 'the phone saves its rating')
        self.comes_back(desk)
        desk.wait_for_timeout(5000)
        self.rate(desk, 'Less')
        self.eventually(lambda: '"dislike"' in self.saved('labels.jsonl'), 'the desk saves its rating')
        self.assertIn('"like"', self.saved('labels.jsonl'), 'the rating from the phone is still there')
        self.assertEqual(self.errors, [])

    def test_a_save_that_is_cut_short_changes_nothing(self):
        page = self.set_up()
        before = self.files()
        self.writes = 1  # the new part arrives, the save does not
        self.rate(page, 'More')
        page.locator('#alert:has-text("not saved yet")').wait_for(timeout=15000)
        self.assertEqual(self.files(), before)
        other = self.device(390)
        self.stories(other, 1)
        self.writes = None
        self.eventually(lambda: '"like"' in self.saved('labels.jsonl'), 'it is tried again')
        page.locator('#alert').wait_for(state='hidden', timeout=15000)

    def test_a_save_that_cannot_succeed_is_not_tried_for_ever(self):
        page = self.set_up()
        before, self.writes, self.refusal = self.files(), 1, 'quota_exceeded'
        self.rate(page, 'More')
        page.locator('#alert:has-text("is full")').wait_for(timeout=15000)
        kept = lambda: sorted(p for p in self.store if p.startswith(FILES))
        left = kept()
        page.wait_for_timeout(7000)
        self.assertEqual(kept(), left)
        self.assertEqual(self.files(), before)

    def test_a_feed_from_before_there_were_saves_opens_and_moves_over(self):
        page = self.set_up()
        files = self.files()
        page.context.close()
        self.store.clear()
        for n, (path, text) in enumerate(files.items()):
            name = path.replace('/home/reader/.', '', 1).replace('/', ':')
            self.store[f'{FILES}{name}@0'] = {'path': path, 'i': 0, 'count': 1, 'text': text}
        page = self.page = self.device()
        self.stories(page, 1)
        self.rate(page, 'More')
        self.eventually(lambda: any(row.get('kind') == 'save' for row in self.store.values()) and '"like"' in self.saved('labels.jsonl'), 'the next save is of the new kind')
        self.assertEqual({k: v for k, v in self.files().items() if k in files and not k.endswith('labels.jsonl')}, files)

    def test_start_over_on_one_device_is_seen_on_the_other(self):
        desk = self.set_up()
        phone = self.device(390)
        self.stories(phone, 1)
        phone.click('#ask')
        phone.locator('summary').get_by_text('Test log and start over').click()
        phone.evaluate('window.lag = 1500')  # its own save shows before the database confirms it
        phone.click('#again')
        phone.click('#again')
        phone.locator('#wish').wait_for(timeout=30000)
        self.assertEqual(self.files(), {})
        self.eventually(lambda: len([p for p in self.store if p.startswith(FILES)]) == 1, 'nothing of the feed is left', phone)
        desk.locator('#wish').wait_for(timeout=30000)
        self.assertEqual(self.files(), {})

    def test_a_missing_python_file_is_told(self):
        wasm = self.site / 'python' / 'pyodide.asm.wasm'
        wasm.rename(wasm.with_suffix('.away'))
        try:
            page = self.device()
            page.fill('#wish', 'rust')
            page.click('#send')
            page.locator('#say:has-text("pyodide.asm.wasm could not be read")').wait_for(timeout=30000)
        finally:
            wasm.with_suffix('.away').rename(wasm)


if __name__ == '__main__':
    unittest.main()
