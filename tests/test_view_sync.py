"""View synchronization when adding, renaming or removing contract lists (MB90-4154 / MB90-4765)."""
import unittest

from helpers import Homes, NOW, common, contract_api, pipeline
from test_presets import FixtureFeeds
import feed_server
import presets


class ViewSyncTests(Homes):
    def setUp(self):
        super().setUp()
        spec = dict(presets.bundled()['builder'], id='builder', sources=['github', 'cloudflare'])
        self.run_def = presets.install(spec)
        # Deliberately selective custom view referencing only github (omits cloudflare) with a custom label
        self.selective_view = {
            'schema': 'attention-view/2.0',
            'id': 'custom-only',
            'title': 'GitHub Only',
            'template': 'front-page',
            'sections': [{'from': 'builder.feeds.github', 'label': 'My GitHub Picks', 'layout': 'lead'}],
        }
        self.install('view', self.selective_view)

    def _prepare(self, patch, reason='Edit sources'):
        current = contract_api.load('contract', 'builder')
        return contract_api.prepare({'reason': reason, 'patch': patch}, 'builder', expected_digest=common.digest(current))

    def _assert_both_starter_views_open(self, expected_count, now=NOW):
        # 1. Starter edition view (front-page HTML) validates and renders cleanly
        state = pipeline.new_state(self.run_def, test=True, now=now)
        self.assertEqual(len(state['view']['sections']), expected_count)
        pipeline.collect(state, opener=FixtureFeeds(), now=now)
        rendered = pipeline.render(state, now=now)
        html = common.Path(rendered['out']).read_text()
        self.assertIn('<title>The Builder</title>', html)
        self.assertIn('A repeatable method, with its limits', html)
        self.assertGreater(rendered['kept'], 0)
        # 2. Starter feed view (server timeline) opens with expected coverage count
        pipeline.refresh(self.run_def, now=now, opener=FixtureFeeds())
        feed = feed_server.Feed('builder', 'builder-feed', clock=lambda: now + 10)
        data = feed.data()
        self.assertEqual(len(data['host']['coverage']), expected_count)
        self.assertTrue(data['feed'])

    def test_add_syncs_starter_views_and_preserves_selective_custom_view_omission(self):
        prep = self._prepare([
            {'op': 'add', 'path': '/coverage_threads/feeds/lists/rust',
             'value': {'fetch': {'url': 'https://blog.rust-lang.org/feed.xml', 'max': 5}, 'keep': 'every_post'}},
        ], 'Add Rust blog')
        self.assertEqual(sorted(u['view'] for u in prep['view_sync']['updates']), ['builder', 'builder-feed'])
        self.assertEqual([o['view'] for o in prep['view_sync']['omissions']], ['custom-only'])
        self.assertEqual(prep['view_sync']['conflicts'], [])

        applied = contract_api.apply_proposal(prep['proposal'])
        self.assertEqual(sorted(applied['updated_views']), ['builder', 'builder-feed'])

        # Both starter views show all 3 lists and open cleanly; selective custom view remains untouched
        for vid in ('builder', 'builder-feed'):
            sections = [s['from'] for s in contract_api.load('view', vid)['sections']]
            self.assertEqual(sections, ['builder.feeds.github', 'builder.feeds.cloudflare', 'builder.feeds.rust'])
        self.assertEqual(contract_api.load('view', 'custom-only')['sections'], self.selective_view['sections'])

        self._assert_both_starter_views_open(3, now=NOW)

    def test_rename_updates_both_starter_and_selective_views_preserving_custom_choices(self):
        current = contract_api.load('contract', 'builder')
        gh_spec = dict(current['coverage_threads']['feeds']['lists']['github'])
        gh_spec['fetch'] = dict(gh_spec['fetch'], max=8)  # minor fetch extra tweak during rename
        prep = self._prepare([
            {'op': 'remove', 'path': '/coverage_threads/feeds/lists/github'},
            {'op': 'add', 'path': '/coverage_threads/feeds/lists/gh-blog', 'value': gh_spec},
        ], 'Rename github to gh-blog')
        self.assertEqual(prep['view_sync']['conflicts'], [])
        self.assertEqual(sorted(u['view'] for u in prep['view_sync']['updates']), ['builder', 'builder-feed', 'custom-only'])

        contract_api.apply_proposal(prep['proposal'])

        # Selective view kept its custom label and layout and did NOT inherit cloudflare
        custom = contract_api.load('view', 'custom-only')
        self.assertEqual(custom['sections'], [{'from': 'builder.feeds.gh-blog', 'label': 'My GitHub Picks', 'layout': 'lead'}])

        # Starter views updated cleanly and BOTH edition and feed open without error
        for vid in ('builder', 'builder-feed'):
            self.assertIn('builder.feeds.gh-blog', [s['from'] for s in contract_api.load('view', vid)['sections']])
        self._assert_both_starter_views_open(2, now=NOW + 60)

    def test_remove_unreferenced_list_syncs_starter_views_cleanly(self):
        prep = self._prepare([{'op': 'remove', 'path': '/coverage_threads/feeds/lists/cloudflare'}], 'Drop cloudflare')
        self.assertEqual(prep['view_sync']['conflicts'], [])
        contract_api.apply_proposal(prep['proposal'])
        for vid in ('builder', 'builder-feed'):
            self.assertEqual([s['from'] for s in contract_api.load('view', vid)['sections']], ['builder.feeds.github'])
        self.assertEqual(contract_api.load('view', 'custom-only')['sections'], self.selective_view['sections'])
        self._assert_both_starter_views_open(1, now=NOW + 120)

    def test_remove_conflict_on_selective_view_blocks_until_approved_and_decline_keeps_working(self):
        # Add a third list so selective view can reference 2 of 3 lists (remains selective)
        add_prep = self._prepare([
            {'op': 'add', 'path': '/coverage_threads/feeds/lists/rust',
             'value': {'fetch': {'url': 'https://blog.rust-lang.org/feed.xml', 'max': 5}, 'keep': 'every_post'}},
        ], 'Add rust')
        contract_api.apply_proposal(add_prep['proposal'])
        two_of_three = {
            'schema': 'attention-view/2.0',
            'id': 'custom-two',
            'title': 'Two Picks',
            'template': 'front-page',
            'sections': [
                {'from': 'builder.feeds.github', 'label': 'GH Custom', 'layout': 'lead'},
                {'from': 'builder.feeds.cloudflare', 'label': 'CF Custom'},
            ],
        }
        self.install('view', two_of_three)

        # Attempt to remove cloudflare (referenced by selective custom-two)
        prep = self._prepare([{'op': 'remove', 'path': '/coverage_threads/feeds/lists/cloudflare'}], 'Drop cloudflare')
        self.assertEqual(len(prep['view_sync']['conflicts']), 1)
        conflict = prep['view_sync']['conflicts'][0]
        self.assertEqual((conflict['view'], conflict['kind'], conflict['resolvable']),
                         ('custom-two', 'selective_remove', True))

        # Applying without --approve-conflicts fails atomically without altering contract or views
        before_contract = contract_api.load('contract', 'builder')
        with self.assertRaisesRegex(ValueError, 'View conflict requires approval'):
            contract_api.apply_proposal(prep['proposal'])
        self.assertEqual(contract_api.load('contract', 'builder'), before_contract)
        self.assertEqual(contract_api.load('view', 'custom-two'), two_of_three)

        # Declining leaves the previous setup completely usable (both edition and feed open)
        contract_api.discard_proposal(prep['proposal'])
        self._assert_both_starter_views_open(3, now=NOW + 180)

        # Re-preparing and explicitly approving conflicts updates starter + selective views cleanly
        prep2 = self._prepare([{'op': 'remove', 'path': '/coverage_threads/feeds/lists/cloudflare'}], 'Drop cloudflare')
        applied = contract_api.apply_proposal(prep2['proposal'], approve_conflicts=True)
        self.assertIn('custom-two', applied['updated_views'])
        self.assertEqual(contract_api.load('view', 'custom-two')['sections'],
                         [{'from': 'builder.feeds.github', 'label': 'GH Custom', 'layout': 'lead'}])
        self._assert_both_starter_views_open(2, now=NOW + 240)

    def test_remove_emptying_any_view_is_always_blocked(self):
        # custom-only has ONLY builder.feeds.github; removing github would empty it
        prep = self._prepare([{'op': 'remove', 'path': '/coverage_threads/feeds/lists/github'}], 'Drop github')
        self.assertEqual(len(prep['view_sync']['conflicts']), 1)
        conflict = prep['view_sync']['conflicts'][0]
        self.assertEqual((conflict['view'], conflict['kind'], conflict['resolvable']),
                         ('custom-only', 'empties_view', False))

        with self.assertRaisesRegex(ValueError, 'no sections'):
            contract_api.apply_proposal(prep['proposal'], approve_conflicts=True)
        # Contract and all views remain untouched and valid
        self.assertIn('github', contract_api.load('contract', 'builder')['coverage_threads']['feeds']['lists'])
        contract_api.check_view_against(contract_api.load('view', 'custom-only'), [contract_api.load('contract', 'builder')])

    def test_unreviewed_view_added_between_prepare_and_apply_is_refused(self):
        prep = self._prepare([
            {'op': 'add', 'path': '/coverage_threads/feeds/lists/rust',
             'value': {'fetch': {'url': 'https://blog.rust-lang.org/feed.xml', 'max': 5}, 'keep': 'every_post'}},
        ], 'Add rust')
        # Another full view is installed after prepare
        late_view = {
            'schema': 'attention-view/2.0', 'id': 'late-full', 'title': 'Late Full', 'template': 'front-page',
            'sections': [
                {'from': 'builder.feeds.github', 'label': 'GitHub'},
                {'from': 'builder.feeds.cloudflare', 'label': 'Cloudflare'},
            ],
        }
        self.install('view', late_view)
        with self.assertRaisesRegex(ValueError, 'added or changed since preparation'):
            contract_api.apply_proposal(prep['proposal'])
        # Neither contract nor late-full was mutated
        self.assertNotIn('rust', contract_api.load('contract', 'builder')['coverage_threads']['feeds']['lists'])
        self.assertEqual(contract_api.load('view', 'late-full'), late_view)

    def test_crash_recovery_finishes_pending_view_writes_idempotently(self):
        prep = self._prepare([
            {'op': 'add', 'path': '/coverage_threads/feeds/lists/rust',
             'value': {'fetch': {'url': 'https://blog.rust-lang.org/feed.xml', 'max': 5}, 'keep': 'every_post'}},
        ], 'Add rust')
        p_path = contract_api.proposal_path(prep['proposal'])
        prop = common.read_json(p_path)
        # Simulate crash right after contract was written, before views were written
        target_views = {}
        for upd in prop['view_sync']['updates']:
            v = contract_api.load('view', upd['view'])
            target_views[upd['view']] = dict(v, sections=upd['sections'])
        prop['applying'] = True
        prop['target_views'] = target_views
        common.write_json(p_path, prop)
        with contract_api.edit_lock():
            contract_api.install_document('contract', prop['contract'])
        # Retry apply_proposal must recover and finish writing the views
        recovered = contract_api.apply_proposal(prep['proposal'])
        self.assertEqual(sorted(recovered['updated_views']), ['builder', 'builder-feed'])
        self.assertFalse(p_path.exists())
        for vid in ('builder', 'builder-feed'):
            self.assertIn('builder.feeds.rust', [s['from'] for s in contract_api.load('view', vid)['sections']])

    def test_explore_drop_refuses_to_break_another_installed_view(self):
        import explore
        angle = explore.propose('builder', {
            'title': 'Drop GitHub', 'why': 'Testing conflict guard', 'kind': 'drop',
            'contract': 'builder', 'list': 'builder.feeds.github',
            'patch': [{'op': 'remove', 'path': '/coverage_threads/feeds/lists/github'}],
        }, now=NOW)
        # Dropping github would empty custom-only AND break builder-feed when not passed in --view
        with self.assertRaises(ValueError):
            explore.add('builder', angle['id'], now=NOW)
        self.assertIn('github', contract_api.load('contract', 'builder')['coverage_threads']['feeds']['lists'])
        self.assertEqual([a['status'] for a in explore.listing('builder', NOW)['angles']], ['open'])

    def test_ambiguous_many_to_one_signature_is_not_treated_as_rename(self):
        # Add a duplicate-URL list so two lists share the exact same fetch signature
        current = contract_api.load('contract', 'builder')
        gh_spec = current['coverage_threads']['feeds']['lists']['github']
        add_dup = self._prepare([{'op': 'add', 'path': '/coverage_threads/feeds/lists/github-copy', 'value': gh_spec}], 'Add copy')
        contract_api.apply_proposal(add_dup['proposal'])
        # Removing BOTH github and github-copy while adding github-merged is ambiguous (2 -> 1), NOT a rename!
        prep = self._prepare([
            {'op': 'remove', 'path': '/coverage_threads/feeds/lists/github'},
            {'op': 'remove', 'path': '/coverage_threads/feeds/lists/github-copy'},
            {'op': 'add', 'path': '/coverage_threads/feeds/lists/github-merged', 'value': gh_spec},
        ], 'Merge github lists')
        # custom-only (which only references github) must report a conflict rather than silently rewriting!
        self.assertTrue(any(c['view'] == 'custom-only' and c['kind'] == 'empties_view' for c in prep['view_sync']['conflicts']))

    def test_live_feed_contract_and_usage_reload_synced_view_without_restart(self):
        pipeline.refresh(self.run_def, now=NOW, opener=FixtureFeeds())
        live_feed = feed_server.Feed('builder', 'builder-feed', clock=lambda: NOW + 30)
        # Apply a live list addition while Feed instance is already alive
        prep = self._prepare([
            {'op': 'add', 'path': '/coverage_threads/feeds/lists/rust',
             'value': {'fetch': {'url': 'https://blog.rust-lang.org/feed.xml', 'max': 5}, 'keep': 'every_post'}},
        ], 'Add rust while open')
        contract_api.apply_proposal(prep['proposal'])
        # /contract and /usage immediately reflect the synced view section (not stale cache)
        outline = {row['list']: row for row in live_feed.contract()['lists']}
        self.assertEqual(outline['builder.feeds.rust']['section'], 'Rust Blog')
        usage_rows = {row['list']: row for row in live_feed.usage()['lists']}
        self.assertEqual(usage_rows['builder.feeds.rust']['name'], 'Rust Blog')


if __name__ == '__main__':
    unittest.main()
