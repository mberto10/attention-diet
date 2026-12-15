"""Custom contract-defined evidence rubrics (MB90-3938)."""
import copy
import unittest

from helpers import ROOT, classify, common, contract_api, decider


class CustomRubricTests(unittest.TestCase):
    def setUp(self):
        self.example_doc = common.read_json(ROOT / 'examples/contracts/github_releases.json')

    def test_example_release_rubric_contract_validates_and_builds_custom_questions(self):
        contract_api.check('contract', self.example_doc)
        clf = self.example_doc['classifiers']['release-impact']
        asked = classify.questions(clf, 'private_communication')  # rubric activates evidence even on non-public content
        ev_q = next(q for q in asked if q['name'] == 'ev')
        self.assertEqual(ev_q['instructions'], clf['rubric']['instruction'])
        self.assertEqual(len(ev_q['levels']), 4)
        body = classify.body(clf['model'], {'identifier': 'r1', 'text': 'v3.0 drops legacy auth'}, asked)
        self.assertEqual(len(body['questions']['ev']['criteria']), 4)
        self.assertTrue(body['questions']['ev']['criteria'][3].startswith('Breaking or security: '))

    def test_custom_rubric_scoring_and_min_evidence_filter(self):
        clf = self.example_doc['classifiers']['release-impact']
        asked = classify.questions(clf, 'public_posts')
        high = classify.scores({'i1': 0.85, 'x1': 0.05, 'ev': 3.0}, asked, 0.65)
        low = classify.scores({'i1': 0.90, 'x1': 0.05, 'ev': 1.0}, asked, 0.65)
        self.assertEqual((high['evidence'], high['evidence_max'], high['evidence_label']), (3.0, 3, 'Breaking or security'))
        self.assertEqual((low['evidence'], low['evidence_label']), (1.0, 'Maintenance'))
        self.assertEqual(high['rank'], round(0.85 + 0.2 * (3.0 / 3.0), 3))
        decisions = classify.keep({'top': 5, 'min': 0.5, 'min_evidence': 2}, [({'identifier': 'a'}, high), ({'identifier': 'b'}, low)])
        self.assertEqual([d['kept'] for d in decisions], [True, False])
        self.assertEqual(decisions[1]['held'], 'Low evidence')

    def test_rubric_validation_rejects_bad_levels_duplicates_and_out_of_bounds_min_evidence(self):
        # Fewer than 2 levels
        doc = copy.deepcopy(self.example_doc)
        doc['classifiers']['release-impact']['rubric']['levels'] = [{'label': 'Only', 'description': 'One level'}]
        with self.assertRaises(ValueError):
            contract_api.check('contract', doc)

        # Duplicate level labels
        doc = copy.deepcopy(self.example_doc)
        doc['classifiers']['release-impact']['rubric']['levels'][1]['label'] = 'Noise'
        with self.assertRaisesRegex(ValueError, 'unique'):
            contract_api.check('contract', doc)

        # min_evidence exceeds rubric max level (4 levels -> max index 3)
        doc = copy.deepcopy(self.example_doc)
        doc['coverage_threads']['releases']['lists']['python-releases']['keep']['min_evidence'] = 4
        with self.assertRaisesRegex(ValueError, 'exceeds rubric max level'):
            contract_api.check('contract', doc)

        # Default 3-level rubric still rejects min_evidence > 2
        doc = copy.deepcopy(self.example_doc)
        del doc['classifiers']['release-impact']['rubric']
        doc['coverage_threads']['releases']['lists']['python-releases']['keep']['min_evidence'] = 3
        with self.assertRaisesRegex(ValueError, 'exceeds rubric max level'):
            contract_api.check('contract', doc)

        # min_evidence rejected when evidence is explicitly disabled (and rubric + evidence: false rejected)
        doc = copy.deepcopy(self.example_doc)
        doc['classifiers']['release-impact']['evidence'] = False
        with self.assertRaisesRegex(ValueError, 'rubric cannot be combined with evidence: false'):
            contract_api.check('contract', doc)

        # min_evidence rejected on private_communication when neither rubric nor evidence: true is set
        doc = copy.deepcopy(self.example_doc)
        del doc['classifiers']['release-impact']['rubric']
        doc['coverage_threads'] = {
            'email': {
                'source': 'gmail', 'account': 'reader@example.com',
                'lists': {'inbox': {'fetch': {'query': 'in:inbox'}, 'classify': 'release-impact', 'keep': {'threshold': 0.7, 'min_evidence': 1}}},
            }
        }
        with self.assertRaisesRegex(ValueError, 'evidence scoring to be enabled'):
            contract_api.check('contract', doc)

        # Legacy feed.weights rejects cross_source-only weight keys
        doc = copy.deepcopy(self.example_doc)
        doc['feed'] = {'weights': {'relevance': 0, 'freshness': 0, 'engagement': 0, 'originality': 1}}
        with self.assertRaisesRegex(ValueError, 'require feed.mode "cross_source"'):
            contract_api.check('contract', doc)

    def test_calibrate_evidence_grid_respects_custom_rubric_bounds(self):
        import calibrate
        two_level = calibrate.candidates({'top': 5}, max_evidence=1)
        self.assertTrue(all((r.get('min_evidence') or 0) <= 1 for r in two_level))
        self.assertIn(1.0, {r.get('min_evidence') for r in two_level})
        four_level = calibrate.candidates({'top': 5}, max_evidence=3)
        self.assertIn(2.0, {r.get('min_evidence') for r in four_level})
        self.assertIn(3.0, {r.get('min_evidence') for r in four_level})
        self.assertTrue(all((r.get('min_evidence') or 0) <= 3 for r in four_level))
        no_ev = calibrate.candidates({'top': 5}, max_evidence=None)
        self.assertTrue(all('min_evidence' not in r for r in no_ev))


if __name__ == '__main__':
    unittest.main()
