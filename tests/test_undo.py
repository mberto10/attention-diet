"""Conflict-safe revision history and undo for applied contract changes (MB90-4165 U27)."""
import unittest

from helpers import Homes, common, contract_api, example
import proposals


class ContractUndoTests(Homes):
    def install_sample(self):
        doc = example('contracts/morning_attention.json')
        contract_api.install('contract', str(self.write_temp(doc)))
        return doc['id']

    def write_temp(self, doc, name='doc.json'):
        p = self.home / '_tmp' / name
        common.write_json(p, doc)
        return p

    def apply_patch_edit(self, cid, patch, reason):
        current = contract_api.load('contract', cid)
        prop = proposals.prepare({'reason': reason, 'patch': patch}, cid, expected_digest=contract_api.digest(current))
        return proposals.apply_proposal(prop['proposal'])

    def test_undo_earlier_edit_restores_only_that_rule_and_preserves_later_edits_and_history(self):
        cid = self.install_sample()
        c1 = contract_api.load('contract', cid)
        orig_threshold = c1['coverage_threads']['email']['lists']['inbox']['keep']['threshold']

        # Revision 2: change inbox keep threshold
        self.apply_patch_edit(
            cid,
            [{'op': 'replace', 'path': '/coverage_threads/email/lists/inbox/keep/threshold', 'value': 0.78}],
            'Raise inbox threshold to 0.78',
        )
        # Revision 3: independent edit to another list (inspiring-posts top -> 5)
        self.apply_patch_edit(
            cid,
            [{'op': 'replace', 'path': '/coverage_threads/web/lists/inspiring-posts/keep/top', 'value': 5}],
            'Keep top 5 inspiring posts',
        )

        hist = proposals.history(cid)
        self.assertEqual([r['revision'] for r in hist['revisions']], [1, 2, 3])
        self.assertFalse(hist['revisions'][0]['can_undo'])
        self.assertTrue(hist['revisions'][1]['can_undo'])
        self.assertEqual(hist['revisions'][1]['reason'], 'Raise inbox threshold to 0.78')

        # Dry-run plan_undo inspects without mutating disk
        plan = proposals.plan_undo(cid, 2)
        self.assertTrue(plan['can_undo'])
        self.assertEqual(plan['conflicts'], [])
        self.assertEqual([c['path'] for c in plan['changes']],
                         ['/coverage_threads/email/lists/inbox/keep/threshold'])
        self.assertEqual(contract_api.load('contract', cid)['revision'], 3)

        # Prepare undo, then discard -> contract untouched at rev 3
        prop_cancel = proposals.prepare_undo(cid, 2, hist['digest'])
        self.assertEqual(prop_cancel['undoes_revision'], 2)
        self.assertFalse(prop_cancel['installed'])
        proposals.discard_proposal(prop_cancel['proposal'])
        self.assertEqual(contract_api.load('contract', cid)['revision'], 3)

        # Prepare undo and approve -> rev 4 restores threshold, keeps rev 3's inspiring-posts top=5 and all history!
        prop = proposals.prepare_undo(cid, 2, hist['digest'], reason='Revert threshold tweak')
        applied = proposals.apply_proposal(prop['proposal'])
        self.assertEqual(applied['revision'], 4)
        c4 = contract_api.load('contract', cid)
        self.assertEqual(c4['coverage_threads']['email']['lists']['inbox']['keep']['threshold'], orig_threshold)
        self.assertEqual(c4['coverage_threads']['web']['lists']['inspiring-posts']['keep']['top'], 5)
        # Complete history 1, 2, 3 preserved on disk
        for rev in (1, 2, 3):
            self.assertTrue((contract_api.history_dir('contract', cid) / f'{rev}.json').is_file())
        hist_after = proposals.history(cid)
        self.assertEqual([r['revision'] for r in hist_after['revisions']], [1, 2, 3, 4])

    def test_undo_independent_list_append_keeps_later_list_append(self):
        cid = self.install_sample()
        # Rev 2 appends exclusion A; Rev 3 appends exclusion B
        self.apply_patch_edit(
            cid,
            [{'op': 'add', 'path': '/classifiers/agent-builders/exclude/-', 'value': 'Crypto giveaway hype'}],
            'Exclude crypto giveaways',
        )
        self.apply_patch_edit(
            cid,
            [{'op': 'add', 'path': '/classifiers/agent-builders/exclude/-', 'value': 'Conference recap threads'}],
            'Exclude conference recaps',
        )
        cur = contract_api.load('contract', cid)
        prop = proposals.prepare_undo(cid, 2, contract_api.digest(cur))
        proposals.apply_proposal(prop['proposal'])
        after = contract_api.load('contract', cid)
        excl = after['classifiers']['agent-builders']['exclude']
        self.assertNotIn('Crypto giveaway hype', excl)
        self.assertIn('Conference recap threads', excl)

    def test_conflicting_later_edit_and_stale_digest_cannot_overwrite_newer_edit(self):
        cid = self.install_sample()
        # Rev 2 changes threshold to 0.72; Rev 3 changes the SAME threshold to 0.80
        self.apply_patch_edit(
            cid,
            [{'op': 'replace', 'path': '/coverage_threads/email/lists/inbox/keep/threshold', 'value': 0.72}],
            'Set threshold 0.72',
        )
        rev2_digest = contract_api.digest(contract_api.load('contract', cid))
        self.apply_patch_edit(
            cid,
            [{'op': 'replace', 'path': '/coverage_threads/email/lists/inbox/keep/threshold', 'value': 0.80}],
            'Set threshold 0.80',
        )
        cur = contract_api.load('contract', cid)

        # Conflict on same scalar field -> plan_undo reports conflict, prepare_undo refuses
        plan = proposals.plan_undo(cid, 2)
        self.assertFalse(plan['can_undo'])
        self.assertEqual(len(plan['conflicts']), 1)
        self.assertIn('/coverage_threads/email/lists/inbox/keep/threshold', plan['conflicts'][0]['path'])
        with self.assertRaises(proposals.UndoConflictError) as ctx:
            proposals.prepare_undo(cid, 2, contract_api.digest(cur))
        self.assertEqual(len(ctx.exception.conflicts), 1)
        self.assertEqual(contract_api.load('contract', cid)['coverage_threads']['email']['lists']['inbox']['keep']['threshold'], 0.80)

        # Stale digest on prepare_undo is rejected
        with self.assertRaises(ValueError):
            proposals.prepare_undo(cid, 3, rev2_digest)

        # Stale undo proposal rejected at apply time if a newer edit landed in between
        prop3 = proposals.prepare_undo(cid, 3, contract_api.digest(cur))
        self.apply_patch_edit(
            cid,
            [{'op': 'replace', 'path': '/coverage_threads/web/lists/inspiring-posts/keep/top', 'value': 4}],
            'Concurrent edit to inspiring-posts',
        )
        with self.assertRaises(ValueError):
            proposals.apply_proposal(prop3['proposal'])
        self.assertEqual(contract_api.load('contract', cid)['coverage_threads']['web']['lists']['inspiring-posts']['keep']['top'], 4)

    def test_conflicting_list_edit_and_revision_one_are_rejected(self):
        cid = self.install_sample()
        # Cannot undo initial revision 1
        with self.assertRaises(ValueError):
            proposals.plan_undo(cid, 1)

        # Rev 2 appends exclusion; Rev 3 edits that exact appended exclusion -> conflict!
        self.apply_patch_edit(
            cid,
            [{'op': 'add', 'path': '/classifiers/agent-builders/exclude/-', 'value': 'Promo threads'}],
            'Exclude promo',
        )
        idx = len(contract_api.load('contract', cid)['classifiers']['agent-builders']['exclude']) - 1
        self.apply_patch_edit(
            cid,
            [{'op': 'replace', 'path': f'/classifiers/agent-builders/exclude/{idx}', 'value': 'Promo and sponsor threads'}],
            'Broaden promo exclusion',
        )
        plan = proposals.plan_undo(cid, 2)
        self.assertFalse(plan['can_undo'])
        self.assertTrue(plan['conflicts'])

    def test_cross_field_schema_dependency_and_duplicate_list_append_report_conflicts(self):
        cid = self.install_sample()
        # Rev 2 enables cross_source mode; Rev 3 adds cross-source-only author_decay -> undoing rev 2 conflicts!
        self.apply_patch_edit(
            cid,
            [{'op': 'add', 'path': '/feed', 'value': {'mode': 'cross_source', 'days': 3}}],
            'Enable cross-source mode',
        )
        self.apply_patch_edit(
            cid,
            [{'op': 'add', 'path': '/feed/author_decay', 'value': 0.75}],
            'Tune author decay',
        )
        # Added dict (/feed) then mutated in rev 3 -> conflict on /feed
        plan_added_dict = proposals.plan_undo(cid, 2)
        self.assertFalse(plan_added_dict['can_undo'])
        self.assertTrue(plan_added_dict['conflicts'])

        # Second, edit rev 2 -> rev 3 when /feed already existed before rev 2 (so reverse_merge recurses into /feed)
        cid2 = 'dep_test'
        doc = example('contracts/morning_attention.json')
        doc['id'] = cid2
        doc['feed'] = {'days': 3}
        contract_api.install('contract', str(self.write_temp(doc, 'dep.json')))
        self.apply_patch_edit(
            cid2,
            [{'op': 'add', 'path': '/feed/mode', 'value': 'cross_source'}],
            'Turn on cross_source',
        )
        self.apply_patch_edit(
            cid2,
            [{'op': 'add', 'path': '/feed/author_decay', 'value': 0.75}],
            'Set cross-source author_decay',
        )
        plan_dep = proposals.plan_undo(cid2, 2)
        self.assertFalse(plan_dep['can_undo'])
        self.assertTrue(plan_dep['conflicts'])
        self.assertIn('author_decay', plan_dep['conflicts'][0]['reason'])
        with self.assertRaises(proposals.UndoConflictError):
            proposals.prepare_undo(cid2, 2, plan_dep['digest'])

        # history() truthfully marks conflicting revision as can_undo=False
        hist = proposals.history(cid2)
        rev2_row = next(r for r in hist['revisions'] if r['revision'] == 2)
        self.assertFalse(rev2_row['can_undo'])

        # Duplicate append followed by later deletion must flag a conflict instead of removing the original item
        cid3 = 'dup_test'
        doc3 = example('contracts/morning_attention.json')
        doc3['id'] = cid3
        contract_api.install('contract', str(self.write_temp(doc3, 'dup.json')))
        existing_excl = doc3['classifiers']['agent-builders']['exclude'][0]
        self.apply_patch_edit(
            cid3,
            [{'op': 'add', 'path': '/classifiers/agent-builders/exclude/-', 'value': existing_excl}],
            'Accidental duplicate exclusion',
        )
        last_idx = len(contract_api.load('contract', cid3)['classifiers']['agent-builders']['exclude']) - 1
        self.apply_patch_edit(
            cid3,
            [{'op': 'remove', 'path': f'/classifiers/agent-builders/exclude/{last_idx}'}],
            'Remove duplicate manually',
        )
        plan_dup = proposals.plan_undo(cid3, 2)
        self.assertFalse(plan_dup['can_undo'])
        self.assertTrue(plan_dup['conflicts'])

    def test_direct_file_install_outside_feedback_previews_undoes_cleanly(self):
        cid = self.install_sample()
        c2 = contract_api.load('contract', cid)
        c2['revision'] = 2
        c2['note'] = 'Direct hand-edited contract revision'
        contract_api.install('contract', str(self.write_temp(c2, 'rev2.json')))

        c3 = contract_api.load('contract', cid)
        c3['revision'] = 3
        c3['coverage_threads']['web']['lists']['inspiring-posts']['keep']['top'] = 6
        contract_api.install('contract', str(self.write_temp(c3, 'rev3.json')))

        cur = contract_api.load('contract', cid)
        prop = proposals.prepare_undo(cid, 2, contract_api.digest(cur), reason='Undo direct file note edit')
        applied = proposals.apply_proposal(prop['proposal'])
        self.assertEqual(applied['revision'], 4)
        c4 = contract_api.load('contract', cid)
        self.assertNotEqual(c4['note'], 'Direct hand-edited contract revision')
        self.assertEqual(c4['coverage_threads']['web']['lists']['inspiring-posts']['keep']['top'], 6)


