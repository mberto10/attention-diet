"""The optional import of setup: OPML files, homepages, and the streams they become. No network."""
from contextlib import redirect_stdout
from email.utils import formatdate
from io import BytesIO, StringIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import urllib.error

from helpers import Homes, NOW, adapters
import common
import feed
import import_feeds
import presets
import start


def rss(name, days=(1, 2, 3), title=None):
    items = ''.join(f'<item><title>{name} {d}</title><link>https://{name}.example/{d}</link>'
                    f'<pubDate>{formatdate(NOW - d * 86400, usegmt=True)}</pubDate></item>' for d in days)
    return f'<rss><channel><title>{title or name}</title>{items}</channel></rss>'.encode()


class Web:
    """Pages by address; anything else is a 404. A value may be an exception."""

    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def open(self, request, timeout):
        url = request.full_url
        self.asked.append(url)
        page = self.pages.get(url)
        if page is None:
            raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
        if isinstance(page, Exception):
            raise page
        return BytesIO(page)


OPML = b'''<?xml version="1.0" encoding="UTF-8"?><opml version="2.0"><head><title>Mine</title></head><body>
<outline text="B\xc3\xbcro &amp; Design"><outline text="Inner"><outline type="rss" text="One" xmlUrl="http://one.example/feed"/></outline>
<outline text="Two" xmlUrl="https://two.example/old" htmlUrl="https://two.example/"/></outline>
<outline text="Loose" xmlUrl="https://three.example/rss"/>
<outline text="One again" xmlUrl="https://one.example/feed"/>
<outline text="Gone" xmlUrl="https://gone.example/rss"/>
<outline text="Paid" xmlUrl="https://paid.example/rss?auth=SECRETVALUE" htmlUrl="https://paid.example/"/>
</body></opml>'''


class DiscoverTests(unittest.TestCase):
    def find(self, pages, url='https://a.example/blog'):
        web = Web(pages)
        return feed.discover(url, web)[0], web

    def test_a_feed_address_is_taken_as_it_is(self):
        self.assertEqual(self.find({'https://a.example/blog': rss('a')})[0], 'https://a.example/blog')

    def test_a_page_names_its_feed_and_comments_go_last(self):
        page = (b'<!DOCTYPE html><html><head><link rel="alternate" type="application/rss+xml" title="Comments" href="/comments/feed/">'
                b'<link rel="alternate" type="application/json" href="/x.json"><LINK REL="Alternate" TYPE="application/atom+xml" HREF="posts.xml"></head>')
        found, web = self.find({'https://a.example/blog': page, 'https://a.example/posts.xml': rss('a'),
                                'https://a.example/comments/feed/': rss('c')})
        self.assertEqual(found, 'https://a.example/posts.xml')
        self.assertNotIn('https://a.example/comments/feed/', web.asked)

    def test_the_usual_paths_are_tried_and_a_dead_or_empty_feed_is_passed_over(self):
        page = b'<html><link rel="alternate" type="application/rss+xml" href="/dead">'
        found, _ = self.find({'https://a.example/blog': page, 'https://a.example/blog/feed': rss('a', ()),
                              'https://a.example/atom.xml': rss('a')})
        self.assertEqual(found, 'https://a.example/atom.xml')

    def test_a_page_without_an_html_tag_is_still_a_page(self):
        page = b'<title>A</title><link rel="alternate" type="application/rss+xml" href="/f">'
        self.assertEqual(self.find({'https://a.example/blog': page, 'https://a.example/f': rss('a')})[0], 'https://a.example/f')

    def test_a_page_cannot_point_at_a_private_address(self):
        page = b'<html><link rel="alternate" type="application/rss+xml" href="https://192.168.1.5/feed">'
        web = Web({'https://a.example/blog': page})
        with self.assertRaisesRegex(ValueError, 'No feed found'):
            feed.discover('https://a.example/blog', web)
        self.assertFalse([u for u in web.asked if '192.168' in u])

    def test_a_homepage_given_as_a_feed_says_what_it_is(self):
        with self.assertRaisesRegex(ValueError, 'web page, not a feed'):
            feed.parse(b'<!doctype html><html></html>')


class TurnsTests(unittest.TestCase):
    def test_feeds_of_one_stream_take_turns(self):
        web = Web({'https://a.example/f': rss('a', (1, 2, 3)), 'https://b.example/f': rss('b', (6, 7)),
                   'https://c.example/f': rss('c', (4, 5))})
        spec = {'fetch': {'url': [f'https://{x}.example/f' for x in 'abcd'], 'max': 4}}
        got = adapters.fetch(adapters.load('feed'), spec, opener=web, now=NOW)
        self.assertEqual([e['title'] for e in got['entries']], ['a 1', 'c 4', 'b 6', 'a 2'])
        self.assertEqual(len(got['coverage']['failed']), 1)
        self.assertTrue(got['coverage']['more_available'])


class RateTests(unittest.TestCase):
    def test_a_busy_feed_with_a_pinned_old_post_and_a_quiet_one(self):
        rate = lambda *days: import_feeds.rate(feed.parse(rss('a', days))['entries'], NOW)
        self.assertEqual(rate(300, *(n / 10 for n in range(1, 21))), 66.7)
        self.assertEqual((rate(3, 20, 60), rate(90), rate()), (0.5, 0.0, None))


