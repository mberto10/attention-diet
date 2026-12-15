"""Whole-feed explicit feedback preview, held-out evaluation, approval/rollback and demo (MB90-4136)."""
import copy
import re
import unittest

from helpers import ROOT, Homes, common, contract_api
import calibrate
import traces


class FeedbackPreviewTests(Homes):
    def load_demo(self):
        return common.read_json(ROOT / 'evals/feed/feedback-demo.json')

    def install_demo_run(self):
        data = self.load_demo()
        c_doc = copy.deepcopy(data['contracts']['builder-demo'])
        c_doc['memory']['directory'] = str(self.state / 'builder-demo')
        c_path = self.home / '_tmp' / 'builder-demo.json'
        v_path = self.home / '_tmp' / 'builder-demo-feed.json'
        r_path = self.home / '_tmp' / 'builder-demo-run.json'
        common.write_json(c_path, c_doc)
        common.write_json(v_path, data['view'])
        common.write_json(r_path, {
            'schema': 'attention-run/2.0', 'id': 'builder-demo',
            'contracts': ['builder-demo'], 'view': 'builder-demo-feed',
            'budget': {'usd': 0.1, 'minutes': 5},
        })
        contract_api.install('contract', str(c_path))
        contract_api.install('view', str(v_path))
        contract_api.install('run', str(r_path))
        # Write completed run states + traces + explicit labels
        for st in data['states']:
            st_copy = copy.deepcopy(st)
            st_copy['contracts'] = {'builder-demo': c_doc}
            common.write_json(self.state / 'runs' / st['name'] / 'state.json', st_copy)
            records = []
            for entry in st['lists'].values():
                for r in entry['records']:
                    records.append(dict(r, classifier='builder-value', reason=r.get('reason') or 'Matched'))
            traces.write(c_doc, {'feed': {'content': 'public_posts'}}, st['name'], records)
        traces.add_labels(c_doc, data['labels'])
        return c_doc

    def test_thin_evidence_guard_and_never_learns_from_clicks(self):
        data = self.load_demo()
        # Inject fake click/open/dwell fields into states, with zero explicit labels -> never recommends!
        clicked_states = copy.deepcopy(data['states'])
        for st in clicked_states:
            st['card_state'] = {'d3-wal': 'read', 'd3-ann-keynote': 'dismissed'}
            for entry in st['lists'].values():
                for r in entry['records']:
                    r['clicked'] = True
                    r['dwell_seconds'] = 240
        res_empty = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=clicked_states,
            contracts=data['contracts'], explicit_labels=[], instruction=data['instruction'], top=5,
        )
        self.assertFalse(res_empty['evidence']['sufficient'])
        self.assertFalse(res_empty['evidence']['uses_clicks_or_dwell'])
        self.assertEqual(res_empty['evidence']['total_labels'], 0)
        self.assertEqual(res_empty['recommendation'], 'collect_more_feedback')
        self.assertIsNone(res_empty['proposed_change'])
        self.assertTrue(res_empty['evidence']['reasons'])

        # Few labels (3 total) or one-sided likes only -> still insufficient with clear explanation
        res_few = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=data['states'],
            contracts=data['contracts'], explicit_labels=data['labels'][:3], top=5,
        )
        self.assertFalse(res_few['evidence']['sufficient'])
        self.assertIsNone(res_few['proposed_change'])
        self.assertIn('need at least', ' '.join(res_few['evidence']['reasons']))

    def test_held_back_review_includes_borderline_and_excludes_hard_exclusions(self):
        data = self.load_demo()
        states = copy.deepcopy(data['states'])
        states[-1]['lists']['builder-demo.blogs.engineering']['records'].append({
            'key': 'hard-excl', 'list': 'builder-demo.blogs.engineering',
            'title': 'Sponsored webinar blast', 'kept': False, 'held': 'Excluded',
            'scores': {'relevance': 0.99, 'excluded_by': ['Sponsored webinars']},
        })
        with_held = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=states,
            contracts=data['contracts'], explicit_labels=data['labels'], top=5, include_held=True,
        )
        held_keys = {r['key'] for r in with_held['held_back_review']}
        self.assertIn('d3-held-gem', held_keys)
        self.assertNotIn('hard-excl', held_keys)

        without_held = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=states,
            contracts=data['contracts'], explicit_labels=data['labels'], top=5, include_held=False,
        )
        self.assertEqual(without_held['held_back_review'], [])

    def test_whole_feed_replay_shows_entrants_removals_movers_and_separate_holdout(self):
        res = calibrate.run_demo()
        self.assertTrue(res['evidence']['sufficient'])
        self.assertFalse(res['applied'])
        self.assertFalse(res['evidence']['uses_clicks_or_dwell'])
        self.assertEqual(res['evidence']['split_by'], 'runs')
        self.assertGreaterEqual(res['evidence']['train_count'], 10)
        self.assertGreaterEqual(res['evidence']['holdout_count'], 6)

        # Side-by-side diff shows concrete entrants, removals, movers and reasons
        diff = res['diff']
        self.assertTrue(diff['entrants'])
        self.assertTrue(diff['removals'])
        self.assertTrue(diff['movers'])
        entrant_keys = {e['key'] for e in diff['entrants']}
        removal_keys = {r['key'] for r in diff['removals']}
        self.assertIn('d3-held-gem', entrant_keys)
        self.assertIn('d3-echo-wal', removal_keys)
        echo_rem = next(r for r in diff['removals'] if r['key'] == 'd3-echo-wal')
        self.assertIn('Collapsed', echo_rem['reason'])

        # Separate held-out evaluation improves cleanly with zero regressions
        hold = res['holdout']
        self.assertGreater(hold['top_n_agreement_after'], hold['top_n_agreement_before'])
        self.assertGreater(hold['pairwise_after'], hold['pairwise_before'])
        self.assertEqual(hold['regressions'], [])
        self.assertEqual(hold['missed_essentials'], [])
        self.assertIn('level', res['uncertainty'])
        self.assertIn('note', res['uncertainty'])

    def test_bad_explicit_proposal_surfaces_held_out_regressions_and_missed_essentials(self):
        data = self.load_demo()
        # A bad change that prioritizes pure engagement & freshness, hurting first-hand likes
        bad_contract = copy.deepcopy(data['contracts']['builder-demo'])
        bad_contract['feed'] = {'days': 1, 'weights': {'relevance': 0.05, 'freshness': 0.45, 'engagement': 0.50}}
        res = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=data['states'],
            contracts=data['contracts'], explicit_labels=data['labels'],
            proposed=bad_contract, top=5,
        )
        hold = res['holdout']
        self.assertTrue(hold['regressions'], 'Bad engagement-heavy proposal must flag held-out regressions')
        self.assertTrue(hold['missed_essentials'], 'Bad proposal must surface missed essential held-out likes')
        self.assertEqual(res['recommendation'], 'caution_holdout_regression')

    def test_keep_current_on_zero_gain_and_fail_closed_private_held_and_multiday_removal_reason(self):
        data = self.load_demo()
        # 1) Already optimal cross_source contract with comment keywords + no instruction -> keep_current (no churn!)
        already_good = copy.deepcopy(data['contracts'])
        already_good['builder-demo']['feed'] = {'mode': 'cross_source', 'days': 1}
        res_good = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=data['states'],
            contracts=already_good, explicit_labels=data['labels'], instruction=None, top=4,
        )
        self.assertEqual(res_good['recommendation'], 'keep_current')
        self.assertIsNone(res_good['proposed_change'])

        # 2) Fail-closed private communication guard: held-back mail in a non-box section NEVER leaks into held_back_review
        priv_view = copy.deepcopy(data['view'])
        priv_view['sections'].append({'from': 'builder-demo.mail.inbox', 'label': 'Inbox'})
        priv_contracts = copy.deepcopy(data['contracts'])
        priv_contracts['builder-demo']['coverage_threads']['mail'] = {
            'source': 'gmail', 'lists': {'inbox': {'keep': {'threshold': 0.7}, 'classify': 'builder-value'}},
        }
        priv_states = copy.deepcopy(data['states'])
        priv_states[-1]['sources']['gmail'] = {'content': 'private_communication'}
        priv_states[-1]['lists']['builder-demo.mail.inbox'] = {'records': [{
            'key': 'priv-1', 'list': 'builder-demo.mail.inbox',
            'title': 'Private doctor appointment', 'kept': False, 'held': 'Weak match',
            'scores': {'relevance': 0.4},
        }]}
        res_priv = calibrate.feed_preview(
            run_id=data['run'], view=priv_view, states=priv_states,
            contracts=priv_contracts, explicit_labels=data['labels'], top=5, include_held=True,
        )
        self.assertNotIn('priv-1', {r['key'] for r in res_priv['held_back_review']})

        # 3) Multi-day rolling window (days=5): earlier-day item filtered by stricter keep rule reports Filtered out
        multi_contracts = copy.deepcopy(data['contracts'])
        multi_contracts['builder-demo']['feed'] = {'days': 5}
        stricter = copy.deepcopy(multi_contracts['builder-demo'])
        stricter['coverage_threads']['blogs']['lists']['community']['keep'] = {'top': 4, 'min': 0.5, 'min_evidence': 1.0}
        res_multi = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=data['states'],
            contracts=multi_contracts, explicit_labels=data['labels'], proposed=stricter, top=10,
        )
        d2_rem = next((r for r in res_multi['diff']['removals'] if r['key'] == 'd2-ann-partner'), None)
        self.assertIsNotNone(d2_rem)
        self.assertIn('Filtered out', d2_rem['reason'])

    def test_proposal_parts_the_replay_cannot_show_are_named(self):
        data = self.load_demo()

        def preview(change):
            doc = copy.deepcopy(data['contracts']['builder-demo'])
            change(doc, doc['coverage_threads']['blogs']['lists'])
            return calibrate.feed_preview(
                run_id=data['run'], view=data['view'], states=data['states'], contracts=data['contracts'],
                explicit_labels=data['labels'], proposed=doc, top=10)

        def every_post(doc, lists):
            lists['community']['keep'] = 'every_post'
            lists['community'].pop('classify')

        def interests(doc, lists):
            doc['classifiers']['builder-value']['interests'][0]['focus'] = 'Knitting'

        def new_list(doc, lists):
            lists['extra'] = copy.deepcopy(lists['community'])

        for change, path in ((every_post, '/coverage_threads/blogs/lists/community/keep'),
                             (interests, '/classifiers/builder-value/interests/0/focus'),
                             (new_list, '/coverage_threads/blogs/lists/extra')):
            res = preview(change)
            self.assertEqual(res['recommendation'], 'incomplete_preview')
            self.assertIn(path, res['proposed_change']['not_simulated'])
            self.assertIn('cannot simulate', calibrate.format_preview_markdown(res))

        # Removing a list is replayed: its items leave the feed
        res = preview(lambda doc, lists: lists.pop('community'))
        self.assertEqual(res['proposed_change']['not_simulated'], [])
        self.assertTrue(res['diff']['removals'])
        self.assertEqual({r['reason'] for r in res['diff']['removals']}, {'Its list is removed'})
        self.assertFalse([r for r in res['diff']['after_order'] if r['list'].endswith('.community')])

    def test_unbalanced_multirun_split_and_liked_reordering_and_prepare_markdown(self):
        data = self.load_demo()
        # 1) Unbalanced multi-run labels (e.g. 7 labels on Day 1 + 1 label on Day 2) must NOT falsely fail holdout size!
        day1_labels = [l for l in data['labels'] if l['run'] == '20260101T080000Z-builder-demo']
        day2_one = [l for l in data['labels'] if l['run'] == '20260103T080000Z-builder-demo'][:1]
        res_unbal = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=data['states'][:2],
            contracts=data['contracts'], explicit_labels=day1_labels + day2_one,
            instruction=data['instruction'], top=5,
        )
        self.assertTrue(res_unbal['evidence']['sufficient'])
        self.assertGreaterEqual(res_unbal['evidence']['holdout_count'], calibrate.MIN_HOLDOUT_LABELS)

        # 2) Promoting other liked items ahead of an already-#1 liked item must NOT flag false liked_demoted regression
        reord_states = copy.deepcopy(data['states'])
        # Make d3-wal rank #1 before (high likes + high relevance), then after cross_source d3-held-gem/d3-tls rank ahead of it
        for r in reord_states[-1]['lists']['builder-demo.blogs.engineering']['records']:
            if r['key'] == 'd3-wal':
                r['engagement'] = {'likes': 9900}
                r['published'] = '2026-01-05T07:45:00+00:00'
                r['scores'] = {'relevance': 0.80, 'evidence': 1.5}
            elif r['key'] == 'd3-held-gem':
                r['scores'] = {'relevance': 0.96, 'evidence': 2.0}
        res_reord = calibrate.feed_preview(
            run_id=data['run'], view=data['view'], states=reord_states,
            contracts=data['contracts'], explicit_labels=data['labels'],
            instruction=data['instruction'], top=5,
        )
        self.assertEqual(res_reord['holdout']['regressions'], [])
        self.assertEqual(res_reord['recommendation'], 'review_before_approval')

    def test_installed_approve_reject_and_undo_lifecycle(self):
        c_doc = self.install_demo_run()
        cid = c_doc['id']

        # Read-only preview never alters installed contract
        preview = calibrate.feed_preview('builder-demo', instruction='more first-hand work, fewer announcements', top=5)
        self.assertFalse(preview['applied'])
        self.assertEqual(contract_api.load('contract', cid)['revision'], 1)

        # Prepare proposal -> markdown exposes proposal ID -> reject (discard) leaves revision 1 completely untouched
        prep1 = calibrate.feed_preview(
            'builder-demo', instruction='more first-hand work, fewer announcements', top=5, prepare_proposal=True,
        )
        self.assertIn('proposal', prep1)
        md_prep = calibrate.format_preview_markdown(prep1)
        self.assertIn(prep1['proposal']['proposal'], md_prep)
        self.assertIn(f"contract.py apply --proposal {prep1['proposal']['proposal']}", md_prep)
        self.assertEqual(contract_api.load('contract', cid)['revision'], 1)
        contract_api.discard_proposal(prep1['proposal']['proposal'])
        self.assertEqual(contract_api.load('contract', cid)['revision'], 1)

        # Prepare again -> apply -> rev 2 installed, rev 1 retained in history
        prep2 = calibrate.feed_preview(
            'builder-demo', instruction='more first-hand work, fewer announcements', top=5, prepare_proposal=True,
        )
        applied = contract_api.apply_proposal(prep2['proposal']['proposal'])
        self.assertEqual(applied['revision'], 2)
        c2 = contract_api.load('contract', cid)
        self.assertEqual(c2['feed']['mode'], 'cross_source')
        self.assertTrue((contract_api.history_dir('contract', cid) / '1.json').is_file())

        # Rollback via contract.prepare_undo -> rev 3 restores legacy feed cleanly
        undo_prop = contract_api.prepare_undo(cid, 2, contract_api.digest(c2), reason='Roll back feedback change')
        undone = contract_api.apply_proposal(undo_prop['proposal'])
        self.assertEqual(undone['revision'], 3)
        c3 = contract_api.load('contract', cid)
        self.assertNotIn('mode', c3.get('feed') or {})

    def test_publishable_demo_is_valid_reproducible_and_privacy_clean(self):
        data = self.load_demo()
        contract_api.check('contract', data['contracts']['builder-demo'])
        rendered = calibrate.format_preview_markdown(calibrate.run_demo()).strip()
        demo_md = (ROOT / 'evals/feed/feedback-preview-demo.md').read_text()
        self.assertIn(rendered, demo_md)
        # Ensure zero private emails, real home paths, or credential-like tokens in publishable demo files
        combined = (ROOT / 'evals/feed/feedback-demo.json').read_text() + '\n' + demo_md
        self.assertNotRegex(combined, re.compile(r'/Users/|/home/|sk-[A-Za-z0-9]{10,}|Bearer\s+[A-Za-z0-9._-]+|@(gmail|faz|googlemail)\.', re.IGNORECASE))


if __name__ == '__main__':
    unittest.main()