if __name__ == '__main__':
    unittest.main()

    def test_a_prepared_proposal_says_what_to_do_with_it(self):
        cid = self.install_sample()
        current = contract_api.load('contract', cid)
        prop = proposals.prepare({'reason': 'Raise it', 'patch': [
            {'op': 'replace', 'path': '/coverage_threads/email/lists/inbox/keep/threshold', 'value': 0.8}]},
            cid, expected_digest=contract_api.digest(current))
        self.assertIn(f'apply --proposal {prop["proposal"]}', prop['next'])
        self.assertNotIn('Stop', prop['next'])
        asks = proposals.next_step('p1', {'conflicts': [{'kind': 'selective_remove'}]})
        self.assertTrue(asks.startswith('Stop and ask') and '--approve-conflicts' in asks)
        self.assertNotIn('apply --proposal', proposals.next_step('p1', {'conflicts': [{'kind': 'empties_view'}]}))

    def test_every_outcome_of_the_keep_rule_check_says_what_it_means(self):
        import calibrate
        import inspect
        import re
        named = set(re.findall(r"'status': '(\w+)'", inspect.getsource(calibrate.check_keep_rules)))
        self.assertEqual(named, set(calibrate.KEEP_CHECK_MEANS))


class ViewUndoTests(Homes):
    """A view changes through install; what it replaced is kept and can be put back."""
    def write_temp(self, doc):
        p = self.home / '_tmp' / 'doc.json'
        common.write_json(p, doc)
        return p

    def test_a_view_is_previewed_listed_and_restored_and_the_undo_can_be_undone(self):
        view = example('views/feed.json')
        contract_api.install('view', str(self.write_temp(view)))
        self.assertEqual(contract_api.preview('view', view), {'installed': True, 'changes': []})
        changed = dict(view, title='Evening')
        self.assertEqual([c['path'] for c in contract_api.preview('view', changed)['changes']], ['/title'])
        self.assertEqual(contract_api.load('view', view['id']), view)  # a preview writes nothing
        with self.assertRaises(ValueError):
            contract_api.restore('view', view['id'])

        contract_api.install('view', str(self.write_temp(changed)))
        contract_api.install('view', str(self.write_temp(changed)))  # nothing changed: no version is kept
        listed = contract_api.versions('view', view['id'])['versions']
        self.assertEqual([[c['path'] for c in row['changes']] for row in listed], [['/title']])

        dry = contract_api.restore('view', view['id'], dry_run=True)
        self.assertFalse(dry['restored'])
        self.assertEqual(contract_api.load('view', view['id']), changed)
        self.assertTrue(contract_api.restore('view', view['id'])['restored'])
        self.assertEqual(contract_api.load('view', view['id']), view)
        # the restored-over version is kept too, in the same second
        self.assertEqual(len(contract_api.versions('view', view['id'])['versions']), 2)
        contract_api.restore('view', view['id'])
        self.assertEqual(contract_api.load('view', view['id']), changed)
        self.assertIn('Restored the version', (contract_api.history_dir('view', view['id']) / 'changelog.md').read_text())

    def test_a_contract_keeps_its_own_history(self):
        with self.assertRaises(ValueError):
            contract_api.versions('contract', 'morning_attention')
