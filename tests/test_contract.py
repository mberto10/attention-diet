"""Contracts, views, runs and sources: validation, references between them, proposals."""
import json
from pathlib import Path
import unittest

from helpers import ROOT, Homes, contract_api, example


class ValidationTests(unittest.TestCase):
    def test_examples_and_template_validate(self):
        contract_api.check('contract', example('contracts/morning_attention.json'))
        contract_api.check('view', example('views/morning.json'))
        contract_api.check('run', example('runs/morning.json'))
        contract_api.check('contract', json.loads((ROOT / 'templates/contract.json').read_text()))
        for source in ('x-treg', 'gmail', 'parallel-web', 'feed'):
            contract_api.load('source', source)

    def broken(self, change, message):
        document = example('contracts/morning_attention.json')
        change(document)
        with self.assertRaisesRegex(ValueError, message):
            contract_api.check('contract', document)

    def test_references_between_lists_classifiers_and_sources(self):
        x = lambda d: d['coverage_threads']['x']['lists']
        self.broken(lambda d: x(d)['following'].update(classify='nobody'), 'unknown classifier')
        self.broken(lambda d: x(d)['people'].update(classify='agent-builders'), 'every_post needs no classifier')
        self.broken(lambda d: x(d)['off-map'].update({'from': ['people', 'ghost']}), 'from names a fetched list')
        self.broken(lambda d: x(d)['following']['fetch'].update(query='also'), 'exactly one of')
        self.broken(lambda d: d['coverage_threads']['email'].pop('account'), 'checks an account')
        self.broken(lambda d: d['coverage_threads']['x'].update(source='nowhere'), 'not installed: nowhere')
        self.broken(lambda d: d['classifiers']['needs-me'].update(model=''), 'model')

    def test_the_feed_block_is_optional_and_holds_the_ranking_weights(self):
        document = example('contracts/morning_attention.json')
        self.assertNotIn('feed', document)
        contract_api.check('contract', document)
        document['feed'] = {'weights': {'relevance': 0.6, 'freshness': 0.4, 'engagement': 0}, 'freshness_hours': 48,
                            'repeat_decay': 0.9, 'days': 2}
        contract_api.check('contract', document)
        contract_api.check('contract', dict(document, feed={'days': 5}))
        self.broken(lambda d: d.update(feed={'weights': {'novelty': 1}}), 'novelty')
        self.broken(lambda d: d.update(feed={'days': 0}), 'days')
        self.broken(lambda d: d.update(feed={'repeat_decay': 1.5}), 'repeat_decay')
        self.broken(lambda d: d.update(feed={'weights': {'relevance': 0, 'freshness': 0, 'engagement': 0}}), 'at least one weight')

    def test_a_list_either_fetches_or_pools(self):
        self.broken(lambda d: d['coverage_threads']['x']['lists']['off-map'].update(fetch={'query': 'x'}), 'off-map')

    def test_view_sections_must_name_lists_the_run_loads(self):
        contract = example('contracts/morning_attention.json')
        view = example('views/morning.json')
        contract_api.check_view_against(view, [contract])
        view['sections'].append({'from': 'morning_attention.x.ghost', 'label': 'Ghost'})
        with self.assertRaisesRegex(ValueError, 'no list'):
            contract_api.check_view_against(view, [contract])
        with self.assertRaisesRegex(ValueError, 'does not load'):
            contract_api.check_view_against(example('views/morning.json'), [])


class ProposalTests(Homes):
    def test_the_feed_block_changes_through_a_proposal(self):
        self.install('contract', example('contracts/morning_attention.json'))
        prepared = contract_api.prepare({'reason': 'Newest first in the feed', 'patch': [
            {'op': 'add', 'path': '/feed', 'value': {'weights': {'freshness': 0.6}}}]}, 'morning_attention',
            expected_digest=contract_api.digest(contract_api.load('contract', 'morning_attention')))
        self.assertEqual(prepared['changes'][0]['path'], '/feed')
        contract_api.apply_proposal(prepared['proposal'])
        self.assertEqual(contract_api.load('contract', 'morning_attention')['feed'], {'weights': {'freshness': 0.6}})

    def test_prepare_apply_keeps_history_and_a_changelog(self):
        self.install('contract', example('contracts/morning_attention.json'))
        resolved = contract_api.load('contract', 'morning_attention')
        prepared = contract_api.prepare({'reason': 'Read fewer following posts', 'patch': [
            {'op': 'replace', 'path': '/coverage_threads/x/lists/following/keep/top_share', 'value': 0.1}]},
            'morning_attention', expected_digest=contract_api.digest(resolved))
        self.assertEqual(prepared['revision'], 2)
        self.assertEqual(prepared['changes'][0]['path'], '/coverage_threads/x/lists/following/keep/top_share')
        applied = contract_api.apply_proposal(prepared['proposal'])
        self.assertTrue((contract_api.history_dir('contract', 'morning_attention') / '1.json').is_file())
        self.assertIn('Read fewer following posts', Path(applied['changelog']).read_text())
        with self.assertRaisesRegex(ValueError, 'base digest'):
            contract_api.prepare({'reason': 'stale', 'patch': [{'op': 'remove', 'path': '/note'}]}, 'morning_attention',
                                 expected_digest=contract_api.digest(resolved))

    def test_a_new_contract_starts_from_the_template_and_owned_fields_stay_put(self):
        prepared = contract_api.prepare({'reason': 'First contract', 'patch': [
            {'op': 'replace', 'path': '/note', 'value': 'Morning reading'}]}, 'reading', new=True)
        contract_api.apply_proposal(prepared['proposal'])
        self.assertEqual(contract_api.load('contract', 'reading')['revision'], 1)
        with self.assertRaisesRegex(ValueError, 'owns id'):
            contract_api.apply_patch(contract_api.load('contract', 'reading'), [{'op': 'replace', 'path': '/id', 'value': 'x'}])

    def test_inventory_lists_every_kind(self):
        self.install('contract', example('contracts/morning_attention.json'))
        self.install('view', example('views/morning.json'))
        found = contract_api.inventory()
        self.assertEqual([c['id'] for c in found['contracts']], ['morning_attention'])
        self.assertEqual(found['contracts'][0]['threads']['web']['source'], 'parallel-web')
        self.assertIn('x-treg', [s['id'] for s in found['sources']])
        self.assertEqual([v['id'] for v in found['views']], ['morning'])


if __name__ == '__main__':
    unittest.main()
