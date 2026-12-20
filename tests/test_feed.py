"""Feed parsing for RSS 2.0, RSS 1.0 and Atom, and refusal of entity declarations. No network."""
import unittest

from helpers import ROOT
import feed


class FeedParseTests(unittest.TestCase):
    def test_every_format_yields_identified_entries(self):
        for name, kind in (('feed-rss.xml', 'rss'), ('feed-rdf.xml', 'rss1'), ('feed-atom.xml', 'atom')):
            parsed = feed.parse((ROOT / 'tests/fixtures' / name).read_bytes())
            self.assertEqual(parsed['format'], kind)
            self.assertTrue(parsed['entries'])
            self.assertTrue(all(e['identifier'] for e in parsed['entries']))

    def test_entity_declarations_are_refused(self):
        with self.assertRaisesRegex(ValueError, 'DOCTYPE or entities'):
            feed.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss></rss>')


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
