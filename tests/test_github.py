"""The github adapter: search, drop shown, read READMEs, hand entries to the pipeline. No network."""
import json
import unittest

from helpers import NOW, Homes, decider, example, pipeline
import adapters
import github_source

README = """<p align="center"><img src="logo.png"></p>

# Agent Kit [![CI](https://img.shields.io/badge/ci-passing-green)](https://ci)

![demo](demo.gif)

**Agent Kit** gives your coding agent a memory. See the [docs](https://docs.example).

```bash
pip install agent-kit
```
"""


def repo(name, stars, description='', **extra):
    return {'full_name': name, 'html_url': f'https://github.com/{name}', 'description': description,
            'stargazers_count': stars, 'language': 'Python', 'topics': ['agents'], 'created_at': '2027-01-14T10:00:00Z',
            'owner': {'login': name.split('/')[0]}, **extra}


def gh_runner(items, readmes=None, total=None):
    """A fake gh CLI: search answers with items, readme answers by repository; records every call."""
    calls = []

    def run(argv):
        calls.append(argv)
        if 'search/repositories' in argv:
            return json.dumps({'total_count': total if total is not None else len(items), 'items': items})
        name = argv[-1].removeprefix('repos/').removesuffix('/readme')
        if name not in (readmes or {}):
            raise ValueError('gh call failed: HTTP 404: Not Found')
        return readmes[name]

    run.calls = calls
    return run


class GithubSourceTests(unittest.TestCase):
    def test_new_repos_searches_the_window_and_reads_readmes_of_unseen_candidates(self):
        runner = gh_runner([repo('a/kit', 900, 'Memory for coding agents'), repo('b/old', 800),
                            repo('c/fork', 700, fork=True), repo('d/gone', 600, archived=True), repo('e/game', 500, 'A game')],
                           {'a/kit': README})
        got = github_source.fetch('new_repos', 'stars:>50', 7 * 24, 2, seen={'https://github.com/b/old'}, runner=runner, now=NOW)
        search = runner.calls[0]
        self.assertIn('q=created:>=2027-01-08 stars:>50', search)
        self.assertIn('sort=stars', search)
        self.assertEqual([e['title'] for e in got['entries']], ['a/kit', 'e/game'])  # shown, fork, archived skipped
        self.assertEqual(len(runner.calls), 3)  # one search, two READMEs; nothing for the skipped ones
        kit = got['entries'][0]
        self.assertEqual(kit['text'], 'Memory for coding agents — Agent Kit Agent Kit gives your coding agent a memory. '
                                      'See the docs.')
        self.assertEqual(kit['engagement'], {'stars': 900, 'language': 'Python', 'topics': ['agents']})
        self.assertEqual(kit['image'], 'https://opengraph.githubassets.com/1/a/kit')
        self.assertEqual(got['entries'][1]['text'], 'A game')  # no README: the description alone
        self.assertEqual(got['coverage']['identified'], 2)

    def test_a_dropped_connection_is_tried_again_but_a_404_is_not(self):
        pauses = []
        github_source.sleep = pauses.append
        self.addCleanup(setattr, github_source, 'sleep', __import__('time').sleep)
        inner = gh_runner([repo('a/kit', 900, 'Memory for agents')])
        failures = ['gh call failed: dial tcp 140.82.121.6:443: connect: software caused connection abort']

        def flaky(argv):
            if failures and 'search/repositories' in argv:
                raise ValueError(failures.pop())
            return inner(argv)

        got = github_source.fetch('new_repos', '', 24, 3, runner=flaky, now=NOW)
        self.assertEqual([e['title'] for e in got['entries']], ['a/kit'])
        self.assertEqual(pauses, [github_source.RETRY_DELAY_SECONDS])  # one pause, for the search only
        self.assertEqual(sum('readme' in a[-1] for a in inner.calls), 1)  # the README 404 was not retried

    def test_a_search_failing_every_time_raises_after_the_retries(self):
        github_source.sleep = lambda seconds: None
        self.addCleanup(setattr, github_source, 'sleep', __import__('time').sleep)

        def down(argv):
            down.calls += 1
            raise ValueError('gh call failed: HTTP 502: Bad Gateway')

        down.calls = 0
        with self.assertRaisesRegex(ValueError, '502'):
            github_source.fetch('new_repos', '', 24, 3, runner=down, now=NOW, retries=2)
        self.assertEqual(down.calls, 3)

    def test_query_runs_as_written_and_reports_more_available(self):
        runner = gh_runner([repo('a/kit', 900)], total=40)
        got = github_source.fetch('query', ['topic:mcp stars:>200'], 24, 5, runner=runner, now=NOW)
        self.assertIn('q=topic:mcp stars:>200', runner.calls[0])
        self.assertTrue(got['coverage']['more_available'])

    def test_adapter_routes_github_lists_to_python(self):
        source = adapters.load('github')
        self.assertEqual(adapters.reads_by(source), 'python')
        runner = gh_runner([repo('a/kit', 1)])
        got = adapters.fetch(source, {'fetch': {'new_repos': '', 'max': 3}}, runner=runner, now=NOW)
        self.assertEqual(len(got['entries']), 1)
        self.assertIn('q=created:>=2027-01-08', runner.calls[0])  # the adapter's 7-day window


class GithubListInRunTests(Homes):
    def test_top_three_repositories_are_kept_from_a_judged_list(self):
        contract = example('contracts/morning_attention.json')
        contract['coverage_threads'] = {'github': {'source': 'github', 'lists': {'new-repos': {
            'fetch': {'new_repos': 'stars:>50', 'max': 5}, 'classify': 'agent-builders', 'keep': {'top': 3}}}}}
        self.install('contract', contract)
        runner = gh_runner([repo(f'o/r{i}', 100 - i, f'tool {i} for agent memory' if i < 4 else 'a game') for i in range(5)])
        state = pipeline.new_state(contract_ids=['morning_attention'], test=True, now=NOW)
        pipeline.collect(state, runner=runner, http=decider({'agent memory': 0.9}), now=NOW)
        records = state['lists']['morning_attention.github.new-repos']['records']
        self.assertEqual(len(records), 5)
        self.assertEqual(sum(r['kept'] for r in records), 3)
        self.assertTrue(all('agent memory' in r['text'] for r in records if r['kept']))


if __name__ == '__main__':
    unittest.main()
