"""Source adapters: treg calls built from an adapter and a list, feeds, and tasks for the agent. No network."""
import io
import unittest

from helpers import NOW, ROOT, Homes, adapters, common, example, post, treg_runner

X = adapters.load('x-treg')


class TregTests(Homes):
    def test_accounts_make_one_call_each_interleaved_and_skip_replies(self):
        runner = treg_runner({'busy': [post('busy', n) for n in range(4)],
                              'quiet': [post('quiet', 1, text='@someone thanks'), post('quiet', 2), post('quiet', 3, hours_ago=48)]})
        got = adapters.fetch(X, {'fetch': {'accounts': ['busy', '@quiet'], 'max': 4}, 'keep': 'every_post'},
                             runner=runner, now=NOW)
        self.assertEqual(runner.calls, ['busy', 'quiet'])
        self.assertEqual([e['author'] for e in got['entries']], ['busy', 'quiet', 'busy', 'busy'])
        self.assertEqual((got['coverage']['replies_skipped'], got['coverage']['outside_window']), (1, 1))
        self.assertEqual((got['charged_micro'], got['entries'][0]['via']), (1000, 'treg.x.user.posts'))

    def test_following_of_searches_stored_accounts_in_groups_minus_other_lists(self):
        common.write_json(adapters.following_path('Me'), {'accounts': [f'a{i}' for i in range(20)] + ['Karpathy']})
        runner = treg_runner({})
        adapters.fetch(X, {'fetch': {'following_of': 'Me'}}, read_elsewhere=['karpathy'], runner=runner, now=NOW)
        self.assertEqual(len(set(runner.calls)), 2)  # 20 accounts in groups of 15; karpathy is read by another list
        self.assertTrue(runner.calls[0].startswith('(from:a0 OR from:a1'))
        self.assertIn('since:2027-01-14 -is:retweet -filter:replies', runner.calls[0])
        self.assertNotIn('Karpathy', ' '.join(runner.calls))

    def test_following_needs_an_import_first(self):
        with self.assertRaisesRegex(ValueError, 'import_following.py --handle Me'):
            adapters.fetch(X, {'fetch': {'following_of': 'Me'}}, runner=treg_runner({}), now=NOW)

    def test_queries_seen_items_and_one_retry(self):
        answers = iter([{'result': {'output': [{'text': 'no id'}]}}, {'result': {'output': [post('a', 1), post('b', 2)]}}])
        got = adapters.fetch(X, {'fetch': {'query': 'claude code'}}, seen={'x-status:' + post('a', 1)['url'].rsplit('/', 1)[1]},
                             runner=lambda argv: next(answers), now=NOW)
        self.assertEqual([e['author'] for e in got['entries']], [None])
        self.assertEqual(got['coverage']['retried_calls'], 1)

    def test_python_cannot_read_a_connector(self):
        with self.assertRaisesRegex(ValueError, 'read by the agent'):
            adapters.fetch(adapters.load('gmail'), {'fetch': {'query': 'in:inbox'}})


class FeedTests(unittest.TestCase):
    class Opener:
        def __init__(self, body):
            self.body = body

        def open(self, request, timeout):
            return io.BytesIO(self.body)

    def test_feed_urls_are_read_bounded_and_deduplicated(self):
        body = (ROOT / 'tests/fixtures/feed-atom.xml').read_bytes()
        got = adapters.fetch(adapters.load('feed'), {'fetch': {'url': ['https://a.example/feed', 'https://b.example/feed'], 'max': 50}},
                             opener=self.Opener(body))
        identifiers = [e['identifier'] for e in got['entries']]
        self.assertEqual(len(identifiers), len(set(identifiers)))  # the same feed twice adds nothing
        self.assertEqual(got['coverage']['calls'], 2)
        self.assertTrue(all(e['via'] == 'feed' for e in got['entries']))


