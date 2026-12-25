"""The claude.ai page without a browser: its Python host, the computer's check, and the files a build makes. No network."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import helpers  # noqa: F401  private homes and the scripts folder
import page_build
import page_check
from page_support import DRAFT, NOW, ROOT, Host

sys.path.append(str(ROOT / 'page'))
import shelf  # noqa: E402

FOUND = [{'url': 'https://a.example.com/rust', 'title': 'Rust compiler, faster', 'published': '2027-01-14', 'text': 'How rust got faster.'},
         {'url': 'https://b.example.com/cars', 'title': 'New cars', 'published': '2027-01-14', 'text': 'Cars.'},
         {'url': 'http://user@c.example.com/', 'title': 'No link', 'published': '2027-01-14', 'text': ''},
         {'url': 'https://d.example.com/', 'title': 'No date', 'published': '', 'text': ''}]


class PageHost(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()

    def host(self, name='page', computer=False):
        host = Host(self.folder / name, computer)
        self.addCleanup(host.close)
        return host

    def page(self):
        host = self.host()
        host.run('create', {'draft': DRAFT})
        return host

    def moved(self, files, start, end):
        a, b = str(self.folder / start), str(self.folder / end)
        return json.loads(json.dumps(files).replace(a, b))

    def computer(self, page, titles):
        """A computer with the page's files, whose feed holds `titles`."""
        host = self.host('computer', computer=True)
        host('restore', json.dumps(self.moved(page('files'), 'page', 'computer')))
        host('serve', titles)
        return host

    def package(self, page, titles=('Rust 1.101', 'Holiday photos')):
        computer = self.computer(page, titles)
        before = computer('files')
        computer.run('check', {'search': False})
        return self.moved(computer('pack', before), 'computer', 'page')

    def change(self, host, exclude='Rumours'):
        change = {'kind': 'rules', 'patch': [{'op': 'add', 'path': '/classifiers/mine/exclude/-', 'value': exclude}]}
        return host.run('make_change', {'change': change, 'base': host.run('try_change', {'change': change})['base']})

    def rate(self, host, label, comment=''):
        row = host.run('route', {'method': 'GET', 'path': '/feed'})['feed'][0]
        host.run('route', {'method': 'POST', 'path': '/labels', 'body': {**{k: row[k] for k in ('key', 'list', 'run')}, 'label': label, 'comment': comment}})

    def shown(self, host):
        return sorted(row['title'] for row in host.run('route', {'method': 'GET', 'path': '/feed'})['feed'])


