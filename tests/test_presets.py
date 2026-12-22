"""Public onboarding in empty profiles. All feeds and tool catalogs are local fixtures."""
from io import BytesIO
from unittest.mock import patch

from helpers import Homes, NOW, ROOT, common, example, pipeline
from test_pipeline import MorningRun, items_from_web
import feed_server
import presets


class FixtureFeeds:
    def open(self, request, timeout):
        if request.host == 'www.nasa.gov':
            raise OSError('offline')
        return BytesIO((ROOT / 'tests/fixtures/feed-rss.xml').read_bytes())


class PresetTests(Homes):
    def test_previews_use_real_feedback_in_ephemeral_profiles(self):
        for name, spec in presets.bundled().items():
            with self.subTest(name=name), presets.sandbox(), patch('pipeline.adapters.fetch', side_effect=AssertionError):
                root = common.state_home()
                presets.preview(spec)
                feed = feed_server.Feed(name, name + '-feed')
                feed.preview = spec['title']
                block = feed.data()
                self.assertIn(spec['title'], feed.page())
                self.assertFalse(block['host']['refresh'])
                self.assertFalse(feed.refresh())
                self.assertTrue(block['feed'][0]['needs_you'])
                card = block['feed'][1]
                feed.label(dict(card, label='like', comment='Interesting'))
                self.assertEqual(feed.data()['feed'][1]['comment'], 'Interesting')
                feed.set_state({'key': block['feed'][0]['key'], 'state': 'done'})
                self.assertFalse(feed.data()['feed'][0]['needs_you'])
            self.assertFalse(root.exists())
            self.assertFalse(self.home.exists())
            self.assertFalse(self.state.exists())

    def test_draft_rejects_unknown_sources_and_personal_fields(self):
        spec = presets.bundled()['builder']
        for fields in ({'sources': ['unknown']}, {'account': 'private'}, {'id': '../feed'},
                       {'sources': ['github', 'github']}, {'command': 'run'}):
            with self.assertRaises(ValueError):
                presets.draft({**spec, **fields})
        self.assertFalse(self.home.exists())

    def test_adoption_no_classifier_partial_failure_and_independent_runs(self):
        spec = dict(presets.bundled()['generalist'], sources=['quanta', 'nasa'])
        with patch('pipeline.classify.judge', side_effect=AssertionError):
            for name in ('science', 'more-science'):
                run = presets.install(dict(spec, id=name))
                result = pipeline.refresh(run, now=NOW, opener=FixtureFeeds())
                self.assertGreater(result['kept'], 0)
                second = pipeline.refresh(run, now=NOW, opener=FixtureFeeds())
                self.assertEqual(second['kept'], 0)
                feed = feed_server.Feed(name, name + '-feed', clock=lambda: NOW)
                self.assertTrue(feed.data()['feed'])
                self.assertEqual([x['status'] for x in feed.data()['host']['coverage']], ['checked', 'failed'])
                with self.assertRaises(ValueError):
                    presets.install(dict(spec, id=name))

    def test_upgrade_recovers_only_the_owning_runs_old_refresh_keys(self):
        spec = presets.bundled()['builder']
        run = presets.install(spec)
        first = pipeline.refresh(run, now=NOW, opener=FixtureFeeds())
        self.assertGreater(first['kept'], 0)
        pipeline.refreshed_path(run['id']).rename(self.state / 'feed' / 'refreshed.json')
        self.assertEqual(pipeline.refresh(run, now=NOW + 60, opener=FixtureFeeds())['kept'], 0)
        other = presets.install(dict(spec, id='other'))
        self.assertGreater(pipeline.refresh(other, now=NOW + 60, opener=FixtureFeeds())['kept'], 0)

    def test_connector_discovery_matches_exact_names_without_reading(self):
        row = next(r for r in presets.connectors([]) if r['source'] == 'gmail')
        self.assertTrue(row['missing'])
        tools = row['required']
        for names, missing in [(tools, []), (tools[:-1], tools[-1:]), (['other__get_thread'], tools)]:
            result = next(r for r in presets.connectors(names) if r['source'] == 'gmail')
            self.assertEqual(result['missing'], missing)

    def test_connector_discovery_finds_the_same_connector_under_this_hosts_namespace(self):
        here = ['mcp__claude_ai_Gmail__search_threads', 'mcp__claude_ai_Gmail__get_thread', 'mcp__claude_ai_Gmail__send_message',
                'mcp__claude_ai_Outlook__search_threads']
        row = next(r for r in presets.connectors(here) if r['source'] == 'gmail')
        self.assertEqual(row['missing'], [])
        self.assertEqual(sorted(row['found'].values()), sorted(here[:2]))
        both = next(r for r in presets.connectors(here + row['required']) if r['source'] == 'gmail')
        self.assertEqual(both['found'], {name: name for name in row['required']})  # the pinned names win
        other = next(r for r in presets.connectors(here[2:]) if r['source'] == 'gmail')
        self.assertEqual(other['missing'], other['required'])

    def test_connector_setup_produces_an_agent_task_and_feed_view(self):
        doc = presets.draft(presets.bundled()['builder'])
        doc['coverage_threads']['email'] = example('contracts/morning_attention.json')['coverage_threads']['email']
        doc['classifiers'].update(example('contracts/morning_attention.json')['classifiers'])
        self.install('contract', doc)
        run = presets.finish(presets.documents(doc, 'Builder'))
        state = pipeline.new_state(run, now=NOW)
        pipeline.collect(state, opener=FixtureFeeds(), now=NOW)
        self.assertEqual(pipeline.summary(state)['agent_tasks'][0]['connector'], 'Gmail')
        self.assertEqual(feed_server.Feed('builder', 'builder-feed').view['sections'][-1]['layout'], 'box')


