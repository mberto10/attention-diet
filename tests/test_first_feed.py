"""What a stranger's first days need: a draft tried before it is agreed, one feed at one address, and rules that
count for the stories already there."""
import copy
import json
import threading
import unittest
from unittest.mock import patch
import urllib.request

from helpers import Homes, NOW, common, contract_api, decider, pipeline
from test_presets import FixtureFeeds
import classify
import explore
import feed_server
import presets
import proposals
import rules_changed
import ranking
import themes
import traces

SPEC = {'schema': 'attention-preset/1', 'id': 'mine', 'title': 'My feed', 'focus': 'methods; gardening', 'sources': ['github'], 'suggestions': []}
JUDGE = {'focus': ['Repeatable methods', 'Vegetable gardening']}



def second(scores):
    """Only the second interest, the one these tests reword, finds anything."""
    asked = decider(scores)

    def http(url, key, body):
        reply = asked(url, key, body)
        if 'i1' in reply['answers']:
            reply['answers']['i1'] = {'type': 'noul', 'noul': 0.05}
        return reply
    http.sent = asked.sent
    return http


class FirstFeedTests(Homes):
    def feed(self, now=NOW):
        view = contract_api.load('view', 'mine-feed')
        return [r['title'] for r in ranking.order('mine', view, now, {'mine': contract_api.load('contract', 'mine')})['ranked']]

    def test_each_subject_is_an_interest_of_its_own(self):
        doc = presets.draft(SPEC, judge={'focus': ['Vegetable gardening', 'Medicine shortages', 'Vegetable gardening', '園芸']})
        self.assertEqual([i['id'] for i in doc['classifiers']['interesting']['interests']],
                         ['vegetable-gardening', 'medicine-shortages', 'in-your-words'])
        self.assertEqual(doc['coverage_threads']['feeds']['lists']['github']['fetch']['window_days'], presets.FILTERED_DAYS)

    def test_a_check_shows_its_stories_in_the_feed_unless_a_page_was_chosen(self):
        doc = presets.draft(SPEC, judge=JUDGE)
        self.assertEqual(presets.documents(doc, 'Mine')[2][1]['view'], 'mine-feed')
        self.assertEqual(presets.documents(doc, 'Mine', page='newspaper')[2][1]['view'], 'mine')

    def test_a_draft_can_be_tried_and_leaves_nothing_behind(self):
        http = decider({'repeatable': 0.9})
        tried = presets.try_out(SPEC, judge=JUDGE, refresh=lambda run: pipeline.refresh(run, now=NOW, opener=FixtureFeeds(), http=http))
        self.assertEqual(tried['stories'], sum(tried['per_interest'].values()))
        self.assertGreater(tried['stories'], 0)
        self.assertTrue(any('too few for a first feed' in n for n in tried['notes']))
        self.assertFalse(self.home.exists() or self.state.exists())
        with self.assertRaisesRegex(ValueError, 'reads public sites'):
            presets.try_out(dict(SPEC, sources=[]), judge=JUDGE)

    def test_a_trial_shows_what_no_subject_asked_about(self):
        run = lambda: presets.try_out(SPEC, judge=JUDGE, refresh=lambda run: pipeline.refresh(
            run, now=NOW, opener=FixtureFeeds(), http=decider({'repeatable': 0.9})))  # noqa: E731
        with patch.object(presets, 'NEAR_MISSES', 0):
            tried = run()
        self.assertEqual(tried['just_missed'], [])
        self.assertTrue(tried['passed_over'])
        self.assertEqual(run()['passed_over'], [])  # the near misses show them all

    def test_a_trial_shows_the_first_ten_closely_and_what_each_exclusion_costs(self):
        def tried(scores, exclude=()):
            return presets.try_out(SPEC, judge={**JUDGE, 'exclude': list(exclude)}, refresh=lambda run: pipeline.refresh(
                run, now=NOW, opener=FixtureFeeds(), http=decider(scores)))
        before = tried({'repeatable': 0.9})
        self.assertEqual(before['per_exclusion'], {})
        self.assertTrue(all('starts' in r and len(r['starts']) <= 200 for r in before['first_ten']))
        self.assertEqual(len(before['first_ten']) + len(before['would_show']), min(before['stories'], 40))
        with patch.object(classify, 'scores', wraps=classify.scores) as judged:
            def excluded(answers, asked, at):
                out = judged._mock_wraps(answers, asked, at)
                return {**out, 'relevance': 0.9 if out['relevance'] >= 0.6 else 0.1, 'excluded_by': ['Release notes']}
            judged.side_effect = excluded
            after = tried({'repeatable': 0.9}, ['Release notes'])
        self.assertEqual(after['stories'], 0)
        self.assertEqual(after['per_exclusion']['Release notes']['stories'], before['stories'])  # weak matches were never at stake
        self.assertLessEqual(len(after['per_exclusion']['Release notes']['such_as']), 5)

    def start(self, http):
        run = presets.install(SPEC, judge=JUDGE)
        pipeline.refresh(run, now=NOW, opener=FixtureFeeds(), http=http)
        return run

    def change(self, patch_):
        current = contract_api.load('contract', 'mine')
        proposal = proposals.prepare({'reason': 'less', 'patch': patch_}, 'mine', expected_digest=common.digest(current))
        proposals.apply_proposal(proposal['proposal'])

    def test_a_changed_rule_counts_for_the_stories_in_the_feed_and_undo_brings_them_back(self):
        everything = second({'': 0.9})
        run = self.start(everything)
        before = self.feed()
        self.assertGreater(len(before), 1)
        only_method = second({'repeatable': 0.9})
        patch_ = [{'op': 'replace', 'path': '/classifiers/interesting/interests/1/focus', 'value': 'Tomatoes'}]
        seen = explore.effect('mine', {'contract': 'mine', 'patch': patch_}, http=only_method, now=NOW + 60)
        self.assertEqual(self.feed(), before)  # looking changes nothing
        self.assertEqual(len(seen['would_leave']), len(before) - 1)
        self.assertTrue(all(set(body['questions']) == {'i2'} for body in only_method.sent))  # only what was reworded
        self.change(patch_)
        result = pipeline.refresh(run, now=NOW + 120, opener=FixtureFeeds(), http=self.unasked)  # as previewed
        self.assertTrue(any('left the feed' in n for n in result['notices']))
        self.assertEqual({r['title'] for r in result['left_feed']}, {r['title'] for r in seen['would_leave']})
        after = self.feed(NOW + 200)
        self.assertEqual(len(after), 1)
        self.assertNotIn(after[0], [r['title'] for r in seen['would_leave']])
        again = pipeline.refresh(run, now=NOW + 240, opener=FixtureFeeds(), http=self.unasked)  # the same rules: nobody is asked twice
        self.assertEqual(again['kept'], 0)
        contract = contract_api.load('contract', 'mine')
        self.change([{'op': 'replace', 'path': '/classifiers/interesting/interests/1/focus', 'value': 'Vegetable gardening'}])
        self.assertNotEqual(contract, contract_api.load('contract', 'mine'))
        pipeline.refresh(run, now=NOW + 300, opener=FixtureFeeds(), http=self.unasked)  # an undo needs no new answers
        self.assertEqual(sorted(self.feed(NOW + 400)), sorted(before))

    def test_a_stream_counts_as_read_only_from_the_place_it_was_read(self):
        run = self.start(second({'': 0.9}))
        contract = contract_api.load('contract', 'mine')
        (thread, spec), = contract['coverage_threads'].items()
        first = next(iter(spec['lists']))
        path = f'/coverage_threads/{thread}/lists'
        keys = {f'mine.{thread}.{name}' for name in spec['lists']}
        self.assertEqual(set(pipeline.new_state(run, now=NOW + 60)['read_before']), keys)
        self.change([{'op': 'add', 'path': f'{path}/another', 'value': spec['lists'][first]}])
        self.assertEqual(set(pipeline.new_state(run, now=NOW + 61)['read_before']), keys)  # new, whatever others read
        self.change([{'op': 'replace', 'path': f'{path}/{first}/fetch/url', 'value': 'https://elsewhere.example/feed'}])
        self.assertEqual(set(pipeline.new_state(run, now=NOW + 62)['read_before']), keys - {f'mine.{thread}.{first}'})

    def unasked(self, *_args, **_kwargs):
        raise AssertionError('No model call expected')

    def test_only_an_answer_of_the_model_that_was_asked_is_remembered(self):
        entry, asked = {'title': 'Tomatoes'}, classify.questions({'interests': [{'id': 'a', 'focus': 'Tomatoes'}]}, 'articles')
        for model, served, kept in (('~google/gemini-decision-latest', 'google/gemini-decision-2', True), ('typesafe/jev-1.16', 'other/model', False)):
            fresh = {}
            call = rules_changed.remembering({}, fresh, decider({'': 0.9}, model=served), [model])
            if kept:
                first = classify.ask(model, entry, asked, call)
                again = rules_changed.remembering(fresh, {}, self.unasked, [model])
                self.assertEqual(classify.ask(model, entry, asked, again)[0], first[0])
            else:
                with self.assertRaises(classify.WrongModel):
                    classify.ask(model, entry, asked, call)
                self.assertEqual(fresh, {})

    def test_a_story_rated_up_stays(self):
        run = self.start(second({'': 0.9}))
        contract = contract_api.load('contract', 'mine')
        row = next(r for r in traces.load(contract) if r['kept'])
        traces.add_labels(contract, [{'key': row['key'], 'list': row['list'], 'label': 'like'}])
        self.change([{'op': 'replace', 'path': '/classifiers/interesting/interests/1/focus', 'value': 'Tomatoes'}])
        pipeline.refresh(run, now=NOW + 120, opener=FixtureFeeds(), http=second({'nothing at all': 0.9}))
        self.assertEqual(self.feed(NOW + 200), [row['title']])
        again = pipeline.refresh(run, now=NOW + 300, opener=FixtureFeeds(), http=self.unasked)
        self.assertEqual((again['kept'], self.feed(NOW + 400)), (0, [row['title']]))

    def test_what_the_preview_promises_appears_even_when_the_source_no_longer_lists_it(self):
        run = self.start(second({'repeatable': 0.9}))
        few = self.feed()
        patch_ = [{'op': 'replace', 'path': '/classifiers/interesting/interests/1/focus', 'value': 'Anything'}]
        promised = explore.effect('mine', {'contract': 'mine', 'patch': patch_}, http=second({'': 0.9}), now=NOW + 60)['would_appear']
        self.assertTrue(promised)
        self.change(patch_)

        class Gone:
            def open(self, request, timeout):
                raise OSError('offline')
        pipeline.refresh(run, now=NOW + 120, opener=Gone(), http=second({'': 0.9}))
        self.assertEqual(sorted(self.feed(NOW + 200)), sorted(few + [r['title'] for r in promised]))

    def test_a_check_after_setup_brings_only_what_is_new(self):
        run = self.start(decider({'': 0.9}))
        state = pipeline.new_state(run, now=NOW + 60)
        pipeline.skip_refreshed(state)
        pipeline.collect(state, opener=FixtureFeeds(), now=NOW + 60, http=self.unasked)
        self.assertEqual(pipeline.kept_records(state), [])

    def test_a_feed_keeps_its_address_and_is_not_opened_twice(self):
        self.start(decider({'': 0.9}))
        servers = []

        def run_server(server, launch=False):
            servers.append(server)
            threading.Thread(target=server.serve_forever, daemon=True).start()

        with patch('feed_server.run_server', run_server), patch('builtins.print') as printed:
            feed_server.serve('mine', 'mine-feed')
            port = servers[0].server_address[1]
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/whoami') as answer:
                self.assertEqual(json.loads(answer.read())['run'], 'mine')
            feed_server.serve('mine', None)
            self.assertEqual(len(servers), 1)
            self.assertIn(f':{port}/', str(printed.call_args_list))
            servers[0].shutdown()
            servers[0].server_close()
            feed_server.serve('mine', 'mine-feed')
        self.assertEqual(servers[1].server_address[1], port)
        servers[1].shutdown()
        servers[1].server_close()

    def test_a_check_right_after_a_look_still_brings_new_stories(self):
        self.start(decider({'': 0.9}))
        clock = [NOW + 60]
        feed = feed_server.Feed('mine', 'mine-feed', clock=lambda: clock[0])
        feed.look({})
        state = copy.deepcopy(pipeline.history.run_states('mine')[0])
        entry = state['lists']['mine.feeds.github']
        entry['records'] = [dict(entry['records'][0], key='https://new.example/', title='Later', url='https://new.example/')]
        entry['checked_at'] = NOW + 75  # the check began before the look and read this site after it
        pipeline.save({**state, 'dir': str(pipeline.history.claim('later')), 'started': NOW + 50})
        clock[0] = NOW + 90
        for _ in range(2):  # and a reload keeps the mark
            self.assertEqual([i['title'] for i in feed.data()['feed'] if i.get('fresh')], ['Later'])
            feed.look({})
            clock[0] += 5

    def test_the_agents_line_goes_under_the_sources_headline_and_says_whose_it_is(self):
        self.start(decider({'': 0.9}))
        state = pipeline.history.run_states('mine')[0]
        record = next(r for e in state['lists'].values() for r in e['records'] if r['kept'])
        folder = next(p.parent for p in self.state.rglob('state.json') if record['key'] in p.read_text())
        saved = common.read_json(folder / 'state.json')
        common.write_json(folder / 'state.json', {**saved, 'lines': {record['key']: 'What the agent wrote'}})
        pipeline.history.CACHE.clear() if hasattr(pipeline.history, 'CACHE') else None
        story = next(i for i in feed_server.Feed('mine', 'mine-feed', clock=lambda: NOW + 60).data()['feed'] if i['key'] == record['key'])
        self.assertIn('“Repeatable methods”', story['reason'])  # the reader's words, not the interest's id
        self.assertEqual((story['title'], story['excerpt'], story['written']), (record['title'], 'What the agent wrote', True))

    def test_a_design_is_tried_on_the_readers_own_stories_without_touching_their_marks(self):
        self.start(decider({'': 0.9}))
        common.write_private(self.home / '.env', 'OPENROUTER_API_KEY=invented\n')
        (self.home / 'interfaces').mkdir(exist_ok=True)
        themes.install(dict(themes.resolve('folio')[1], id='sunday', name='Sunday'))

        def everything():
            return {str(p): p.read_bytes() for base in (self.home, self.state) for p in base.rglob('*') if p.is_file()}
        before, tried = everything(), []

        def run_server(server, launch=False):
            feed = server.feed
            story = feed.data()['feed'][0]
            self.assertTrue(feed.data()['host']['copy'])
            feed.label({'key': story['key'], 'list': story['list'], 'run': story['run'], 'label': 'like'})
            feed.look({})
            self.assertEqual([i['label'] for i in feed.data()['feed'] if i['key'] == story['key']], ['like'])
            self.assertFalse((common.home() / '.env').exists())
            self.assertTrue((common.home() / 'interfaces').is_symlink())
            tried.append(contract_api.load('view', 'mine-feed')['interface'])
            server.server_close()
        with patch('feed_server.run_server', run_server), \
                patch('sys.argv', ['start.py', 'preview', 'mine', '--interface', 'posters', '--no-browser', '--theme', 'sunday']):
            presets.main()
        self.assertEqual((tried, everything()), (['posters'], before))

    def test_what_came_since_the_last_look_is_new_and_comes_first(self):
        self.start(decider({'': 0.9}))
        clock = [NOW + 10]
        feed = feed_server.Feed('mine', 'mine-feed', clock=lambda: clock[0])

        def new():
            return [i['title'] for i in feed.data()['feed'] if i.get('fresh')]
        self.assertEqual(new(), [])  # a first look: nothing to tell anything from
        feed.look({})
        state = copy.deepcopy(pipeline.history.run_states('mine')[0])
        record = dict(state['lists']['mine.feeds.github']['records'][0], key='https://new.example/', title='Later',
                      url='https://new.example/', rank=0.61)
        state['lists']['mine.feeds.github']['records'] = [record]
        pipeline.save({**state, 'dir': str(pipeline.history.claim('later')), 'started': NOW + 3600})
        clock[0] = NOW + 3700
        self.assertEqual(new(), ['Later'])
        self.assertEqual(feed.data()['feed'][0]['title'], 'Later')
        feed.look({})
        clock[0] += 60
        self.assertEqual(new(), ['Later'])  # a reload right away does not take it away
        feed.look({})
        clock[0] += 70  # each reload counts from the first page of the look, not from the last one
        self.assertEqual(new(), [])
        self.assertEqual(feed.data()['host']['looked'], feed_server.iso(NOW + 3700))


if __name__ == '__main__':
    unittest.main()
