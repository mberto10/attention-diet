"""A theme's colours and type in every interface, and one choice per view."""
from contextlib import redirect_stdout
from datetime import datetime, timezone
from io import StringIO
import json
import re
import threading
import urllib.request
from unittest.mock import patch

from helpers import Homes, common, contract_api, views
import interfaces
import presets
import themes
from test_interfaces import record, view

LOOK = {'theme': 'folio', 'paper': '#fbf8f0', 'night': '#1d1b18'}


def pages():
    """Every page an interface writes itself: all but the live feed and its Artifact, which apply themes in the browser."""
    for ident, entry in interfaces.catalog().items():
        for page in entry['pages']:
            if page['template'] != 'plugin:feed' and entry.get('themes', True):
                yield ident, view(ident, page['target'], page.get('feedback', True))


class PageThemeTests(Homes):
    def command(self, *args):
        output = StringIO()
        with patch('sys.argv', ['themes.py', *args]), redirect_stdout(output):
            themes.main()
        return json.loads(output.getvalue())

    def test_every_page_takes_a_chosen_theme_and_keeps_its_own_look_without_one(self):
        for ident, doc in pages():
            with self.subTest(interface=ident, target=doc['target'], feedback=doc['feedback']['enabled']):
                themes.store('page', None)
                now = datetime(2027, 1, 15, 9, tzinfo=timezone.utc)
                plain = views.render(doc, [record()], now=now)
                self.assertNotIn('data-theme-id', plain)
                themes.select({'id': 'timeline', 'mode': 'dark'})  # the default for live feeds leaves pages alone
                self.assertEqual(plain, views.render(doc, [record()], now=now))
                themes.select({'id': 'folio', 'mode': 'system'}, 'page')
                html = views.render(doc, [record()])
                self.assertIn('<style data-theme-id="folio">', html)
                self.assertIn('--bg:' + LOOK['paper'], html)
                self.assertIn('--paper:' + LOOK['night'], html)
                self.assertIn('<html lang="en">', html)
                self.assertGreater(html.index('data-theme-id'), html.index('</style>'))  # after the page's own, so it wins
                themes.select({'id': 'folio', 'mode': 'dark'}, 'page')
                self.assertIn('<html lang="en" data-theme="dark">', views.render(doc, [record()]))
                for left in ('$theme', '$scheme', '$fonts'):
                    self.assertNotIn(left, html + plain)

    def test_a_theme_names_every_colour_and_face_the_page_templates_use(self):
        style = themes.page_style(themes.resolve('index')[1])
        given = set(re.findall(r'--([a-z0-9-]+):', style))
        for path in sorted((common.PLUGIN / 'interfaces').glob('*/template.html')):
            text = interfaces.template_text(path)
            if '$theme' not in text:
                continue
            with self.subTest(template=path.parent.name):
                root = re.search(r':root\{(.*?)\}', text, re.S).group(1)
                colours = set(re.findall(r'--([a-z0-9-]+):#', root)) | set(re.findall(r'--(serif|sans|display|text|label):', root))
                self.assertTrue(colours)
                self.assertLessEqual(colours, given)

    def test_small_type_stays_readable_in_every_bundled_theme(self):
        for design in themes.library(local=False)['items']:
            blocks = re.findall(r'color-scheme:[^}]*', themes.page_style(design))
            self.assertEqual(len(blocks), 3)
            for block in blocks:
                colour = dict(re.findall(r'--([a-z0-9-]+):(#[0-9a-f]{6})', block.lower()))
                for ink in ('ink', 'ink2', 'muted', 'accent'):
                    for ground in ('paper', 'card'):
                        with self.subTest(theme=design['id'], ink=ink, ground=ground):
                            self.assertGreaterEqual(themes.contrast(colour[ink], colour[ground]), 4.5)

    def test_each_view_keeps_its_own_choice_beside_the_default(self):
        for ident in ('one', 'two'):
            common.write_json(contract_api.path_for('view', ident), dict(view('newspaper'), id=ident))
        self.command('use', 'index')
        self.assertEqual(self.command('use', 'folio', '--view', 'one', '--mode', 'dark'), {'id': 'folio', 'mode': 'dark', 'view': 'one'})
        self.assertEqual(themes.library(view_id='one')['id'], 'folio')
        self.assertEqual((themes.library(view_id='two')['id'], themes.library()['id']), ('index', 'index'))
        self.command('use', 'desk')
        self.assertEqual(themes.library(view_id='one')['id'], 'folio')
        self.command('reset', '--view', 'one')
        self.assertIsNone(themes.chosen('one'))
        self.assertEqual(common.read_json(self.home / 'appearance.json'), {'id': 'desk', 'mode': 'system'})
        with self.assertRaisesRegex(ValueError, 'not installed'):
            self.command('use', 'folio', '--view', 'absent')

    def test_a_damaged_choice_or_missing_theme_leaves_the_page_its_own_look(self):
        for broken in ([], {'views': []}, {'views': {'page': 'folio'}}, {'views': {'page': {'id': 'gone', 'mode': 'dark'}}},
                       {'views': {'page': {'id': 'folio', 'mode': 'blue'}}}):
            with self.subTest(broken=broken):
                common.write_json(self.home / 'appearance.json', broken)
                self.assertNotIn('data-theme-id', views.render(view('newspaper'), [record()]))

    def test_your_own_template_takes_a_theme_only_where_it_places_it(self):
        own = {k: v for k, v in view('list').items() if k != 'interface'}
        own.update(template='custom', template_path='mine.html')
        path = self.home / 'views' / 'mine.html'
        path.parent.mkdir(parents=True)
        path.write_text('<html><script id="attention-data">$data</script></html>')
        common.write_json(contract_api.path_for('view', 'page'), own)
        with self.assertRaisesRegex(ValueError, r'without \$theme'):
            self.command('use', 'folio', '--view', 'page')
        path.write_text('<html$scheme><style></style>$theme<script id="attention-data">$data</script></html>')
        self.command('use', 'folio', '--view', 'page')
        self.assertIn('data-theme-id="folio"', views.render(own, [record()]))

    def test_an_artifact_feed_carries_only_the_theme_chosen_for_it(self):
        for ident in ('mine', 'private'):
            self.command('new', ident)
        self.command('use', 'private')
        themes.select({'id': 'mine', 'mode': 'light'}, 'page')
        html = views.render(view('feed', 'artifact'), [])
        appearance = json.loads(html.split('id="appearance-data">')[1].split('</script>')[0])
        self.assertEqual((appearance['id'], appearance['mode']), ('mine', 'light'))
        self.assertNotIn('private', html)

    def test_adopt_sets_the_theme_for_the_new_feed_and_its_page_only(self):
        with patch('sys.argv', ['start.py', 'adopt', 'builder', '--page', 'newspaper', '--theme', 'folio', '--yes', '--no-serve']), \
                patch('presets.keys.require_working'), \
                patch('presets.pipeline.refresh', return_value={'notices': []}), redirect_stdout(StringIO()):
            presets.main()
        self.assertEqual(set(common.read_json(self.home / 'appearance.json')['views']), {'builder', 'builder-feed'})
        self.assertEqual(themes.library()['id'], 'timeline')
        self.assertIn('data-theme-id="folio"', views.render(contract_api.load('view', 'builder'), []))

    def preview(self, *args):
        """What `start.py preview` serves on its first load, and after an action taken while it is open."""
        shown = []

        def run(server, launch=False):
            threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
            try:
                with urllib.request.urlopen(f'http://127.0.0.1:{server.server_address[1]}/') as response:
                    shown.append((response.read().decode(), response.headers['Content-Security-Policy']))
            finally:
                server.shutdown()
                server.server_close()

        with patch('sys.argv', ['start.py', 'preview', *args, '--no-browser']), patch('presets.feed_server.run_server', run):
            presets.main()
        return shown[0]

    def test_every_preset_previews_in_every_interface_and_theme_and_leaves_nothing_behind(self):
        titles = {name: json.loads((presets.ROOT / name / 'preview.json').read_text())[0]['title'] for name in presets.bundled()}
        designs = [t['id'] for t in themes.library(local=False)['items']]
        for name, title in titles.items():
            for page in presets.pages():
                for design in designs:
                    with self.subTest(preset=name, page=page, theme=design):
                        html, policy = self.preview(name, '--page', page, '--theme', design, '--mode', 'dark')
                        self.assertIn(title, html)
                        self.assertIn(f'data-theme-id="{design}"', html)
                        self.assertIn('<html lang="en" data-theme="dark">', html)
                        self.assertIn('Preview with fictional stories', html)
                        self.assertIn('font-src data:', policy)
                        self.assertNotIn('connect-src', policy)
            html, _ = self.preview(name, '--theme', 'folio')  # without --page: the live feed
            self.assertIn('id="appearance-data"', html)
        self.assertNotIn('data-theme-id', self.preview('builder', '--page', 'newspaper')[0])  # its own look
        self.assertFalse(self.home.exists() or self.state.exists())

    def test_an_edited_theme_shows_when_the_page_is_loaded_again(self):
        self.command('new', 'mine', '--from', 'folio')
        path, design = themes.resolve('mine')
        with presets.sandbox():
            themes.preview(path, 'system', ('builder',))
            state = presets.preview(presets.bundled()['builder'], 'briefing')
            before = presets.preview_page(state)
            common.write_json(path, dict(design, light=dict(design['light'], background='#fff8e7')))
            self.assertNotIn('#fff8e7', before)
            self.assertIn('#fff8e7', presets.preview_page(state, 'mine'))
            common.write_json(path, dict(design, light=dict(design['light'], text='#fbf8f0')))
            page = presets.preview_page(state, 'mine')
            self.assertIn('The theme mine cannot be shown yet: light.text needs at least 4.5:1 contrast', page)
            self.assertNotIn('data-theme-id', page)

    def test_options_that_do_not_fit_are_refused(self):
        for args, message in ((['open', 'builder', '--page', 'list'], '--interface is for'), (['preview', 'builder', '--mode', 'dark'], 'goes with --theme')):
            with self.subTest(args=args), patch('sys.argv', ['start.py', *args]), self.assertRaisesRegex(ValueError, message):
                presets.main()
