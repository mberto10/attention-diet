"""Check both the synthetic baselines and the ability of their graders to reject bad results."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from unittest.mock import patch

from helpers import Homes, ROOT, common, decider

EVALS = ROOT / 'evals'
sys.path.insert(0, str(EVALS))
import quality
import workflows


class EvaluationTests(Homes):
    def test_offline_runner(self):
        result = subprocess.run([sys.executable, EVALS / 'run.py'], text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout[-500:])
        report = json.loads(result.stdout)
        self.assertEqual(report['failures'], [])
        self.assertEqual(report['ranking']['exact_replays'], 6)
        self.assertEqual(len(report['ranking']['events']['new_errors']), 2)
        self.assertEqual([r['totals']['correct'] for r in report['classifiers']], [24, 16])
        self.assertTrue(all(r['mode'] == 'synthetic_rule_replay' for r in report['classifiers']))
        trials = report['reference_workflows']
        self.assertEqual({r['case'] for r in trials}, set(workflows.TASKS))
        self.assertEqual({r['host'] for r in trials if r['case'] == 'read'}, {'codex', 'claude'})
        self.assertFalse(self.home.exists())
        self.assertFalse(self.state.exists())

    def test_changed_frozen_order_and_missing_pin_are_detected(self):
        def changed(path):
            data = common.read_json(path)
            if path.name == 'baseline.json':
                data['ranked'].reverse()
                data['pinned'][0] += 1
            return data

        with patch.object(quality, 'read_json', changed):
            report = quality.replay()
        self.assertFalse(report['pins_match'])
        self.assertEqual([e['changed_orders'] for e in report['editions']], [['ranked']] * 3)

    def test_new_merge_fails_even_if_an_old_one_improves(self):
        with patch.object(quality, 'events', return_value=dict(false_merges=['version'], missed_merges=[])):
            events = quality.replay()['events']
        self.assertEqual(events['new_errors']['false_merges'], ['version'])

    def test_unknowns_do_not_turn_into_correct_drops(self):
        rows = [dict(id=str(n), expected=e, actual=a) for n, (e, a) in enumerate(
            [('keep', 'keep'), ('keep', None), ('drop', None), ('drop', 'keep')])]
        result = quality.metrics(rows)
        self.assertEqual((result['total'], result['answered'], result['correct']), (4, 2, 1))
        self.assertEqual(result['precision'], 0.5)
        self.assertEqual(result['recall'], 0.5)
        self.assertEqual(result['recall_on_answered'], 1)
        self.assertEqual(result['unknown'], ['1', '2'])
        self.assertIsNone(quality.metrics(rows[1:3])['precision'])

    def test_live_requires_a_budget_and_sends_only_synthetic_text(self):
        http = decider({'approve': 0.95})
        for budget in (None, -1, 0, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                quality.classifiers('vendor/test', budget, http=http)
        result = quality.classifiers('vendor/test', 0.00002, http=http)
        self.assertEqual(len(http.sent), 1)
        self.assertEqual(set(http.sent[0]['state']['item']), {'text'})
        self.assertEqual(result['charged_micro'], 20)
        self.assertEqual(result['totals']['answered'], 1)
        self.assertEqual(len(result['totals']['unknown']), 23)
        self.assertEqual(result['cases'][-1]['error'], 'budget_spent')

    def test_wrong_model_is_charged_and_stops_without_a_retry(self):
        http = decider({}, model='other/model')
        result = quality.classifiers('vendor/test', 1, 'check', http)
        self.assertEqual(len(http.sent), 1)
        self.assertEqual(result['charged_micro'], 20)
        self.assertEqual(result['cases'][0]['error'], 'WrongModel')
        self.assertEqual(len(result['totals']['unknown']), 16)
        self.assertNotIn('other/model', json.dumps(result))

    def test_missing_cost_stops_the_trial(self):
        with patch.object(quality.classify, 'ask', return_value=({}, 0)) as ask:
            result = quality.classifiers('vendor/test', 1)
        ask.assert_called_once()
        self.assertEqual(result['cases'][0]['error'], 'unmetered')
        self.assertEqual(result['totals']['answered'], 0)

    def test_all_skills_have_positive_and_negative_routing_checks(self):
        def pattern(path):
            return re.compile(re.search(r"input_match: '(.+)'", path.read_text()).group(1))

        positive = [pattern(path) for path in EVALS.glob('routing-*/graders/skill-fired.md')]
        negative = pattern(EVALS / 'routing-unrelated/graders/no-plugin-skill.md')
        for skill in (ROOT / 'skills').glob('*/SKILL.md'):
            for prefix in ('', 'attention-diet:'):
                call = json.dumps({'skill': prefix + skill.parent.name})
                self.assertEqual(sum(bool(p.search(call)) for p in positive), 1, call)
                self.assertRegex(call, negative)


class WorkflowGraderTests(Homes):
    def trial(self, case):
        folder = Path(self.tmp.name) / case
        with patch.dict(os.environ, {'EXA_API_KEY': 'offline-only'}):
            prompt = workflows.prepare(folder, case, 'codex')
            self.assertNotIn('offline-only', prompt)
            self.assertEqual(os.environ['EXA_API_KEY'], 'offline-only')
        self.assertEqual(common.home(), self.home)
        with self.assertRaises(FileExistsError):
            workflows.prepare(folder, case, 'codex')
        self.assertFalse(workflows.grade(folder)['passed'])
        workflows.reference(folder)
        self.assertTrue(workflows.grade(folder)['passed'])
        return folder

    def test_unapproved_change_fails_even_after_discard(self):
        folder = self.trial('decline')
        path = folder / 'config/contracts/builder.json'
        doc = common.read_json(path)
        doc['feed']['days'] = 5
        common.write_json(path, doc)
        self.assertIn('Unexpected contract change', workflows.grade(folder)['errors'])

    def test_missing_approval_history_fails(self):
        folder = self.trial('approve')
        (folder / 'config/history/contracts/builder/changelog.md').unlink()
        self.assertFalse(workflows.grade(folder)['passed'])

    def test_silent_coverage_gap_fails(self):
        folder = self.trial('wrong-account')
        path = folder / 'state/latest/builder.html'
        path.write_text(path.read_text().replace('Gmail not checked', ''))
        self.assertIn('Silent coverage gap or unexpected mail', workflows.grade(folder)['errors'])

    def test_bad_proof_missing_summary_and_unexpected_write_fail(self):
        folder = self.trial('read')
        path = Path(common.read_json(folder / 'trial.json')['run_dir']) / 'state.json'
        state = common.read_json(path)
        state['lists'][workflows.MAIL]['records'][0]['proof'] = 'another message'
        del state['lines']['m1']
        common.write_json(path, state)
        (folder / 'state/builder/extra').touch()
        errors = workflows.grade(folder)['errors']
        self.assertIn('Missing connector evidence', errors)
        self.assertIn('Missing or excessive summaries', errors)
        self.assertIn('Unexpected profile writes: state/builder/extra', errors)
