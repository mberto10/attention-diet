"""Theme documents and profile boundaries. No accounts, private feeds or external requests."""
from contextlib import redirect_stdout
from io import StringIO
import json
from unittest.mock import patch

from helpers import Homes, common, example, views
import presets
import themes


class ThemeTests(Homes):
    def command(self, *args):
        output = StringIO()
        with patch('sys.argv', ['themes.py', *args]), redirect_stdout(output):
            themes.main()
        return json.loads(output.getvalue())

    def test_create_edit_apply_and_reset_without_a_contract(self):
        initial = self.command('list')
        self.assertEqual((initial['id'], initial['mode']), ('timeline', 'system'))
        self.assertEqual(list(initial['items']), ['timeline', 'aurora', 'cutout', 'desk', 'folio', 'gallery', 'index', 'swiss'])
        self.assertFalse(self.home.exists())
        path = self.home / 'themes' / 'weekend.json'
        self.assertEqual(self.command('new', 'weekend', '--from', 'folio'), {'file': str(path)})
        design = common.read_json(path)
        self.assertEqual(design['type']['font'], 'serif')
        design['type']['size'] = 18
        common.write_json(path, design)
        self.assertEqual(self.command('check', str(path))['id'], 'weekend')
        self.assertEqual(themes.library()['id'], 'timeline')
        self.command('use', 'weekend', '--mode', 'dark')
        self.assertEqual(themes.library()['items'][-1], design)
        self.assertEqual(themes.library()['own'], [design['id']])
        self.assertEqual(themes.library(local=False)['own'], [])
        self.assertEqual(common.read_json(self.home / 'appearance.json'), {'id': 'weekend', 'mode': 'dark'})
        self.command('use', 'timeline', '--mode', 'system')
        self.assertEqual(themes.library()['id'], 'timeline')
        self.assertFalse(self.state.exists())
        self.assertFalse((self.home / 'contracts').exists())

    def test_a_choice_can_be_taken_back_for_a_view_or_for_the_default(self):
        with self.assertRaises(ValueError):
            themes.undo()
        themes.select({'id': 'folio', 'mode': 'dark'})
        themes.select({'id': 'desk', 'mode': 'light'})
        themes.select({'id': 'index', 'mode': 'light'}, 'morning')
        self.assertEqual(themes.undo()['theme'], {'id': 'folio', 'mode': 'dark'})
        self.assertEqual((themes.library()['id'], themes.library()['mode']), ('folio', 'dark'))
        self.assertEqual(themes.undo()['theme'], {'id': 'desk', 'mode': 'light'})  # undoing twice returns
        self.assertEqual(themes.undo('morning'), {'theme': None, 'replaced': {'id': 'index', 'mode': 'light'}})
        self.assertIsNone(themes.chosen('morning'))
        self.assertEqual(self.command('undo', '--view', 'morning')['theme'], {'id': 'index', 'mode': 'light'})

    def test_a_theme_may_arrange_the_modules_but_not_take_the_way_back_away(self):
        base = dict(themes.resolve('index')[1], id='custom')
        fine = dict(base, arrange={'sidebar': 'bottom', 'labels': 'always', 'controls': ['theme', 'divider', 'feed', 'divider', 'usage'],
                                   'actions': ['open'], 'action_labels': 'icons', 'figures': 'hidden'})
        self.assertEqual(themes.check(fine), fine)
        self.assertEqual(themes.notes(fine), ['Leaves out of the controls: hide, sources, refresh, contract',
                                             "Leaves out of a story's row: rate, why, copy"])
        self.assertEqual(themes.notes(base), [])
        for arrange in ({'controls': ['feed', 'usage']}, {'controls': ['theme', 'usage']}, {'controls': ['feed', 'theme', 'feed']},
                        {'controls': ['feed', 'theme', 'settings']}, {'sidebar': 'middle'}, {'actions': ['rate', 'rate']},
                        {'actions': ['share']}, {'labels': 'never'}, {'position': 'left'}):
            with self.subTest(arrange=arrange), self.assertRaises(ValueError):
                themes.check(dict(base, arrange=arrange))

    def test_a_themes_css_restyles_but_loads_nothing_and_writes_nothing(self):
        base = dict(themes.resolve('index')[1], id='custom')
        fine = dict(base, css='/* cards */ [data-part="story"] { margin: 12px; justify-content: center; }\n'
                              '@media (min-width: 900px) { [data-part="column"] { border: 0; } }')
        self.assertEqual(themes.check(fine), fine)
        self.assertIn('Carries its own CSS', themes.notes(fine)[0])
        self.assertEqual(themes.check(themes.resolve('desk')[1])['arrange']['sidebar'], 'top')
        for css in ('@import "https://example.invalid/a.css";', 'a { background: url(https://example.invalid/x) }',
                    'a { background: URL( "x" ) }', 'a { background: u/**/rl(x) }', 'a { background: \\75rl(x) }',
                    'a::before { content: "Add to feed" }', 'a::after{content :"x"}', '@font-face { font-family: x }',
                    'a { background: image-set("x" 1x) }', '</style><script>alert(1)</script>', 'a { color: red',
                    'a { color: red } /* open', 'a { width: expression(alert(1)) }', 'x' * 24001):
            with self.subTest(css=css), self.assertRaises(ValueError):
                themes.check(dict(base, css=css))

    def test_only_design_values_are_portable(self):
        theme = dict(themes.resolve('index')[1], id='custom')
        for invalid in [dict(theme, id='../file'), dict(theme, name='</script>'), dict(theme, script='test'),
                        dict(theme, sources=['mail']), dict(theme, layout=dict(theme['layout'], width=2000)),
                        dict(theme, type=dict(theme['type'], font='url(https://example.invalid/font)')),
                        dict(theme, dark=dict(theme['dark'], text=theme['dark']['background'])),
                        dict(theme, light=dict(theme['light'], accent='url(https://example.invalid/)'))]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                themes.install(invalid)
        self.assertFalse(self.home.exists())
        source = self.home / 'shared.json'
        common.write_json(source, theme)
        installed = self.command('install', str(source))
        self.assertEqual(common.read_json(installed['file']), theme)
        self.assertEqual(themes.library()['id'], 'timeline')
        for taken in ('timeline', 'custom'):
            with self.assertRaises(ValueError):
                self.command('new', taken)

    def test_partial_edits_and_missing_files_fall_back_without_losing_the_preference(self):
        self.command('new', 'work')
        self.command('use', 'work')
        path, design = themes.resolve('work')
        path.write_text('{')
        self.assertEqual(themes.library()['skipped'], 1)
        self.assertEqual(themes.library()['id'], 'timeline')
        common.write_json(path, design)
        self.assertEqual(themes.library()['id'], 'work')
        path.unlink()
        self.assertEqual(themes.library()['id'], 'timeline')
        common.write_json(self.home / 'appearance.json', {'id': [], 'mode': 'missing'})
        self.assertEqual(themes.library(), themes.library(local=False))

    def test_preview_reads_only_the_requested_design_and_saves_to_its_own_profile(self):
        self.command('new', 'mine')
        self.command('new', 'private')
        self.command('use', 'private')
        path, design = themes.resolve('mine')

        def check_preview(*args, **kwargs):
            self.assertEqual(themes.library()['id'], 'mine')
            self.assertNotIn('private', self.command('list')['items'])
            common.write_json(path, dict(design, name='Edited while open'))
            self.assertEqual(themes.library()['items'][-1]['name'], 'Edited while open')
            self.command('use', 'index')

        with patch('sys.argv', ['start.py', 'preview', 'builder', '--theme', 'mine', '--no-browser']), \
                patch('presets.feed_server.serve', side_effect=check_preview) as serve:
            presets.main()
        serve.assert_called_once()
        self.assertEqual(themes.library()['id'], 'private')
        self.assertFalse(self.state.exists())

    def test_an_artifact_contains_no_personal_theme_or_preference(self):
        self.command('new', 'local-design')
        self.command('use', 'local-design')
        page = views.build(example('views/feed-artifact.json'), [], run='sample')['html']
        self.assertNotIn('local-design', page)
        appearance = json.loads(page.split('id="appearance-data">')[1].split('</script>')[0])
        self.assertEqual(appearance, themes.library(local=False))
