"""Sort rules: items decided by what they say, before and without the decision model."""
import copy
import unittest

from helpers import NOW, Homes, common, decider, example, pipeline, post, treg_runner
import calibrate
import contract_view
import contract_view
import sorting
import traces

GMAIL = 'mcp__4dc43b8e-5959-4408-b178-0d3267cac4fc__search_threads'
VIEW_URL = 'https://mail.google.com/mail/?authuser=maximilianbruhn1%40gmail.com#all/'
RULES = [{'name': 'linkedin', 'match': {'from': ['linkedin.com']}, 'then': 'keep'},
         {'name': 'newsletters', 'match': {'subject': ['newsletter', 'digest']}, 'then': 'drop'}]


def mail(identifier, author, title, text='hello'):
    return {'identifier': identifier, 'author': author, 'title': title, 'text': text,
            'view_url': VIEW_URL + identifier, 'published': '2027-01-14T10:00:00Z'}


class RuleTests(unittest.TestCase):
    def test_first_matching_rule_decides_and_every_named_field_must_match(self):
        rules = [{'name': 'li-messages', 'match': {'from': ['linkedin.com'], 'subject': ['message']}, 'then': 'keep'},
                 {'name': 'li-other', 'match': {'from': ['LinkedIn.com']}, 'then': 'drop'}]
        got = sorting.apply(rules, [
            {'author': 'LinkedIn <messages-noreply@linkedin.com>', 'title': 'New Message from Anna'},
            {'author': 'LinkedIn <jobs@linkedin.com>', 'title': 'Jobs for you'},
            {'author': 'Anna <anna@example.com>', 'title': 'a message'}])
        self.assertEqual([d and d['sorted'] for d in got], ['li-messages', 'li-other', None])
        self.assertTrue(got[0]['kept'])
        self.assertEqual(got[0]['reason'], 'Sorted by li-messages: from has "linkedin.com", subject has "message"')
        self.assertEqual((got[1]['kept'], got[1]['held']), (False, 'Sorted out'))

    def test_no_rules_leaves_everything_to_the_model(self):
        self.assertEqual(sorting.apply(None, [{'title': 'x'}]), [None])


