"""Interfaces of your own: made, listed, checked, previewed and switched to by ID, like the plugin's."""
from contextlib import redirect_stdout
from io import StringIO
import json
from unittest.mock import patch

from helpers import common, contract_api, views
import interface_check
import interface_samples
import interfaces
import presets
import start
import themes
from test_browser import sync_playwright
from test_one_at_a_time import Reading


class OwnInterfaceTests(Reading):
    def command(self, *args):
        out = StringIO()
        with patch('sys.argv', ['start.py', 'interface', *args]), redirect_stdout(out):
            start.main()
        return json.loads(out.getvalue())

    def test_one_is_made_listed_used_and_put_back(self):
        made = self.command('new', 'sunday', '--from', 'posters', '--name', 'My Sunday')
        listed = self.command('list')
        self.assertEqual((listed['sunday']['name'], listed['sunday']['yours'], listed['sunday']['themes']), ('My Sunday', True, False))
        self.assertFalse(listed['posters']['yours'])
        self.assertEqual(self.command('use', 'sunday', '--view', 'feed')['before'], 'one-at-a-time')
        view = contract_api.load('view', 'feed')
        self.assertEqual(interfaces.name_of(interfaces.wired(view)), 'sunday')
        self.assertEqual(str(views.template_path(view)), made['layout'])
        server = self.server()
        self.addCleanup(server.server_close)
        self.assertIn('Posters: a wall with no gaps', server.feed.page())
        with self.assertRaisesRegex(ValueError, 'brings its own look'):
            themes.view_for('feed')

    def test_a_copy_of_your_own_brings_its_files(self):
        interfaces.new('first')
        (interfaces.folder('first') / 'type.woff2').write_bytes(b'font')
        interfaces.new('second', 'first')
        self.assertTrue((interfaces.folder('second') / 'type.woff2').is_file())
        self.assertEqual(interfaces.own('second')['name'], 'Second')

    def test_a_font_the_plugin_renamed_still_reaches_a_layout_made_before(self):
        before, now = (interfaces.with_assets(f'url(plugin:newspaper/fonts/{name}.woff2)', '.') for name in ('plex-sans', 'attention-sans'))
        self.assertTrue(now.startswith('url(data:font/woff2;base64,'))
        self.assertEqual(before, now)

    def test_what_cannot_be_made_or_used_is_refused_in_plain_words(self):
        interfaces.new('mine')
        for args, message in ((('posters',), 'already exists'), (('mine',), 'already exists'), (('../x',), 'Not an interface ID'),
                              (('other', 'newspaper'), 'not a layout'), (('other', 'nowhere'), 'Unknown interface')):
            with self.subTest(args), self.assertRaisesRegex(ValueError, message):
                interfaces.new(*args)
        (interfaces.folder('mine') / 'layout.html').unlink()
        self.assertNotIn('mine', interfaces.known())
        with self.assertRaisesRegex(ValueError, 'has no layout.html'):
            interfaces.use('mine', 'feed')
        self.assertEqual(contract_api.load('view', 'feed')['interface'], 'one-at-a-time')

    def test_the_layout_is_read_before_it_is_drawn(self):
        for text, message in (('<html></html>', 'whole page'), ('<p>Hi</p>', 'never calls'), ('<script src="https://x.com/a.js"></script>', 'loads a script'),
                              ('<style>@import "a.css"</style>', 'stylesheet'), ('<style>b{background:url("https://x.com/a.png")}</style>', 'from the network'),
                              ('<script>fetch("/labels")</script>', 'requests of its own')):
            with self.subTest(message):
                self.assertIn(message, ' '.join(interface_check.read(text)))
        for name in ('posters', 'running', 'museum', 'playbill'):
            self.assertEqual(interface_check.read(interfaces.layout_of(name).read_text()), [])

    def test_a_preview_shows_yours_from_its_own_home(self):
        made = interfaces.new('mine')
        with patch('sys.argv', ['start.py', 'preview', 'builder', '--interface', 'mine', '--stories', 'many', '--no-browser']), \
                patch('feed_server.serve') as serve:
            serve.side_effect = lambda run, view, **options: self.seen.append((contract_api.load('view', view), options))
            self.seen = []
            presets.main()
        view, options = self.seen[0]
        server = self.server()
        self.addCleanup(server.server_close)
        feed = server.feed
        feed.preview, feed.sample = 'x', interface_samples.nothing
        self.assertEqual(feed.saves(feed.set_seen)({'key': 'made-up'}), {'sample': True})  # a sample's marks are answered, not kept
        feed.sample = None
        with self.assertRaisesRegex(ValueError, 'Not a story'):
            feed.saves(feed.set_seen)({'key': 'made-up'})
        self.assertEqual(view['template_path'], made['layout'])
        self.assertIs(options['sample'], interface_samples.many)

    def test_a_layout_without_new_or_why_is_named(self):
        interfaces.new('mine')
        layout = interfaces.layout_of('mine')
        layout.write_text(layout.read_text().replace('item.fresh', 'false').replace('item.reason', '""'))
        notes = ' '.join(interface_check.check('mine')['notes'])
        self.assertIn('marks a new story', notes)
        self.assertIn('why a story is here', notes)

    def test_the_check_draws_the_starter_and_finds_what_is_wrong(self):
        interfaces.new('mine')
        shots = common.home() / 'shots'
        result = interface_check.check('mine', shots)
        self.assertEqual(result['problems'], [])
        if not sync_playwright or not result['pictures']:
            self.assertIn('Not drawn', ' '.join(result['notes']))
            return
        names = {p.stem for p in shots.glob('*.png')}
        self.assertLessEqual({'usual-1280-light', 'many-390-dark-further', 'none-1280-light', 'opened-1280', 'opened-390', 'new-1280'}, names)
        self.assertEqual(result['effort']['wide, 390 px']['items'], 71)
        self.assertEqual(result['notes'], [])
        layout = interfaces.layout_of('mine')
        good = layout.read_text()
        layout.write_text(good.replace('</style>', 'article{width:2000px}</style>').replace('"done"', '"snoozed"'))
        found = ' '.join(interface_check.check('mine')['problems'])
        self.assertIn('scrolls sideways', found)
        self.assertIn('Done on a request: no control found', found)
        layout.write_text(good.replace('item.title)', 'item.title.nothing.here)'))
        self.assertIn('This interface has an error', ' '.join(interface_check.check('mine')['problems']))