class AgentTaskTests(unittest.TestCase):
    def test_a_connector_task_names_the_exact_tool_call_and_proof(self):
        contract = example('contracts/morning_attention.json')
        thread = contract['coverage_threads']['web']
        task = adapters.agent_task(adapters.load('parallel-web'), contract, 'web', thread, 'inspiring-posts',
                                   thread['lists']['inspiring-posts'])
        self.assertEqual(task['call']['tool'], 'mcp__claude_ai_Parallel_Web_Systems__web_search')
        self.assertEqual(task['call']['args']['search_queries'], thread['lists']['inspiring-posts']['fetch']['query'])
        self.assertIn('only one of them', task['fetch']['how'])  # one result per story reaches the agent
        self.assertTrue(task['call']['args']['objective'].endswith('Published in the last 7 days.'))
        self.assertEqual((task['proof']['field'], task['window_hours']), ('search_id', 168))

    def test_a_built_in_search_task_names_one_call_per_query_and_the_hosts_tools(self):
        contract = example('contracts/morning_attention.json')
        spec = {'fetch': {'query': ['ECB rate decision', 'US inflation data'], 'max': 20}, 'classify': 'inspiring', 'keep': {'top': 3}}
        task = adapters.agent_task(adapters.load('agent-web'), contract, 'news', {'source': 'agent-web'}, 'macro', spec)
        self.assertEqual(task['call'], {'tool': 'WebSearch', 'queries': ['ECB rate decision', 'US inflation data']})
        self.assertEqual(task['tools'], ['WebSearch', 'web_search', 'WebFetch'])
        self.assertNotIn('connector', task)
        self.assertEqual((task['proof']['field'], task['window_hours']), ('url', 48))
        self.assertIn('only one of them', task['fetch']['how'])
        self.assertIn('open_page', task['fetch'])

    def test_an_intent_leaves_the_searches_to_the_agent_up_to_a_cap(self):
        contract = example('contracts/morning_attention.json')
        spec = {'fetch': {'intent': 'The most important  macro news.', 'max': 20}, 'classify': 'inspiring', 'keep': {'top': 3}}
        task = adapters.agent_task(adapters.load('agent-web'), contract, 'news', {'source': 'agent-web'}, 'macro', spec)
        self.assertEqual(task['call'], {'tool': 'WebSearch', 'intent': 'The most important macro news.', 'max_searches': 8})
        self.assertEqual(task['fetch']['kind'], 'intent')
        self.assertIn('plans its own searches', task['fetch']['how'])

    def test_a_mail_task_carries_the_account_to_check(self):
        contract = example('contracts/morning_attention.json')
        thread = contract['coverage_threads']['email']
        task = adapters.agent_task(adapters.load('gmail'), contract, 'email', thread, 'inbox', thread['lists']['inbox'])
        self.assertEqual(task['account'], thread['account'])
        self.assertIn('mcp__claude_ai_Gmail__search_threads', task['tools'])
        self.assertEqual(task['fetch']['value'], thread['lists']['inbox']['fetch']['query'])
        self.assertEqual(task['window_hours'], 48)  # the query reads two days; the window must too


if __name__ == '__main__':
    unittest.main()


class DisplayTests(unittest.TestCase):
    def test_a_connector_and_exa_go_by_their_own_name(self):
        self.assertEqual(adapters.display({'access': {'type': 'connector', 'connector': 'Parallel'}}), 'Parallel')
        self.assertEqual(adapters.display({'access': {'type': 'exa'}}), 'Exa')
        self.assertIsNone(adapters.display({'access': {'type': 'feed'}}))
        self.assertEqual(adapters.display({'access': {'type': 'agent'}}), 'Web search')


class BuiltinToolTests(unittest.TestCase):
    def test_a_built_in_tool_counts_by_its_name_or_codexs_and_nothing_else(self):
        tools = ['WebSearch', 'web_search', 'WebFetch']
        self.assertEqual(adapters.connector_tool(None, tools, 'WebSearch'), 'WebSearch')
        self.assertEqual(adapters.connector_tool(None, tools, 'functions.web_search'), 'web_search')
        for other in ('mcp__claude_ai_Parallel_Web_Systems__web_search', 'mcp__web__WebSearch', 'Bash', None):
            self.assertIsNone(adapters.connector_tool(None, tools, other))