class Checks(PageHost):
    def test_a_check_asks_claude_and_shows_what_fits(self):
        page = self.page()
        got = page.step('check')
        self.assertEqual([job['list'] for job in got['need']['search']], ['mine.web.web'])
        done = page.run('check', search=FOUND)
        self.assertEqual((done['kept'], done['lists']['mine.web.web']['looked_at']), (1, 2))
        self.assertEqual(done['lists']['mine.feeds.blog']['reason'], 'Read by your computer')
        self.assertEqual(self.shown(page), ['Rust compiler, faster'])

    def test_a_step_that_needs_answers_or_fails_changes_nothing(self):
        page = self.page()
        before = page('files')
        self.assertIn('need', page.step('check'))
        self.assertEqual(page('files'), before)
        for name, args in (('create', {'draft': {**DRAFT, 'interests': []}}), ('make_change', {'change': {'kind': 'rules', 'patch': []}}),
                           ('route', {'method': 'GET', 'path': '/nothing'})):
            self.assertIn('error', page.step(name, args), name)
            self.assertEqual(page('files'), before, name)

    def test_answers_out_of_range_are_held_as_unanswered(self):
        page = self.page()
        page.step('check')
        page.step('found', {'key': 'mine.web.web', 'rows': FOUND, 'most': 12})
        for job in page.step('check')['need']['judge']:
            page.step('answered', {'jobs': job['jobs'], 'rows': [{'n': 0, 'x': 7}, 'words', None]})
        got = page.step('check')
        self.assertEqual(got['done']['kept'], 0)
        self.assertEqual(self.shown(page), [])

    def test_a_new_page_can_follow_sites_before_a_computer_ever_checked(self):
        host = self.host()
        turns = [{'who': 'reader', 'text': 'https://blog.example.com/feed.xml'}]
        self.assertIn('address of an RSS or Atom feed', host.run('talk', {'turns': turns}))
        host.run('create', {'draft': {**DRAFT, 'streams': DRAFT['streams'][:1]}})
        self.assertIn('/coverage_threads/feeds/lists/NAME', host.run('talk', {'turns': turns}))
        self.assertEqual((host.run('facts')['sites'], self.host('other').run('facts')['sites']), (0, 0))
        host.run('make_change', {'change': (change := {'kind': 'rules', 'patch': [{'op': 'add', 'path': '/coverage_threads/feeds', 'value': {'source': 'feed', 'lists': {
            'blog': {'fetch': {'url': ['https://blog.example.com/feed.xml'], 'window_days': 7, 'max': 12}, 'classify': 'mine', 'keep': {'threshold': 0.6}}}}}]}),
            'base': host.run('try_change', {'change': change})['base']})
        self.assertEqual((host.run('facts')['sites'], host.run('facts')['helper']), (1, None))

    def test_the_next_check_asks_again_what_was_not_answered(self):
        page = self.page()
        page.step('check')
        page.step('found', {'key': 'mine.web.web', 'rows': FOUND, 'most': 12})
        for job in page.step('check')['need']['judge']:
            page.step('answered', {'jobs': job['jobs'], 'rows': None})
        self.assertEqual(page.step('check')['done']['kept'], 0)
        page('fresh')
        self.assertEqual(page.run('check', search=FOUND, now=NOW + 60)['kept'], 1)

    def test_a_look_is_undone_by_its_own_card_only(self):
        page = self.page()
        first = page.run('facts')['theme']
        cards = [page.run('make_change', {'change': {'kind': 'look', 'theme': {**first, 'name': name, 'id': name}, 'mode': 'dark'}})['undo'] for name in ('dawn', 'dusk')]
        self.assertIn('Another look', page.step('undo', {'what': cards[0]})['error'])
        page.run('undo', {'what': cards[1]})
        self.assertEqual(page.run('facts')['theme']['id'], 'dawn')
        page.run('undo', {'what': cards[0]})
        self.assertEqual(page.run('facts')['theme']['id'], first['id'])

    def test_the_feed_page_hands_requests_to_the_conversation(self):
        html = self.page().run('page')
        self.assertIn('window.attentionAsk', html)

    def test_a_change_is_tried_made_and_undone(self):
        page = self.page()
        page.run('check', search=FOUND)
        change = {'kind': 'rules', 'reason': 'no rust', 'patch': [{'op': 'remove', 'path': '/classifiers/mine/interests/0'}]}
        before = page('files')
        self.assertEqual([row['title'] for row in page.run('try_change', {'change': change})['would_leave']], ['Rust compiler, faster'])
        self.assertEqual(page('files'), before)
        base = page.run('try_change', {'change': change})['base']
        made = page.run('make_change', {'change': change, 'base': base})
        after = page('files')
        self.assertIn('rules have changed', page.step('make_change', {'change': change, 'base': base})['error'])
        self.assertEqual(page('files'), after, 'the same card again would have removed another subject')
        page.run('check', {'search': False}, now=NOW + 60)
        self.assertEqual(self.shown(page), [])
        page.run('undo', {'what': made['undo']}, now=NOW + 120)
        page.run('check', {'search': False}, now=NOW + 180)
        self.assertEqual(self.shown(page), ['Rust compiler, faster'])


