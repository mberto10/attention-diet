"""Setup with filtering: ready-made classifiers, the reader's own words, and honest calibration claims."""
import copy
import io
import json
from unittest.mock import patch

from helpers import Homes, NOW, contract_api, decider, pipeline
from test_mixed_setup import gmail_items
from test_presets import FixtureFeeds
import feed_server
import presets

BUILDER = dict(presets.bundled()['builder'], sources=['github'])
MAIL = {'account': 'reader@example.com'}


def run_cli(*argv):
    out = io.StringIO()
    with patch('sys.argv', ['start.py', *argv]), patch('sys.stdout', out):
        presets.main()
    return json.loads(out.getvalue())


class FilteredSetupTests(Homes):
    def test_list_offers_classifiers_and_interfaces_without_claiming_calibration(self):
        offers = run_cli('list')
        self.assertEqual({p['classifier'] for p in offers['presets'].values()}, {'engineering', 'research', 'curiosity'})
        self.assertIn('needs-me', offers['classifiers'])
        for ident, item in offers['classifiers'].items():
            self.assertEqual(item['calibration'], presets.library()[ident].get('calibration'))
        self.assertIn('timeline', offers['themes'])
        self.assertEqual(set(offers['interfaces']), {*presets.live(), *presets.pages()})

    def test_calibration_holds_only_for_the_wording_that_was_measured(self):
        items = copy.deepcopy(presets.library())
        item = items['engineering']
        item['calibration'] = {'labels': 40, 'agreement': 0.9, 'date': '2026-12-20',
                               'version': presets.version(item['classifier'], item['keep'])}
        real = presets.read_json
        fake = lambda path: copy.deepcopy(items) if path.name == 'classifiers.json' else real(path)  # noqa: E731
        with patch('presets.read_json', side_effect=fake):
            judge = {'classifier': 'engineering'}
            row = presets.review_summary(presets.draft(BUILDER, judge=judge))['classifiers'][0]
            self.assertTrue(row['ready_made'])
            self.assertEqual(row['calibration']['labels'], 40)
            row = presets.review_summary(presets.draft(BUILDER, judge={**judge, 'focus': 'SQLite internals'}))['classifiers'][0]
            self.assertFalse(row['ready_made'])
            self.assertIsNone(row['calibration'])
            item['keep'] = {'threshold': 0.1}
            with self.assertRaisesRegex(ValueError, 'changed after it was calibrated'):
                presets.library()

    def test_draft_judges_public_sources_and_mail_with_the_readers_words(self):
        drafted = run_cli('draft', 'builder', '--sources', 'github', '--gmail', 'reader@example.com', '--parallel', 'sqlite essays',
                          '--filter', '--focus', 'SQLite internals', '--exclude', 'Release notes.', '--review')
        doc = drafted['contract']
        self.assertEqual(set(doc['classifiers']), {'engineering', 'needs-me'})
        self.assertEqual(doc['classifiers']['engineering']['interests'][-1], {'id': 'sqlite-internals', 'focus': 'SQLite internals'})
        self.assertIn('Release notes.', doc['classifiers']['engineering']['exclude'])
        self.assertNotIn('Release notes.', doc['classifiers']['needs-me']['exclude'])
        used = {f'{t}.{n}': s['classify'] for t, c in doc['coverage_threads'].items() for n, s in c['lists'].items()}
        self.assertEqual(used, {'feeds.github': 'engineering', 'email.inbox': 'needs-me', 'web.searches': 'engineering'})
        self.assertTrue(drafted['review']['costs']['model_calls'])
        self.assertIn('filtering_key', drafted['review']['costs'])
        self.assertFalse(self.home.exists())

    def test_custom_focus_alone_and_mail_alone(self):
        custom = dict(schema='attention-preset/1', id='mine', title='My feed', sources=['github'], suggestions=[], focus='Bees')
        doc = presets.draft(custom, judge={'focus': 'Bees'})
        self.assertEqual([i['focus'] for i in doc['classifiers']['interesting']['interests']], ['Bees'])
        mail = presets.draft(dict(custom, sources=[]), gmail=MAIL, judge={'focus': 'Bees'})
        self.assertEqual(set(mail['classifiers']), {'needs-me'})

    def test_wrong_filter_choices_are_refused(self):
        for judge in ({'classifier': 'needs-me'}, {'classifier': 'nope'}, {}):
            with self.assertRaises(ValueError):
                presets.draft(BUILDER, judge=judge or {'classifier': None})
        with self.assertRaisesRegex(ValueError, 'are for draft and adopt'):
            run_cli('list', '--exclude', 'x')

    def test_a_new_feed_is_always_filtered(self):
        for flags in ([], ['--filter']):  # the flag is still accepted: older commands name it
            doc = run_cli('draft', 'builder', '--sources', 'github', *flags)
            self.assertEqual(doc['coverage_threads']['feeds']['lists']['github']['classify'], 'engineering')

    def test_filtered_feed_holds_back_stories_and_pins_only_judged_mail(self):
        run = presets.install(BUILDER, gmail=MAIL, judge={'classifier': 'engineering'}, page='newspaper')
        http = decider({'approve the renewal': 0.9})
        state = pipeline.new_state(run, now=NOW)
        pipeline.collect(state, opener=FixtureFeeds(), http=http, now=NOW)
        mail = gmail_items()
        mail['items'].append(dict(mail['items'][0], identifier='msg-102', title='Weekly digest', text='Ten links.',
                                  url=mail['items'][0]['url'].replace('t101', 't102'),
                                  view_url=mail['items'][0]['url'].replace('t101', 't102')))
        pipeline.ingest(state, 'builder.email.inbox', mail, http=http, now=NOW)
        pipeline.render(state, now=NOW)
        pipeline.save(state)
        self.assertTrue(state['lists']['builder.feeds.github']['records'])
        shown = feed_server.Feed('builder', 'builder-feed', clock=lambda: NOW + 10).data()['feed']
        self.assertEqual([(i['service'], i['needs_you']) for i in shown], [('gmail', True)])

    def test_generic_and_dedicated_mail_pin_the_same_filtered_request(self):
        for ident, kwargs in [('direct', {'gmail': MAIL}), ('generic', {'connectors': [
                dict(MAIL, source='gmail', values=['in:inbox newer_than:2d'], max=20)]})]:
            with self.subTest(ident=ident):
                run = presets.install(dict(BUILDER, sources=[], id=ident), judge={'focus': 'me'}, **kwargs)
                state = pipeline.new_state(run, now=NOW)
                pipeline.collect(state, now=NOW)
                key = next(iter(state['lists']))
                pipeline.ingest(state, key, gmail_items(), http=decider({'approve': 0.95}), now=NOW)
                pipeline.render(state, now=NOW)
                pipeline.save(state)
                feed = feed_server.Feed(ident, ident + '-feed', clock=lambda: NOW + 10).data()['feed']
                self.assertEqual([(r['section'], r['needs_you']) for r in feed], [('Needs you', True)])
                self.assertEqual(state['view']['sections'][0]['layout'], 'box')
                plain = presets.draft(dict(BUILDER, sources=[], id=ident), **kwargs)
                views = presets.documents(plain, 'Mine')
                self.assertNotIn('layout', views[1][1]['sections'][0])

    def test_source_costs_and_credentials_are_disclosed_even_without_a_filter(self):
        for source, requirement in [('exa', 'EXA_API_KEY'), ('x-treg', 'treg'), ('github', 'gh')]:
            custom = dict(schema='attention-preset/1', id='mine', title='My feed', sources=[], suggestions=[], focus='code')
            for judge in (None, {'focus': 'code'}):
                with self.subTest(source=source, judge=judge):
                    doc = presets.draft(custom, connectors=[{'source': source, 'values': ['code']}], judge=judge)
                    costs = presets.review_summary(doc)['costs']
                    self.assertIn(requirement, costs['note'])
                    if source != 'github':
                        self.assertIsNone(costs['estimated_usd_per_run'])
                        self.assertIn('charge', costs['note'])
                    if judge:
                        self.assertIn('OpenRouter', costs['note'])

    def test_any_installed_source_becomes_a_stream_and_mail_is_judged_as_mail(self):
        drafted = run_cli('draft', 'custom', '--id', 'mine', '--focus', 'SQLite internals', '--filter',
                          '--connector', 'gmail', 'in:inbox label:work', '--account', 'gmail=reader@example.com',
                          '--connector', 'github', 'sqlite', 'duckdb', '--connector-max', '7',
                          '--connector', 'parallel-web', 'sqlite essays', '--connector', 'agent-web', 'sqlite news')
        threads = drafted['coverage_threads']
        self.assertEqual(threads['gmail']['account'], 'reader@example.com')
        self.assertEqual(threads['gmail']['lists']['query']['fetch'], {'query': 'in:inbox label:work', 'max': 7})
        self.assertEqual(threads['gmail']['lists']['query']['classify'], 'needs-me')  # the adapter says it is mail
        # a tool that takes the queries as one list gets a list of one, and the objective, as --parallel gives it
        self.assertEqual(threads['parallel-web']['lists']['query']['fetch'],
                         {'query': ['sqlite essays'], 'max': 7, 'objective': 'SQLite internals'})
        self.assertEqual(threads['agent-web']['lists']['query']['fetch'], {'query': 'sqlite news', 'max': 7, 'window_days': 7})
        kind, stream = next(iter(threads['github']['lists'].items()))
        self.assertEqual(stream['fetch'][kind], ['sqlite', 'duckdb'])
        self.assertEqual(stream['classify'], 'interesting')
        for wrong, message in ((['--connector', 'gmail', 'in:inbox'], 'checks an account'),
                               (['--connector', 'slack', 'general'], 'No installed source slack'),
                               (['--connector', 'github'], 'needs what to read')):
            with self.assertRaisesRegex(ValueError, message):
                run_cli('draft', 'custom', '--id', 'mine', '--focus', 'x', *wrong)

    def test_the_review_shows_the_questions_word_for_word_and_how_to_word_them(self):
        doc = presets.draft(dict(BUILDER, id='mine'), judge={'focus': 'First-hand reports of running agents', 'exclude': ['Launch posts']})
        review = presets.review_summary(doc)
        asks = [a for row in review['classifiers'] for a in row['asks']]
        self.assertTrue(any(a.endswith('Interest: First-hand reports of running agents') for a in asks))
        self.assertTrue(any(a.endswith('Exclusion: Launch posts') for a in asks))
        self.assertTrue(review['wording'])
        self.assertNotIn('wording', presets.review_summary(presets.draft(dict(BUILDER, id='plain'))))  # nothing is judged

    def test_pages_are_valid_and_the_feed_always_comes_with_them(self):
        doc = presets.draft(BUILDER, gmail=MAIL, judge={'classifier': 'engineering'})
        for page in presets.pages():
            edition, feed = (body for kind, body in presets.documents(doc, 'Mine', page=page) if kind == 'view')
            self.assertEqual((feed['interface'], feed['target']), ('feed', 'server'))
            self.assertNotIn('feedback', feed)
            if page != 'front-page':
                self.assertEqual(edition['interface'], page)
                self.assertEqual([(s['label'], s['layout']) for s in edition['sections']], [('Needs you', 'box'), ('GitHub Blog', 'lead')])


if __name__ == '__main__':
    import unittest
    unittest.main()
