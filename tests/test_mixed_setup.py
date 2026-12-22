"""Mixed public + connected account setup, pre-read disclosure, refresh vs full check, and unavailable accounts."""
import io
import json
import unittest
from unittest.mock import patch

from helpers import Homes, NOW, ROOT, common, contract_api, decider, pipeline
from test_presets import FixtureFeeds
import feed_server
import presets


def gmail_items(account='reader@example.com'):
    return {
        'via': 'mcp__claude_ai_Gmail__search_threads',
        'items': [{
            'identifier': 'msg-101',
            'url': f'https://mail.google.com/mail/u/0/?authuser={account}#inbox/t101',
            'view_url': f'https://mail.google.com/mail/u/0/?authuser={account}#inbox/t101',
            'title': 'Decision needed: Q2 vendor contract',
            'author': 'Alex <alex@example.com>',
            'published': '2027-01-15T07:30:00Z',
            'text': 'Can you approve the renewal terms by Thursday?',
        }],
    }

JUDGED = decider({'': 0.9})  # everything fits: these tests are about setup, not judging


class MixedSetupTests(Homes):
    def test_custom_public_feed_urls_validate_strictly_and_draft_with_catalog(self):
        for bad in ('http://example.com/feed.xml', 'https://localhost/feed.xml',
                    'https://foo.localhost/feed.xml', 'https://example.localdomain/feed.xml',
                    'https://example.home.arpa/feed.xml', 'https://example.com/feed with space.xml',
                    'https://example.com/feed\x7f.xml', 'https://example.com:99999/feed.xml',
                    'https://127.0.0.1/feed.xml', 'https://127.1/feed.xml',
                    'https://0177.0.0.1/feed.xml', 'https://0x7f.0.0.1/feed.xml',
                    'https://169.254.43518/feed.xml', 'https://10.1/feed.xml',
                    'https://224.0.0.1/feed.xml',
                    'https://192.168.1.5/feed.xml',
                    'https://169.254.169.254/latest/meta-data/', 'https://[::1]/feed.xml',
                    'https://user:pass@example.com/feed.xml', 'https://intranet/feed.xml',
                    '../bad=https://example.com/feed.xml'):
            with self.assertRaises(ValueError, msg=bad):
                presets.parse_public_urls([bad])

        # A name people know becomes the id, and the feed writes it as given
        named = ['Duluth News Tribune=https://www.example.org/feed.xml?a=b', 'plain=https://example.org/x.xml', 'https://example.net/?q=A=https://x.example']
        self.assertEqual(list(presets.parse_public_urls(named))[:2], ['duluth-news-tribune', 'plain'])
        self.assertEqual(presets.url_names(named), {'duluth-news-tribune': 'Duluth News Tribune'})
        # Uppercase scheme with query '=' is accepted as URL (not misread as slug=URL)
        upper = presets.parse_public_urls(['HTTPS://example.org/feed.xml?a=1'])
        self.assertEqual(upper, {'example': 'HTTPS://example.org/feed.xml?a=1'})

        # Feed download and redirects reject private IPs and local hostnames too
        import feed as feed_mod
        with self.assertRaises(ValueError):
            feed_mod.download('https://127.0.0.1/feed.xml')
        handler = feed_mod._HttpsOnly()
        with self.assertRaisesRegex(ValueError, 'public https'):
            handler.redirect_request(None, None, 302, 'Found', {}, 'https://169.254.169.254/meta')

        # Contract validation rejects private feed URLs even when added via tune
        spec_bad = presets.draft(dict(presets.bundled()['builder'], id='bad-tune', sources=['github']))
        spec_bad['coverage_threads']['feeds']['lists']['github']['fetch']['url'] = 'https://foo.localhost/rss.xml'
        with self.assertRaises(ValueError):
            contract_api.check('contract', spec_bad)

        # Out-of-range max=0, bool max=True and blank Gmail query are rejected
        for bad_gmail in ({'account': 'a@b.com', 'max': 0}, {'account': 'a@b.com', 'max': True},
                          {'account': 'a@b.com', 'query': '   '}):
            with self.assertRaises(ValueError, msg=str(bad_gmail)):
                presets.draft(dict(presets.bundled()['builder'], id='bad-g', sources=['github']), gmail=bad_gmail)

        spec = dict(presets.bundled()['builder'], id='mixed', sources=['github'])
        doc = presets.draft(
            spec,
            custom_urls=['https://jvns.ca/atom.xml', 'custom-lab=https://blog.example.org/rss.xml'],
            gmail={'account': 'reader@example.com'},
        )
        self.assertEqual(sorted(doc['coverage_threads']), ['email', 'feeds'])
        self.assertEqual(sorted(doc['coverage_threads']['feeds']['lists']), ['custom-lab', 'github', 'jvns'])
        self.assertEqual(doc['coverage_threads']['email']['account'], 'reader@example.com')

        review = presets.review_summary(
            doc,
            available_tools=['mcp__claude_ai_Gmail__search_threads', 'mcp__claude_ai_Gmail__get_thread'],
        )
        self.assertEqual(review['costs']['model_calls'], False)
        self.assertEqual(review['costs']['estimated_usd_per_run'], 0.0)
        self.assertTrue(review['refresh_behavior']['needs_agent_check'])
        self.assertEqual(len(review['accounts']), 1)
        self.assertEqual(review['accounts'][0]['account'], 'reader@example.com')
        self.assertEqual(review['accounts'][0]['account_actions'], 'none')
        self.assertTrue(review['accounts'][0]['available_in_host'])
        self.assertTrue(review['storage']['traces_enabled'])
        self.assertFalse(self.home.exists())  # draft never writes or reads live sources

    def test_draft_cli_review_and_adopt_mixed_feed_full_check_quick_refresh_and_reopen(self):
        buf = io.StringIO()
        with patch('sys.argv', [
            'start.py', 'draft', 'custom', '--id', 'daily-mix',
            '--url', 'example=https://example.org/feed.xml',
            '--url', 'second=https://blog.example.net/atom.xml',
            '--gmail', 'reader@example.com',
            '--focus', 'Engineering write-ups and decisions waiting on me',
            '--review',
        ]), patch('sys.stdout', buf):
            presets.main()
        drafted = json.loads(buf.getvalue())
        self.assertIn('contract', drafted)
        self.assertIn('review', drafted)
        self.assertEqual(sorted(drafted['contract']['coverage_threads']['feeds']['lists']), ['example', 'second'])
        self.assertEqual(drafted['review']['accounts'][0]['connector'], 'Gmail')

        # Adopt mixed feed with --no-serve (populates public feeds immediately)
        real_refresh = pipeline.refresh
        buf = io.StringIO()
        with patch('sys.argv', [
            'start.py', 'adopt', 'custom', '--id', 'daily-mix',
            '--url', 'example=https://example.org/feed.xml',
            '--gmail', 'reader@example.com',
            '--focus', 'Engineering write-ups and decisions waiting on me',
            '--yes', '--no-serve',
        ]), patch('presets.pipeline.refresh', side_effect=lambda r: real_refresh(r, now=NOW, opener=FixtureFeeds())), \
                patch('sys.stdout', buf), patch('presets.keys.require_working'), patch('classify.post_json', JUDGED):
            presets.main()
        adopted = json.loads(buf.getvalue())
        self.assertEqual(adopted['run'], 'daily-mix')
        self.assertGreater(adopted['refresh']['kept'], 0)

        # Immediately after quick refresh, Gmail is skipped while public feed is usable
        feed = feed_server.Feed('daily-mix', 'daily-mix-feed', clock=lambda: NOW + 10)
        initial = feed.data()
        self.assertEqual(initial['host']['last_run_kind'], 'refresh')
        cov = {row['source']: row for row in initial['host']['coverage']}
        self.assertEqual(cov['feed']['status'], 'checked')
        self.assertEqual(cov['gmail']['status'], 'skipped')
        self.assertIsNone(cov['gmail']['checked'])
        self.assertTrue(initial['feed'])

        # Full agent check reads BOTH public feed and Gmail with proof
        run = contract_api.load('run', 'daily-mix')
        state = pipeline.new_state(run, now=NOW + 60)
        pipeline.collect(state, opener=FixtureFeeds(), http=JUDGED, now=NOW + 60)
        tasks = pipeline.summary(state)['agent_tasks']
        self.assertEqual([t['connector'] for t in tasks], ['Gmail'])
        pipeline.ingest(state, 'daily-mix.email.inbox', gmail_items('reader@example.com'), http=JUDGED, now=NOW + 60)
        pipeline.render(state, now=NOW + 60)
        pipeline.save(state)

        # Reopen shows linked items from BOTH sources, and judged mail as needing the reader
        reopened = feed_server.Feed('daily-mix', 'daily-mix-feed', clock=lambda: NOW + 120).data()
        self.assertNotIn('last_run_kind', reopened['host'])
        services = {item['service'] for item in reopened['feed']}
        self.assertEqual(services, {'feed', 'gmail'})
        self.assertEqual({item['service'] for item in reopened['feed'] if item['needs_you']}, {'gmail'})
        mail = next(item for item in reopened['feed'] if item['service'] == 'gmail')
        self.assertIn('authuser=reader@example.com', mail['url'])
        cov_full = {row['source']: row for row in reopened['host']['coverage']}
        self.assertEqual(cov_full['gmail']['status'], 'checked')
        self.assertEqual(cov_full['gmail']['checked'], feed_server.iso(NOW + 60))

        # Subsequent browser quick refresh keeps Gmail's last status, which is not the newest run's
        pipeline.refresh(run, now=NOW + 180, opener=FixtureFeeds())
        after_refresh = feed_server.Feed('daily-mix', 'daily-mix-feed', clock=lambda: NOW + 185).data()
        self.assertEqual(after_refresh['host']['last_run_kind'], 'refresh')
        cov_after = {row['source']: row for row in after_refresh['host']['coverage']}
        self.assertEqual((cov_after['gmail']['status'], cov_after['gmail']['current']), ('checked', False))
        self.assertEqual(cov_after['gmail']['checked'], feed_server.iso(NOW + 60))
        self.assertEqual(cov_after['feed']['checked'], feed_server.iso(NOW + 180))

    def test_unavailable_connector_is_explicit_and_keeps_public_feed_usable(self):
        spec = dict(presets.bundled()['builder'], id='codex-mix', sources=['github'])
        run = presets.install(spec, gmail={'account': 'reader@example.com'})

        # Codex CLI session where Gmail connector is not configured
        discovered = next(r for r in presets.connectors(['mcp__linear__list_issues']) if r['source'] == 'gmail')
        self.assertTrue(discovered['missing'])

        state = pipeline.new_state(run, now=NOW)
        pipeline.collect(state, opener=FixtureFeeds(), now=NOW)
        pipeline.ingest(state, 'codex-mix.email.inbox', unavailable='Gmail connector not found', now=NOW)
        pipeline.render(state, now=NOW)
        pipeline.save(state)

        data = feed_server.Feed('codex-mix', 'codex-mix-feed', clock=lambda: NOW + 30).data()
        self.assertTrue(data['feed'])  # public feed stays completely usable
        self.assertTrue(all(item['service'] == 'feed' for item in data['feed']))
        cov = {row['source']: row for row in data['host']['coverage']}
        self.assertEqual(cov['feed']['status'], 'checked')
        self.assertEqual(cov['gmail']['status'], 'unavailable')
        self.assertEqual(cov['gmail']['reason'], 'Gmail connector not found')
        self.assertIsNone(cov['gmail']['checked'])


if __name__ == '__main__':
    unittest.main()
