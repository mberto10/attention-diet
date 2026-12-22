"""Free sources are read side by side; what each list takes, and in which order, stays as if read one by one."""
import json
import threading
import time
from unittest.mock import patch

from helpers import Homes, NOW, pipeline
from test_presets import FixtureFeeds
import github_source
import presets
from test_github import repo


def entry(name):
    return {'identifier': f'https://example.org/{name}', 'url': f'https://example.org/{name}', 'title': name, 'author': None,
            'published': None, 'text': name}


def answer(names):
    return {'entries': [entry(n) for n in names], 'charged_micro': 0,
            'coverage': {'calls': 1, 'identified': len(names), 'unidentified': 0, 'more_available': False}}


class ParallelReadTests(Homes):
    def setUp(self):
        super().setUp()
        self.run = presets.install(dict(presets.bundled()['builder'], sources=['github', 'rust']))

    def fresh(self):
        return pipeline.new_state(self.run, now=NOW)

    def split_sources(self, state):
        """The two streams as two sources, so they may be read at the same time."""
        first, second = state['lists']
        doc = state['contracts']['builder']
        threads = list(doc['coverage_threads'].values())
        lists = threads[0]['lists']
        name = second.rsplit('.', 1)[1]
        doc['coverage_threads']['other'] = {'source': 'other', 'lists': {name: lists.pop(name)}}
        state['sources']['other'] = dict(state['sources']['feed'], id='other')
        state['lists'][second]['thread'] = 'other'
        return first, second

    def test_two_free_sources_are_read_at_the_same_time(self):
        state = self.fresh()
        self.split_sources(state)
        both = threading.Barrier(2, timeout=5)  # breaks, and fails the reads, unless both are in flight

        def fetch(source, *args):
            both.wait()
            return answer([source['id']])
        with patch('adapters.fetch', side_effect=fetch):
            pipeline.collect(state, now=NOW)
        self.assertEqual([e['status'] for e in state['lists'].values()], ['done', 'done'])

    def test_the_streams_of_one_source_are_read_one_after_another(self):
        state, running, most = self.fresh(), [], []

        def fetch(source, *args):
            running.append(1)
            most.append(len(running))
            time.sleep(0.02)
            running.pop()
            return answer([str(len(most))])
        with patch('adapters.fetch', side_effect=fetch):
            pipeline.collect(state, now=NOW)
        self.assertEqual(most, [1, 1])

    def test_an_item_two_streams_find_stays_with_the_first_and_the_second_fills_up(self):
        state = self.fresh()
        first, second = self.split_sources(state)

        def fetch(source, spec, seen, *args):
            names = ['shared'] if source['id'] == 'feed' else ['shared', 'next']
            return answer([n for n in names if f'https://example.org/{n}' not in seen][:1])
        with patch('adapters.fetch', side_effect=fetch):
            pipeline.collect(state, now=NOW)
        self.assertEqual([[r['title'] for r in state['lists'][k]['records']] for k in (first, second)], [['shared'], ['next']])

    def test_a_failed_read_fails_its_stream_only(self):
        state = self.fresh()
        first, second = self.split_sources(state)

        def fetch(source, *args):
            if source['id'] == 'feed':
                raise ValueError('down')
            return answer(['a'])
        with patch('adapters.fetch', side_effect=fetch):
            pipeline.collect(state, now=NOW)
        self.assertEqual([state['lists'][k]['status'] for k in (first, second)], ['unavailable', 'done'])
        self.assertIn('down', state['lists'][first]['reason'])

    def test_a_source_that_charges_is_not_read_ahead_and_a_spent_budget_reads_nothing(self):
        state = self.fresh()
        state['sources']['feed']['access']['type'] = 'treg'
        with patch('adapters.fetch', side_effect=AssertionError):
            self.assertEqual(pipeline.read_ahead(state, None), {})
            state['budget']['usd'] = 0
            pipeline.collect(state, now=NOW)
        self.assertEqual({e['status'] for e in state['lists'].values()}, {'skipped'})

    def test_a_refresh_names_the_source_it_is_at(self):
        said = []
        pipeline.refresh(self.run, now=NOW, opener=FixtureFeeds(), progress=said.append)
        self.assertEqual(said, ['Checking web feeds, 1 of 2', 'Checking web feeds, 2 of 2'])


class ReadmeTests(Homes):
    def test_readmes_are_read_side_by_side_and_stay_with_their_repository(self):
        both = threading.Barrier(2, timeout=5)

        def run(argv):
            if 'search/repositories' in argv:
                return json.dumps({'total_count': 2, 'items': [repo('a/one', 9), repo('b/two', 8)]})
            both.wait()
            if 'a/one' in argv[-1]:
                time.sleep(0.02)
            return 'README of ' + argv[-1]
        got = github_source.fetch('query', 'x', 24, 5, runner=run, now=NOW)
        self.assertEqual([(e['title'], e['title'] in e['text']) for e in got['entries']], [('a/one', True), ('b/two', True)])
