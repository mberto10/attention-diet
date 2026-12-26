"""Feed parsing for RSS 2.0, RSS 1.0 and Atom, and refusal of entity declarations. No network."""
import unittest
from unittest.mock import patch

from helpers import NOW, ROOT
import common
import feed
import item_identity as identity


class FeedParseTests(unittest.TestCase):
    def test_every_format_yields_identified_entries(self):
        for name, kind in (('feed-rss.xml', 'rss'), ('feed-rdf.xml', 'rss1'), ('feed-atom.xml', 'atom')):
            parsed = feed.parse((ROOT / 'tests/fixtures' / name).read_bytes())
            self.assertEqual(parsed['format'], kind)
            self.assertTrue(parsed['entries'])
            self.assertTrue(all(e['identifier'] for e in parsed['entries']))

    def test_a_second_read_does_not_bring_the_backlog(self):
        def item(n, day):
            return (f'<item><guid>https://a.example/{n}</guid><link>https://a.example/{n}</link><title>Story {n} - The Paper</title>'
                    f'<source url="https://a.example">The Paper</source><pubDate>{day} Jan 2027 08:00:00 GMT</pubDate></item>')

        def read(items, seen=()):
            with patch.object(feed, 'download', return_value=('<rss><channel><title>T</title>' + ''.join(items) + '</channel></rss>').encode()):
                return [(e['title'], e['author']) for e in feed.fetch_url('https://a.example/feed', 1, seen, now=NOW + 86400 * 2)['entries']]
        old = [item(3, '15'), item(2, '12'), item(1, '10')]
        self.assertEqual(read(old), [('Story 3', 'The Paper')])
        self.assertEqual(read(old, {'https://a.example/3'}), [])
        self.assertEqual(read([item(4, '16')] + old, {'https://a.example/3'}), [('Story 4', 'The Paper')])

    def test_a_new_stream_shows_older_stories_though_another_stream_showed_one_of_them(self):
        def item(n, day):
            return f'<item><guid>https://a.example/{n}</guid><title>Story {n}</title><pubDate>{day} Jan 2027 08:00:00 GMT</pubDate></item>'
        body = ('<rss><channel><title>T</title>' + item(3, '15') + item(2, '12') + item(1, '10') + '</channel></rss>').encode()

        def read(read_before):
            with patch.object(feed, 'download', return_value=body):
                got = feed.fetch_url('https://a.example/feed', 5, {'https://a.example/3'}, now=NOW + 86400, read_before=read_before)
            return [e['title'] for e in got['entries']]
        self.assertEqual(read(False), ['Story 2', 'Story 1'])
        self.assertEqual(read(True), [])

    def test_a_feed_without_dates_does_not_bring_its_next_page_each_time(self):
        def read(numbers, seen, backlog=True):
            body = '<rss><channel><title>T</title>' + ''.join(f'<item><guid>https://a.example/{n}</guid><title>{n}</title></item>'
                                                               for n in numbers) + '</channel></rss>'
            with patch.object(feed, 'download', return_value=body.encode()):
                return [e['title'] for e in feed.fetch_url('https://a.example/feed', 2, {f'https://a.example/{n}' for n in seen},
                                                                backlog=backlog)['entries']]
        self.assertEqual(read([6, 5, 4, 3, 2], []), ['6', '5'])
        self.assertEqual(read([6, 5, 4, 3, 2], [6, 5]), [])
        self.assertEqual(read([7, 6, 5, 4, 3], [6, 5]), ['7'])
        self.assertEqual(read([1, 2, 3], [1, 2], backlog=False), ['3'])  # the newest last, and read to its end before

    def test_entity_declarations_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'DOCTYPE or entities'):
            feed.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss></rss>')

    def test_an_http_story_link_becomes_https_and_keeps_its_identity(self):
        entry = feed.parse(b'<rss><channel><title>T</title><item><title>One</title>'
                           b'<link>http://news.example/one</link></item></channel></rss>')['entries'][0]
        self.assertEqual((entry['identifier'], entry['url']), ('http://news.example/one', 'https://news.example/one'))
        # Counted once whichever scheme a source reports it under
        self.assertEqual(identity.count_key(entry['identifier']), identity.count_key('https://news.example/one'))


class WebLinkTests(unittest.TestCase):
    def test_public_http_addresses_are_upgraded(self):
        for value, link in (('https://a.example/x?b=1#c', 'https://a.example/x?b=1#c'),
                            ('http://a.example/x?b=1#c', 'https://a.example/x?b=1#c'),
                            ('HTTP://a.example:80/x', 'https://a.example/x'),
                            (' http://a.example ', 'https://a.example')):
            self.assertEqual(common.web_link(value), link)

    def test_anything_else_is_no_link(self):
        for value in (None, 7, '', 'a.example/x', 'javascript:alert(1)', 'ftp://a.example/x', 'http://localhost/x',
                      'http://a.example:8080/x', 'http://a.example:bad/x', 'http://me:pw@a.example/x',
                      'https://me@a.example/x'):
            self.assertIsNone(common.web_link(value), value)


if __name__ == '__main__':
    unittest.main()


class FeedDownloadTests(unittest.TestCase):
    def test_default_opener_uses_the_shared_tls_context(self):
        """python.org builds on macOS find no certificates; feeds get the same fallback as the decision calls."""
        import ssl
        from unittest import mock
        context = ssl.create_default_context()
        seen = []

        def build_opener(*handlers):
            seen.extend(handlers)
            raise OSError('stop before the network')

        with mock.patch.object(feed, 'tls_context', return_value=context), \
                mock.patch.object(feed.urllib.request, 'build_opener', side_effect=build_opener):
            with self.assertRaises(OSError):
                feed.download('https://example.com/feed')
        https = [h for h in seen if isinstance(h, feed.urllib.request.HTTPSHandler)]
        self.assertEqual([h._context for h in https], [context])
