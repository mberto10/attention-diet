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
  const doc = p => ({ collection: c => list(p + "/" + c), set: d => __set(p, d), delete: () => __delete(p) });
  const list = c => ({ doc: i => doc(c + "/" + i), get: () => rows(c), onSnapshot: next => { const look = async () => next(await rows(c)); look(); const id = setInterval(look, 500); return () => clearInterval(id); } });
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
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()

    def claude(self, prompt, options):
        self.asked.append(options)
        if options.get('webSearch'):
            today = time.strftime('%Y-%m-%d')
            return [{'url': 'https://a.example.com/rust', 'title': 'Rust compiler, faster', 'published': today, 'text': 'How rust got faster.'},
                    {'url': 'https://b.example.com/cars', 'title': 'New cars', 'published': today, 'text': 'Cars.'}]
        if options.get('modelTier') == 'quick':
            return judged(prompt)
        if 'You set up a personal' in prompt:
            return {'say': 'Here is a draft.', 'draft': DRAFT}
        return {'say': 'Rust can go.', 'change': {'kind': 'rules', 'reason': 'no rust', 'patch': [{'op': 'remove', 'path': '/classifiers/mine/interests/0'}]}}

    def device(self, width=1200):
        """The page on one device; every device has the same database."""
        context = self.browser.new_context(viewport={'width': width, 'height': 850})
        self.addCleanup(context.close)
        context.expose_function('__ask', self.claude)
        context.expose_function('__set', lambda path, data: self.store.__setitem__(path, data))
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

    def saved(self, name):
        rows = sorted((d for p, d in self.store.items() if p.startswith(FILES) and d['path'].endswith(name)), key=lambda d: d['i'])
        return ''.join(d['text'] for d in rows)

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
        page.locator('.post [data-a="rate"]').first.click()
        page.locator(f'.post button:has-text("{label}")').first.click()

    def comes_back(self, page):
        page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')

    def test_set_up_change_undo_and_reopen(self):
        page = self.set_up()
        page.click('#ask')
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
        files = {}
        for path, row in sorted(self.store.items(), key=lambda pair: pair[1].get('i', 0)):
            if path.startswith(FILES):
                files[row['path']] = files.get(row['path'], '') + row['text']
        host('restore', json.dumps(files).replace(reader, str(home)))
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