class ExampleTests(MorningRun):
    def test_open_existing_view_without_adopting_or_refreshing(self):
        self.install('view', example('views/feed.json'))
        with patch('sys.argv', ['start.py', 'open', 'morning', '--view', 'feed', '--no-browser']), \
                patch('presets.feed_server.serve') as serve, patch('pipeline.refresh', side_effect=AssertionError):
            presets.main()
            serve.assert_called_once_with('morning', 'feed', launch=False)

    def test_only_the_actionable_inbox_is_pinned_when_adding_mail(self):
        mail = self.contract['coverage_threads']['email']['lists']
        mail['newsletters'] = dict(mail['inbox'])
        sections = presets.documents(self.contract, 'My feed')[1][1]['sections']
        self.assertEqual([s['from'] for s in sections if s.get('layout') == 'box'],
                         ['morning_attention.email.inbox'])

    def test_documented_feed_opens_and_partial_refresh_preserves_connector_times(self):
        self.install('view', example('views/feed.json'))
        state = self.start()
        pipeline.ingest(state, 'morning_attention.web.inspiring-posts', items_from_web(), http=self.http, now=NOW)
        pipeline.render(state, http=self.http, now=NOW)
        pipeline.save(state)
        feed = feed_server.Feed('morning', 'feed', clock=lambda: NOW + 60)
        self.assertTrue(feed.data()['feed'])
        self.assertIn('attention-data', feed.page())
        pipeline.refresh(feed.run, now=NOW + 60, runner=self.runner, http=self.http)
        statuses = {row['source']: row for row in feed.data()['host']['coverage']}
        web = statuses['parallel-web']  # left alone by this Refresh, so its last read still stands
        self.assertEqual((web['status'], web['current']), ('checked', False))
        self.assertEqual(statuses['parallel-web']['checked'], feed_server.iso(NOW))
        self.assertEqual(statuses['x-treg']['checked'], feed_server.iso(NOW + 60))
        self.assertIsNone(statuses['gmail']['checked'])
