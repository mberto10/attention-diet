"""Interfaces: every catalog entry draws a page, views name them, and views that name a template still work."""
from contextlib import redirect_stdout
from io import StringIO
import json
from unittest import TestCase
from unittest.mock import patch

from helpers import contract_api, example, views
import interfaces
import start

OLD = {'feed.json': 'plugin:feed', 'feed-artifact.json': 'plugin:feed', 'newspaper.json': 'plugin:newspaper',
       'morning-paper.json': 'plugin:morning-paper', 'morning.json': 'needs-you'}


def view(interface, target='html', feedback=False):
    return {'schema': 'attention-view/2.0', 'id': 'page', 'interface': interface, 'target': target,
            'feedback': {'enabled': feedback}, 'sections': [{'from': 'daily.feeds.blogs', 'label': 'Blogs'}]}


def record():
    return {'key': 'k1', 'list': 'daily.feeds.blogs', 'title': 'A folded leaf', 'url': 'https://example.com/1',
            'reason': 'Shown', 'text': 'About leaves', 'kept': True, 'published': '2027-01-14T10:00:00Z'}


class InterfaceTests(TestCase):
    def test_every_interface_is_valid_and_draws_the_story_everywhere_it_says_it_can(self):
        for ident, entry in interfaces.catalog().items():
            for page in entry['pages']:
                for feedback in [page['feedback']] if 'feedback' in page else [False, True]:
                    with self.subTest(interface=ident, target=page['target'], feedback=feedback):
                        doc = contract_api.check('view', view(ident, page['target'], feedback))
                        self.assertEqual(interfaces.name_of(interfaces.wired(doc)), ident)
                        if page['target'] != 'server':  # the feed server's own tests draw that page
                            self.assertIn('A folded leaf', views.render(doc, [record()]))

    def test_a_view_that_names_a_template_draws_the_same_page_as_its_interface(self):
        for name, template in OLD.items():
            with self.subTest(view=name):
                new = example('views/' + name)
                old = {k: v for k, v in new.items() if k != 'interface'}
                old.update({'template': 'custom', 'template_path': template} if template.startswith('plugin:')
                           else {'template': template})
                self.assertEqual(interfaces.wired(contract_api.check('view', new)), contract_api.check('view', old))
                self.assertEqual(interfaces.name_of(old), new['interface'])
                self.assertEqual(views.shows_feed(new), new['interface'] == 'feed')

    def test_a_template_of_your_own_has_no_interface_name(self):
        self.assertIsNone(interfaces.name_of({'template': 'custom', 'template_path': 'mine.html'}))

    def test_what_an_interface_cannot_do_is_refused_in_plain_words(self):
        both = dict(view('list'), template='needs-you')
        path = dict(view('list'), template_path='mine.html')
        neither = {k: v for k, v in view('list').items() if k != 'interface'}
        for doc, message in ((view('poster'), 'Unknown interface poster'),
                             (view('newspaper', 'server'), 'Newspaper interface cannot be shown with target server'),
                             (view('feed'), 'Set target to: server, artifact'),
                             (view('front-page', feedback=True), 'no feedback buttons'),
                             (both, 'more than one'), (path, 'exclude each other'), (neither, 'required property')):
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                contract_api.check('view', doc)

    def test_the_command_lists_them(self):
        out = StringIO()
        with patch('sys.argv', ['start.py', 'interface', 'list']), redirect_stdout(out):
            start.main()
        listed = json.loads(out.getvalue())
        self.assertEqual(list(listed), ['feed', 'one-at-a-time', 'posters', 'running', 'museum', 'playbill', 'newspaper', 'front-page', 'briefing', 'list'])
        self.assertEqual([i for i, entry in listed.items() if not entry['feedback']], ['front-page'])


class TemplatePartsTests(TestCase):
    """A large template keeps its style and script in parts; a page is still built from one text."""
    def test_the_feed_page_is_joined_from_every_part_it_names_and_no_other(self):
        folder = interfaces.PLUGIN / 'interfaces' / 'feed'
        skeleton = (folder / 'template.html').read_text()
        named = interfaces.INCLUDE.findall(skeleton)
        self.assertEqual(sorted(named), sorted('parts/' + p.name for p in (folder / 'parts').iterdir()))
        text = interfaces.template_text(folder / 'template.html')
        self.assertNotIn('@include', text)
        for part in named:
            self.assertIn((folder / part).read_text()[:-1], text)
        self.assertEqual(text.count('<script>'), 1)  # the parts of the script share one scope
        self.assertTrue(text.rstrip().endswith('</html>'))

    def test_a_template_of_your_own_is_used_as_written(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'template.html'
            (Path(folder) / 'parts').mkdir()
            (Path(folder) / 'parts' / 'style.css').write_text('body{}\n')
            path.write_text('<style>\n/*@include parts/style.css*/\n</style>$data')
            self.assertEqual(interfaces.template_text(path), path.read_text())