class Packages(PageHost):
    def test_a_package_brings_its_stories_once(self):
        page = self.page()
        package = self.package(page)
        self.assertEqual(page.run('take_in', {'package': package}), {'already': False, 'kept': 1, 'read': 2})
        self.assertEqual(self.shown(page), ['Rust 1.101'])
        once = page('files')
        self.assertTrue(page.run('take_in', {'package': package})['already'])
        self.assertEqual(page('files'), once)

    def test_ratings_and_rules_made_during_the_check_stay(self):
        page = self.page()
        page.run('check', search=FOUND)
        package = self.package(page)
        self.rate(page, 'like')
        self.change(page)
        kept = {path: text for path, text in page('files').items() if path.endswith(('labels.jsonl', 'contracts/mine.json'))}
        self.assertEqual(len(kept), 2)
        page.run('take_in', {'package': package})
        after = page('files')
        self.assertEqual({path: after[path] for path in kept}, kept)
        self.assertEqual(self.shown(page), ['Rust 1.101', 'Rust compiler, faster'])

    def test_a_package_that_does_not_belong_here_changes_nothing(self):
        page = self.page()
        good = self.package(page)
        before = page('files')
        state = good['state']
        for name, bad in {'a path as its id': {**good, 'id': '../../x'}, 'another feed': {**good, 'state': {**state, 'run': {'id': 'other'}}},
                          'a feed set up anew': {**good, 'feed': 1},
                          'no lists': {**good, 'state': {k: v for k, v in state.items() if k != 'lists'}}, 'a newer format': {**good, 'format': 2}}.items():
            self.assertIn('error', page.step('take_in', {'package': bad}), name)
            self.assertEqual(page('files'), before, name)

    def test_a_computer_cannot_pack_a_change_to_the_rules(self):
        computer = self.computer(self.page(), ['Rust 1.101'])
        before = computer('files')
        computer.run('check', {'search': False})
        self.change(computer)
        with self.assertRaisesRegex(ValueError, 'belong to the page'):
            computer('pack', before)


class Devices(PageHost):
    def setUp(self):
        super().setUp()
        self.database = {}
        self.desk = self.page()
        self.desk.run('check', search=FOUND)
        self.save(self.desk)
        self.phone = self.host('phone')
        self.assertTrue(self.phone('shelf_open', self.rows('phone')))

    def rows(self, name):
        return json.dumps(self.moved(list(self.database.values()), 'page', name))

    def save(self, host, over=False):
        docs = self.moved(json.loads(host('shelf_save', over)), 'phone', 'page')
        self.database.update(dict(docs))
        if docs:
            host('shelf_written', docs[-1][1]['id'])

    def sync(self, host):
        return json.loads(host('shelf_sync', self.rows('phone' if host is self.phone else 'page')))

    def labels(self, host):
        return sorted(json.loads(line)['label'] for path, text in host('files').items() if path.endswith('labels.jsonl') for line in text.splitlines())

    def excluded(self, host):
        return next(json.loads(text)['classifiers']['mine']['exclude'] for path, text in host('files').items() if path.endswith('attention-diet/contracts/mine.json'))

    def test_ratings_checks_and_rules_of_both_are_kept(self):
        self.rate(self.phone, 'like')
        self.phone.run('check', now=NOW + 60, search=[{**FOUND[0], 'url': 'https://a.example.com/bread', 'title': 'Bread at altitude', 'text': 'A bread test.'}])
        self.rate(self.desk, 'dislike')
        self.change(self.desk)
        self.save(self.phone)
        self.save(self.desk)
        for host in (self.desk, self.phone):
            self.assertEqual(self.sync(host), {'new': True, 'rules_lost': False})
            self.assertEqual(self.labels(host), ['dislike', 'like'])
            self.assertEqual(self.excluded(host), ['Shop offers', 'Rumours'])
            self.assertEqual(self.shown(host), ['Bread at altitude', 'Rust compiler, faster'])
            self.assertEqual(self.sync(host), {'new': False})
        self.assertEqual(json.loads(self.desk('shelf_save')), [])

    def test_a_rating_not_saved_yet_survives_what_the_other_saved(self):
        self.rate(self.phone, 'like')
        self.save(self.phone)
        self.rate(self.desk, 'dislike')
        self.sync(self.desk)
        self.assertEqual(self.labels(self.desk), ['dislike', 'like'])
        self.save(self.desk)
        self.sync(self.phone)
        self.assertEqual(self.labels(self.phone), ['dislike', 'like'])

    def test_of_two_changes_of_the_rules_the_first_saved_stays_and_the_other_is_told(self):
        self.change(self.phone, 'Rumours')
        late = self.change(self.desk, 'Adverts')
        self.rate(self.desk, 'like')
        self.save(self.phone)
        self.save(self.desk)
        self.assertFalse(self.sync(self.phone)['rules_lost'])
        self.rate(self.phone, 'dislike')
        self.save(self.phone)  # the phone has already settled it when the desk looks
        self.assertTrue(self.sync(self.desk)['rules_lost'])
        for host in (self.desk, self.phone):
            self.assertEqual(self.excluded(host), ['Shop offers', 'Rumours'])
        self.assertIn('no longer part', self.desk.step('undo', {'what': late['undo']})['error'])
        self.assertEqual(self.excluded(self.desk), ['Shop offers', 'Rumours'])

    def test_starting_over_ends_the_feed_everywhere(self):
        package = self.package(self.desk)
        self.rate(self.phone, 'like')
        self.save(self.desk, over=True)
        self.save(self.phone)  # it did not know yet
        self.assertEqual(self.sync(self.phone), {'started_over': True})
        fresh = self.host('fresh')
        self.assertFalse(fresh('shelf_open', self.rows('fresh')))
        fresh.run('create', {'draft': DRAFT})
        self.assertIn('another feed', fresh.step('take_in', {'package': self.moved(package, 'page', 'fresh')})['error'])