class ConnectorToolTests(unittest.TestCase):
    PINNED = ['mcp__11111111-2222-4333-8444-555555555555__search_threads', 'mcp__11111111-2222-4333-8444-555555555555__get_thread']

    def test_the_pinned_names_and_the_connectors_own_namespace_count(self):
        for name, pinned in ((self.PINNED[0], self.PINNED[0]),
                             ('mcp__claude_ai_Gmail__search_threads', self.PINNED[0]),
                             ('mcp__claude_ai_Gmail__get_thread', self.PINNED[1]),
                             ('mcp__gmail__search_threads', self.PINNED[0]),
                             ('functions.mcp__gmail__search_threads', self.PINNED[0]),
                             ('functions.' + self.PINNED[0], self.PINNED[0])):
            self.assertEqual(adapters.connector_tool('Gmail', self.PINNED, name), pinned, name)

    def test_another_tool_another_connector_or_a_lookalike_does_not(self):
        for name in ('WebSearch', 'search_threads', 'mcp__claude_ai_Gmail__send_message', 'mcp__claude_ai_Outlook__search_threads',
                     'mcp__9f3b7c2a-0000-4000-8000-000000000000__search_threads', 'mcp__notgmailatall__search_threads',
                     'functions.mcp__outlook__search_threads', 'functions.gmail__search_threads',
                     'mcp____search_threads', 'claude_ai_Gmail__search_threads', None, 7):
            self.assertIsNone(adapters.connector_tool('Gmail', self.PINNED, name), name)
        self.assertIsNone(adapters.connector_tool('', self.PINNED, 'mcp__x__search_threads'))

    def test_a_readers_own_namespace_comes_from_their_config_home_not_the_adapter(self):
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict('os.environ', {'ATTENTION_DIET_HOME': folder}):
            self.assertEqual(adapters.load('gmail')['access']['tool_namespace'], 'mcp__claude_ai_Gmail')
            common.write_json(adapters.bindings_path(), {'Gmail': 'mcp__11111111-2222-4333-8444-555555555555'})
            self.assertEqual(adapters.load('gmail')['access']['tool_namespace'], 'mcp__11111111-2222-4333-8444-555555555555')
            self.assertEqual(adapters.load('parallel-web')['access']['tool_namespace'], 'mcp__claude_ai_Parallel_Web_Systems')
            common.write_json(adapters.bindings_path(), {'Gmail': 'WebSearch'})
            with self.assertRaisesRegex(ValueError, 'looks like mcp__'):
                adapters.load('gmail')

    def test_the_proof_link_must_name_exactly_the_account(self):
        proof = adapters.load('gmail')['proof']
        link = 'https://mail.google.com/mail/u/0/?authuser=Reader%40Example.com#inbox/1'
        self.assertTrue(adapters.names_account(proof, link, 'reader@example.com'))
        self.assertFalse(adapters.names_account(proof, link, 'reader@example.co'))  # a prefix of it is another account
        self.assertFalse(adapters.names_account(proof, link.replace('authuser', 'other'), 'reader@example.com'))
        self.assertEqual(adapters.account_param({'pattern': '[?&]authuser='}), 'authuser')  # an adapter from before 2.51
        self.assertEqual(adapters.account_param({'pattern': '^ws_', 'account_param': 'team'}), 'team')

    def test_a_connector_of_several_words_is_named_by_its_first(self):
        pinned = ['mcp__66666666-7777-4888-8999-000000000000__web_search']
        self.assertEqual(adapters.connector_tool('Parallel', pinned, 'mcp__claude_ai_Parallel_Web_Systems__web_search'), pinned[0])
        self.assertIsNone(adapters.connector_tool('Parallel', pinned, 'mcp__claude_ai_Exa__web_search'))
        self.assertIsNone(adapters.connector_tool('Parallel', pinned, 'mcp__claude_ai_Parallel_Web_Systems__web_fetch'))


class LookTests(Homes):
    def test_a_readers_adapter_says_how_its_items_look_and_does_not_replace_a_shipped_one(self):
        self.assertEqual(adapters.look('youtube'), {'name': 'YouTube', 'shows': 'video'})
        self.assertEqual(adapters.look('vimeo'), {})
        own = dict(adapters.load('youtube'), id='vimeo', service='vimeo', display={'name': 'Vimeo', 'shows': 'video'})
        common.write_json(self.home / 'sources' / 'vimeo.json', own)
        common.write_json(self.home / 'sources' / 'tube.json', dict(own, id='tube', service='youtube', display={'shows': 'mail'}))
        self.assertEqual(adapters.look('vimeo'), {'name': 'Vimeo', 'shows': 'video'})
        self.assertEqual(adapters.look('youtube')['shows'], 'video')