class SortInRunTests(Homes):
    def setUp(self):
        super().setUp()
        contract = example('contracts/morning_attention.json')
        contract['memory']['traces'] = True
        contract['coverage_threads']['email']['lists']['inbox']['sort'] = RULES
        contract['coverage_threads']['x']['lists']['following']['sort'] = [
            {'name': 'baking', 'match': {'text': ['sourdough']}, 'then': 'drop'}]
        self.contract = self.install('contract', contract)
        self.install('view', example('views/morning.json'))
        run = example('runs/morning.json')
        run['out'] = str(self.state / 'latest' / 'morning.html')
        self.install('run', run)
        common.write_json(pipeline.adapters.following_path('Max684229882063'), {'accounts': ['friend1', 'friend2']})
        self.runner = treg_runner({
            '(from:friend1': [post('friend1', 1, text='agent memory trick'), post('friend2', 2, text='sourdough at home'),
                              post('friend2', 3, text='a surprising essay on cities')]})
        self.http = decider({'memory trick': 0.9, 'cities': 0.8, 'reply': 0.9})

    def start(self):
        state = pipeline.new_state(pipeline.contract_api.load('run', 'morning'), now=NOW)
        pipeline.collect(state, runner=self.runner, http=self.http, now=NOW)
        return state

    def ingest_mail(self, state):
        pipeline.ingest(state, 'morning_attention.email.inbox', {'via': GMAIL, 'items': [
            mail('m1', 'LinkedIn <messages-noreply@linkedin.com>', 'Anna sent you a message'),
            mail('m2', 'Ben <ben@news.example>', 'Weekly newsletter', 'please reply'),
            mail('m3', 'Clara <clara@example.com>', 'Can you reply?', 'please reply by Friday')]}, http=self.http, now=NOW)
        return {r['identifier']: r for r in state['lists']['morning_attention.email.inbox']['records']}

    def test_the_contract_outline_counts_what_rules_decided(self):
        state = self.start()
        records = self.ingest_mail(state)
        outline = contract_view.outline(pipeline.contract_api.load('run', 'morning'), pipeline.contract_api.load('view', 'morning'),
                                        {'morning_attention': self.contract}, [state], NOW)
        row = next(r for r in outline['lists'] if r['name'] == 'inbox')
        ruled = [r for r in records.values() if r.get('sorted')]
        self.assertEqual((row['judged'], row['ruled'], row['ruled_kept']), (3, len(ruled), sum(r['kept'] for r in ruled)))
        self.assertEqual((row['ruled'], row['ruled_kept']), (2, 1))
        self.assertTrue(all(r['ruled'] <= r['judged'] and r['ruled_kept'] <= r['kept'] for r in outline['lists']))

    def test_sorted_mail_skips_the_model_and_the_rest_is_judged(self):
        state = self.start()
        asked_before = len(self.http.sent)
        records = self.ingest_mail(state)
        self.assertEqual(len(self.http.sent) - asked_before, 1)  # only Clara's mail went to the model
        self.assertTrue(records['m1']['kept'])
        self.assertEqual((records['m1']['sorted'], records['m1']['model'], records['m1']['classifier']), ('linkedin', None, None))
        self.assertEqual((records['m2']['kept'], records['m2']['held']), (False, 'Sorted out'))  # though it says reply
        self.assertTrue(records['m3']['kept'])
        self.assertIsNone(records['m3'].get('sorted'))
        self.assertIn({'reason': 'Sorted out', 'count': 2}, pipeline.held_counts(state))  # with the sourdough post

    def test_dropped_items_do_not_reach_pooled_lists(self):
        state = self.start()
        following = {r['text']: r for r in state['lists']['morning_attention.x.following']['records']}
        self.assertEqual(following['sourdough at home']['sorted'], 'baking')
        pooled = [r['text'] for r in state['lists']['morning_attention.x.off-map']['records']]
        self.assertNotIn('sourdough at home', pooled)
        self.assertIn('a surprising essay on cities', [r['text'] for r in state['lists']['morning_attention.x.off-map']['records']
                                                        if r['kept']] + [r['text'] for r in following.values() if r['kept']])

    def test_traces_mark_sorted_items_and_calibrate_leaves_them_out(self):
        state = self.start()
        self.ingest_mail(state)
        pipeline.ingest(state, 'morning_attention.web.inspiring-posts', unavailable='not needed here', http=self.http, now=NOW)
        pipeline.render(state, http=self.http, now=NOW)
        contract = pipeline.contract_api.load('contract', 'morning_attention')
        rows = {r['identifier']: r for r in traces.load(contract, 'morning_attention.email.inbox')}
        self.assertEqual(rows['m1']['sorted'], 'linkedin')
        traces.add_labels(contract, [{'key': rows['m1']['key'], 'label': 'dislike'},
                                     {'key': rows['m3']['key'], 'label': 'like'}])
        report = calibrate.report(contract, 'morning_attention.email.inbox')
        self.assertEqual(report['agreement_now'], 1.0)  # the LinkedIn dislike is the rule's, not the model's
        self.assertEqual(report['traced_items'], 1)  # only Clara's mail was the model's

    def test_a_sorted_out_pool_judges_what_the_inbox_dropped(self):
        contract = pipeline.contract_api.load('contract', 'morning_attention')
        contract['coverage_threads']['email']['lists']['newsletters'] = {
            'from': ['inbox'], 'pool': 'sorted_out', 'by': ['newsletters'],
            'sort': [{'name': 'clear', 'match': {'from': ['jamesclear.com']}, 'then': 'keep'}],
            'classify': 'needs-me', 'keep': {'threshold': 0.7}}
        self.install('contract', pipeline.contract_api.check('contract', contract))
        state = self.start()
        pipeline.ingest(state, 'morning_attention.email.inbox', {'via': GMAIL, 'items': [
            mail('m1', 'LinkedIn <messages-noreply@linkedin.com>', 'Anna sent you a message'),
            mail('m2', 'James Clear <james@jamesclear.com>', '3-2-1 newsletter'),
            mail('m3', 'Ben <ben@news.example>', 'Weekly digest', 'please reply'),
            mail('m4', 'Dana <dana@news.example>', 'Newsletter: launch of our new model'),
            mail('m5', 'Clara <clara@example.com>', 'Lunch?', 'nothing to do')]}, http=self.http, now=NOW)
        pool = {r['identifier']: r for r in state['lists']['morning_attention.email.newsletters']['records']}
        self.assertEqual(set(pool), {'m2', 'm3', 'm4'})  # dropped by the newsletters rule; not LinkedIn, not Clara
        self.assertEqual((pool['m2']['sorted'], pool['m2']['kept']), ('clear', True))
        self.assertTrue(pool['m3']['kept'])  # "reply" scores 0.9 with the fake model
        self.assertFalse(pool['m4']['kept'])
        self.assertEqual(pool['m4']['classifier'], 'needs-me')
        self.assertNotIn('m5', [r['identifier'] for r in state['lists']['morning_attention.x.off-map']['records']])

    def test_by_needs_sorted_out_and_names_drop_rules(self):
        contract = copy.deepcopy(self.contract)
        lists = contract['coverage_threads']['email']['lists']
        lists['digest'] = {'from': ['inbox'], 'pool': 'not_kept', 'by': ['newsletters'], 'keep': 'every_post'}
        with self.assertRaisesRegex(ValueError, 'by goes with pool sorted_out'):
            pipeline.contract_api.check('contract', contract)
        lists['digest'] = {'from': ['inbox'], 'pool': 'sorted_out', 'by': ['linkedin'], 'keep': 'every_post'}
        with self.assertRaisesRegex(ValueError, 'drop rules of its from lists, not linkedin'):
            pipeline.contract_api.check('contract', contract)
        lists['digest']['by'] = ['newsletters']
        pipeline.contract_api.check('contract', contract)
        self.assertIn('**digest**: what inbox sorted out with newsletters', contract_view.describe(contract))

    def test_contract_checks_rule_names_and_describes_rules(self):
        contract = copy.deepcopy(self.contract)
        contract['coverage_threads']['email']['lists']['inbox']['sort'] = RULES + [RULES[0]]
        with self.assertRaisesRegex(ValueError, 'sort rule names must be unique'):
            pipeline.contract_api.check('contract', contract)
        contract['coverage_threads']['email']['lists']['inbox']['sort'] = [dict(RULES[0], then='maybe')]
        with self.assertRaises(ValueError):
            pipeline.contract_api.check('contract', contract)
        text = contract_view.describe(self.contract)
        self.assertIn('keeps items whose from has "linkedin.com" (linkedin); drops items whose subject has "newsletter" or '
                      '"digest" (newsletters), the rest, classified by needs-me', text)


if __name__ == '__main__':
    unittest.main()