CHECK = '''
import json, sys
sys.path[:0] = [{scripts!r}, {tests!r}]
import page_check, page_support
def ask(prompt):
    asked.append(prompt)
    return None if len(asked) == 1 else page_support.judged(prompt)  # the first call fails once
asked = []
load = page_check.load_host
def load_host(home):
    host = load(home)
    import feed, time
    feed.download = lambda url, opener=None: reads.append(url) or page_support.feed_xml('Rust 1.101', 'Holiday photos', now=time.time())
    return host
reads = []
page_check.load_host = load_host
package, done = page_check.check(json.load(sys.stdin), 3, ask)
print(json.dumps([package, done, len(asked), reads]))
'''


class Computer(PageHost):
    def test_a_whole_check_from_the_saved_documents(self):
        page = self.page()
        saved = json.loads(json.dumps(page('files')).replace(str(self.folder / 'page'), page_check.PAGE_HOME))
        kept = shelf.Shelf()
        docs = kept.save(saved)
        text = '\n'.join(json.dumps({'id': str(n), 'data': row}) for n, row in enumerate(reversed(docs)))
        self.assertEqual(page_check.assembled(page_check.documents(text)), (saved, 0))
        code = CHECK.format(scripts=str(ROOT / 'scripts'), tests=str(ROOT / 'tests'))
        own = self.folder / 'own'  # the profile of whoever runs the check stays out of it, however it is set
        for names in (('XDG_CONFIG_HOME', 'XDG_STATE_HOME'), ('ATTENTION_DIET_HOME', 'ATTENTION_DIET_STATE')):
            env = {k: v for k, v in os.environ.items() if k not in ('ATTENTION_DIET_HOME', 'ATTENTION_DIET_STATE')}
            env.update({name: str(own / name) for name in names})
            ran = subprocess.run([sys.executable, '-c', code], input=json.dumps(saved), capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(ran.returncode, 0, ran.stderr)
            self.assertFalse(own.exists())
        package, done, asked, reads = json.loads(ran.stdout)
        self.assertEqual((done['kept'], done['lists']['mine.feeds.blog']['looked_at'], done['notices'], len(reads)), (1, 2, [], 1))
        self.assertEqual((asked, package['feed']), (done['claude_calls'] + 1, 3))
        self.assertNotIn('mine.web.web', done['lists'])
        self.assertEqual((done['looked_at'], [s['title'] for s in done['stories']]), (2, ['Rust 1.101']))
        writes = page_check.write(package, self.folder / 'out')
        parts = [json.loads(Path(w['file_path']).read_text(encoding='utf-8')) for w in writes]
        self.assertTrue(all(re.fullmatch(r'data/users/me/feed/inbox/[\w-]+@\d+', w['path']) for w in writes))
        self.assertEqual(json.loads(''.join(p['text'] for p in parts)), package)

    def test_a_listing_in_several_files_or_a_folder(self):
        for n in range(2):
            (self.folder / f'{n}.json').write_text(json.dumps({'id': str(n), 'data': {'path': 'a', 'i': n, 'count': 2, 'text': str(n)}}), encoding='utf-8')
        rows = page_check.saved_rows([self.folder / '0.json', self.folder / '1.json'])
        self.assertEqual([row['i'] for row in rows], [0, 1])
        self.assertEqual(page_check.saved_rows([self.folder]), rows)

    def test_without_claude_nothing_is_read(self):
        with patch.dict(page_check.OWN, {'PATH': '', 'CLAUDE_CODE_EXECPATH': ''}):
            with self.assertRaisesRegex(ValueError, 'Install Claude Code'):
                page_check.command()
            with self.assertRaisesRegex(ValueError, 'Install Claude Code'):
                page_check.judge('a question', page_check.claude)  # not held as an unanswered story
        with patch.dict(page_check.OWN, {'PATH': '', 'CLAUDE_CODE_EXECPATH': '/app/claude'}):
            self.assertEqual(page_check.command(), '/app/claude')

    def test_a_page_without_a_feed_is_told_so(self):
        with self.assertRaisesRegex(ValueError, 'no feed yet'):
            page_check.check({})


class Build(helpers.Homes):
    URL = 'https://claude.ai/artifact/Abc123'

    def setUp(self):
        super().setUp()
        self.folder = Path(self.tmp.name).resolve() / 'build'
        self.folder.mkdir()
        data = {name: name.encode() for name in page_build.PYTHON}
        self.published = patch.dict(page_build.PYTHON, {name: hashlib.sha256(value).hexdigest() for name, value in data.items()})
        self.fetch = lambda url: data[url.rsplit('/', 1)[1]]

    def test_a_page_is_remembered_and_then_gets_only_what_changed(self):
        with self.published:
            self.assertEqual(page_build.show(), {'url': None})
            first = page_build.build(self.folder / 'one', fetch=self.fetch)
            self.assertEqual((first['url'], len(first['files']), first['remove']), (None, 8, []))
            self.assertTrue(all(Path(f['path']).is_file() for f in first['files']))
            page_build.created(self.URL, self.folder / 'one', 'v1')
            self.assertEqual(page_build.show(), {'url': self.URL, 'version': 'v1', 'current': True})
            again = page_build.build(self.folder / 'two', fetch=None)
            self.assertEqual((again['url'], again['files']), (self.URL, []))
            with patch.object(page_build, 'plugin', lambda: {'scripts/new.py': ''}):  # the plugin was updated
                self.assertFalse(page_build.show()['current'])
                with self.assertRaisesRegex(ValueError, 'build again'):
                    page_build.created(self.URL, self.folder / 'two')
                self.assertEqual([f['as'] for f in page_build.build(self.folder / 'two', fetch=None)['files']], ['plugin.json'])
                page_build.created(self.URL, self.folder / 'two')
                self.assertTrue(page_build.show()['current'])
            self.assertEqual(len(page_build.build(self.folder / 'three', fetch=self.fetch, everything=True)['files']), 8)
            with self.assertRaisesRegex(ValueError, 'remembers another page'):
                page_build.created(self.URL + 'x', self.folder / 'three')
            with self.assertRaisesRegex(ValueError, 'build again'):  # another page has none of the files yet
                page_build.created(self.URL + 'x', self.folder / 'two', replace=True)
            self.assertEqual(page_build.show()['url'], self.URL)
            self.assertEqual(page_build.created(self.URL + 'x', self.folder / 'three', replace=True)['url'], self.URL + 'x')

    def test_only_a_link_to_a_page_is_remembered(self):
        for url in ('https://example.com/artifact/a', 'claude.ai/artifact/a', self.URL + '?x=1'):
            with self.assertRaisesRegex(ValueError, 'own link'):
                page_build.created(url, self.folder)

    def test_the_plugin_files_hold_what_the_page_runs(self):
        packed = page_build.plugin()
        for name in ('scripts/pipeline.py', 'interfaces/feed/template.html', 'interfaces/catalog.json', 'presets/catalog.json', 'sources/feed.json'):
            self.assertIn(name, packed)
        self.assertFalse([name for name in packed if '__pycache__' in name or '\\' in name])

    def test_only_the_published_python_is_accepted(self):
        with self.assertRaisesRegex(ValueError, 'not the published file'):
            page_build.python(self.folder / 'out', fetch=lambda url: b'something else')
        self.assertEqual(list((self.folder / 'out').iterdir()), [])
        with self.assertRaisesRegex(ValueError, 'has no'):
            page_build.build(self.folder / 'out', have=self.folder)

    def test_the_page_and_its_files_name_one_version(self):
        script = (ROOT / 'page' / 'app.js').read_text(encoding='utf-8')
        self.assertIn(f'/pyodide/v{page_build.VERSION}/full/', script)


if __name__ == '__main__':
    unittest.main()