class ImportTests(Homes):
    def setUp(self):
        super().setUp()
        self.file = Path(self.tmp.name) / 'mine.opml'
        self.file.write_bytes(OPML)
        self.web = Web({'https://one.example/feed': rss('one'), 'https://three.example/rss': rss('three', (40, 50)),
                        'https://two.example/': b'<html><link rel="alternate" type="application/rss+xml" href="/new">',
                        'https://two.example/new': rss('two')})

    def collect(self, *values, **options):
        return import_feeds.collect(values or [str(self.file)], self.web, NOW, **options)

    def test_an_opml_file_becomes_checked_groups(self):
        found = self.collect()
        design, loose = found['groups']
        self.assertEqual((design['id'], design['name']), ('buro-design', 'Büro & Design'))  # the outermost folder
        self.assertEqual([f['url'] for f in design['feeds']], ['https://one.example/feed', 'https://two.example/new'])
        self.assertEqual((loose['name'], loose['feeds'][0]['per_week']), ('Sites you follow', 0.0))
        self.assertEqual(design['feeds'][0]['newest'], '2027-01-14')
        self.assertEqual({r['title']: r['reason'] for r in found['left_out']},
                         {'One again': 'Listed twice', 'Gone': 'HTTP Error 404: Not Found',
                          'Paid': 'The address holds a private key, so it is not imported'})
        self.assertNotIn('SECRETVALUE', json.dumps(found))
        self.assertFalse([u for u in self.web.asked if 'paid.example' in u])

    def test_unsafe_or_foreign_files_are_refused(self):
        for body in (b'<!DOCTYPE x [<!ENTITY a "b">]><opml><body/></opml>', b'<rss/>', b'not xml',
                     '<opml><body/></opml>'.encode('utf-16')):
            with self.assertRaises(ValueError):
                import_feeds.read_opml(body)
        with self.assertRaisesRegex(ValueError, 'No such file'):
            self.collect('missing.opml')

    def test_a_deeply_nested_file_and_a_large_folder(self):
        deep = b'<opml><body>' + b'<outline text="f">' * 5000 + b'<outline xmlUrl="https://one.example/feed"/>' + b'</outline>' * 5000 + b'</body></opml>'
        self.assertEqual(import_feeds.read_opml(deep)[0]['folder'], 'f')
        groups = import_feeds.group([{'url': str(n), 'folder': 'github', 'per_week': 1} for n in range(25)], {'github'})
        self.assertEqual([(g['id'], len(g['feeds'])) for g in groups], [('github-2', 20), ('github-2-2', 5)])

    def test_a_homepage_without_a_scheme(self):
        self.assertEqual(self.collect('two.example/')['groups'][0]['feeds'][0]['title'], 'two')

    def test_picked_groups_become_one_stream_each_and_nothing_else_is_added(self):
        ident = import_feeds.save(self.collect())
        with patch('sys.argv', ['start.py', 'draft', 'custom', '--id', 'mine', '--focus', 'design', '--import', ident,
                                '--group', 'buro-design', '--review']), redirect_stdout(StringIO()) as out:
            start.main()
        doc = json.loads(out.getvalue())['contract']
        self.assertEqual(doc['coverage_threads'], {'feeds': {'source': 'feed', 'lists': {'buro-design': {
            'fetch': {'url': ['https://one.example/feed', 'https://two.example/new'], 'max': 20, 'window_days': 7},
            'classify': 'interesting', 'keep': {'threshold': 0.6}}}}})
        self.assertFalse(self.home.exists())  # a draft installs nothing
        with self.assertRaisesRegex(ValueError, 'No group nope'):
            import_feeds.chosen(ident, ['nope'])
        for bad in ('../x', 'missing', None):
            with self.assertRaises(ValueError):
                import_feeds.chosen(bad)

    def test_an_imported_feed_is_installed_with_its_folder_name_and_filter(self):
        picked = import_feeds.chosen(import_feeds.save(self.collect()))
        spec = dict(presets.bundled()['builder'], id='both', sources=['github'])
        run = presets.install(spec, imported=picked, judge={'classifier': 'engineering'})
        doc = presets.config.load('contract', 'both')
        lists = doc['coverage_threads']['feeds']['lists']
        self.assertEqual((lists['buro-design']['classify'], lists['buro-design']['fetch']['max']), ('engineering', 20))
        labels = [s['label'] for s in presets.config.load('view', run['id'] + '-feed')['sections']]
        self.assertEqual(labels, ['GitHub Blog', 'Büro & Design', 'Sites you follow'])

    def test_a_feed_that_is_a_source_already_is_not_read_twice(self):
        url = presets.catalog()['github']['url']
        spec = dict(presets.bundled()['builder'], sources=['github'])
        doc = presets.draft(spec, imported=[{'id': 'dev', 'name': 'Dev', 'feeds': [{'url': url}]}])
        self.assertEqual(list(doc['coverage_threads']['feeds']['lists']), ['github'])


if __name__ == '__main__':
    unittest.main()
