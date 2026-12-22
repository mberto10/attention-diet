"""One run end to end: Python lists, agent lists with proof, pooled lists, the view and memory. No network."""
from datetime import datetime, timezone
import json
from pathlib import Path
import unittest

from helpers import NOW, Homes, common, decider, example, pipeline, post, treg_runner

SEARCH = '("AI agent"'


def items_from_web(n=2, proof='search_abc'):
    return {'via': 'mcp__claude_ai_Parallel_Web_Systems__web_search', 'items': [
        {'identifier': f'https://blog{i}.example/post', 'url': f'https://blog{i}.example/post', 'title': f'Essay {i} on craft',
         'text': 'A long essay about craft and inspiring lessons', 'published': '2027-01-14T10:00:00Z', 'search_id': proof}
        for i in range(n)]}


class MorningRun(Homes):
    """The example contract, view and run installed, with fake sources and a fake decision model."""

    def setUp(self):
        super().setUp()
        self.contract = self.install('contract', example('contracts/morning_attention.json'))
        self.install('view', example('views/morning.json'))
        run = example('runs/morning.json')
        run['out'] = str(self.state / 'latest' / 'morning.html')
        self.install('run', run)
        common.write_json(pipeline.adapters.following_path('your_handle'), {'accounts': ['friend1', 'friend2']})
        self.runner = treg_runner({
            'mattshumer_': [post('mattshumer_', 1)], 'claude_code': [post('claude_code', 1)],
            '(from:friend1': [post('friend1', 1, text='agent memory trick with numbers'), post('friend2', 2, text='sourdough at home'),
                              post('friend2', 3, text='a surprising essay on cities')],
            SEARCH: [post('dev', n, text=f'agent memory workflow {n}') for n in range(5)] + [post('spam', 9, text='Giveaway course')]})
        self.http = decider({'memory workflow 0': 0.95, 'memory trick': 0.9, 'memory workflow': 0.6, 'cities': 0.8,
                             'craft': 0.85, 'reply': 0.9}, excluded=('Giveaway',))

    def start(self, **kw):
        state = pipeline.new_state(pipeline.contract_api.load('run', 'morning'), now=NOW, **kw)
        pipeline.collect(state, runner=self.runner, http=self.http, now=NOW)
        return state


class RunTests(MorningRun):
    def test_python_lists_are_judged_and_agent_lists_wait_with_their_tasks(self):
        state = self.start()
        lists = pipeline.summary(state)['lists']
        self.assertEqual(lists['morning_attention.x.people'], {'status': 'done', 'looked_at': 2, 'kept': 2})
        self.assertEqual(lists['morning_attention.x.agent-search']['kept'], 1)  # top 20% of the 5 not excluded
        self.assertEqual(lists['morning_attention.x.off-map']['status'], 'done')
        tasks = {t['list']: t for t in pipeline.summary(state)['agent_tasks']}
        self.assertEqual(set(tasks), {'morning_attention.email.inbox', 'morning_attention.web.inspiring-posts'})
        off_map = [r for r in state['lists']['morning_attention.x.off-map']['records'] if r['kept']]
        self.assertIn('a surprising essay on cities', [r['text'] for r in off_map])  # what following did not keep
        kept_before = {r['key'] for k in ('following', 'agent-search')
                       for r in state['lists'][f'morning_attention.x.{k}']['records'] if r['kept']}
        self.assertFalse(kept_before & {r['key'] for r in off_map})  # the pool holds only what was not kept

    def test_agent_items_need_the_adapter_proof_and_the_right_account(self):
        state = self.start()
        with self.assertRaisesRegex(ValueError, 'missing proof field search_id'):
            pipeline.ingest(state, 'morning_attention.web.inspiring-posts', items_from_web(proof=None), http=self.http, now=NOW)
        with self.assertRaisesRegex(ValueError, 'via must be one of'):
            pipeline.ingest(state, 'morning_attention.web.inspiring-posts', dict(items_from_web(), via='WebSearch'), http=self.http, now=NOW)
        mail = {'via': 'mcp__claude_ai_Gmail__search_threads', 'items': [
            {'identifier': 'msg1', 'title': 'Can you reply?', 'author': 'Anna', 'text': 'please reply by Friday',
             'view_url': 'https://mail.google.com/mail/?authuser=someone@else.com#all/1'}]}
        with self.assertRaisesRegex(ValueError, 'another account'):
            pipeline.ingest(state, 'morning_attention.email.inbox', mail, http=self.http, now=NOW)
        mail['items'][0]['view_url'] = 'https://mail.google.com/mail/?authuser=you%40example.com#all/1'
        pipeline.ingest(state, 'morning_attention.email.inbox', mail, http=self.http, now=NOW)
        self.assertEqual(sum(r['kept'] for r in state['lists']['morning_attention.email.inbox']['records']), 1)

    def test_a_connector_is_read_under_the_namespace_its_host_gives_it(self):
        state = self.start()
        tasks = {t['list']: t for t in pipeline.summary(state)['agent_tasks']}
        mail_task, web_task = tasks['morning_attention.email.inbox'], tasks['morning_attention.web.inspiring-posts']
        self.assertEqual((mail_task['tool_names'], mail_task['call']['tool_name']), (['search_threads', 'get_thread'], 'search_threads'))
        self.assertEqual((web_task['connector'], web_task['call']['tool_name']), ('Parallel', 'web_search'))
        for via in ('mcp__claude_ai_Exa__web_search', 'mcp__claude_ai_Parallel_Web_Systems__web_fetch_all', 'WebSearch'):
            with self.assertRaisesRegex(ValueError, 'a namespace that names Parallel'):
                pipeline.ingest(state, 'morning_attention.web.inspiring-posts', dict(items_from_web(), via=via), http=self.http, now=NOW)
        with self.assertRaisesRegex(ValueError, 'missing proof field search_id'):  # the proof is asked of every host
            pipeline.ingest(state, 'morning_attention.web.inspiring-posts',
                            dict(items_from_web(proof=None), via='mcp__claude_ai_Parallel_Web_Systems__web_search'), http=self.http, now=NOW)
        pipeline.ingest(state, 'morning_attention.web.inspiring-posts',
                        dict(items_from_web(), via='mcp__claude_ai_Parallel_Web_Systems__web_search'), http=self.http, now=NOW)
        self.assertEqual(state['lists']['morning_attention.web.inspiring-posts']['status'], 'done')
        mail = {'via': 'mcp__claude_ai_Gmail__search_threads', 'items': [
            {'identifier': 'msg1', 'title': 'Can you reply?', 'author': 'Anna', 'text': 'please reply by Friday',
             'view_url': 'https://mail.google.com/mail/?authuser=you%40example.com#all/1'}]}
        pipeline.ingest(state, 'morning_attention.email.inbox', mail, http=self.http, now=NOW)
        records = state['lists']['morning_attention.email.inbox']['records']
        self.assertEqual((state['lists']['morning_attention.email.inbox']['status'], records[0]['via']),
                         ('done', 'mcp__claude_ai_Gmail__search_threads'))

    def test_a_date_without_a_time_counts_as_that_whole_day(self):
        state = self.start()
        web = items_from_web(4)
        for item, day in zip(web['items'], ('2027-01-14', '2027-01-08', '2027-01-07', 'last week')):
            item['published'] = day  # Parallel gives publish_date as a bare date
        pipeline.ingest(state, 'morning_attention.web.inspiring-posts', web, http=self.http, now=NOW)
        entry = state['lists']['morning_attention.web.inspiring-posts']
        self.assertEqual(entry['coverage']['outside_window'], 1)  # 7 Jan ended before the 7-day window began
        dates = sorted(r['published'] or '' for r in entry['records'])
        self.assertEqual(dates, ['', '2027-01-08T00:00:00+00:00', '2027-01-14T00:00:00+00:00'])  # 8 Jan reaches into it; no date stays undated

    def test_render_shows_sections_alerts_lines_and_remembers_what_was_shown(self):
        state = self.start()
        pipeline.ingest(state, 'morning_attention.web.inspiring-posts', items_from_web(), http=self.http, now=NOW)
        pipeline.ingest(state, 'morning_attention.email.inbox', unavailable='Gmail connector not found', http=self.http, now=NOW)
        key = pipeline.kept_records(state)[0]['key']
        result = pipeline.render(state, {key: 'Matt on <agents>'}, http=self.http, now=NOW)
        html = Path(result['out']).read_text()
        for label in ('People', 'Agent search', 'Following', 'Worth reading', 'Off your map'):
            self.assertIn(label, html)
        self.assertIn('Gmail not checked: Gmail connector not found', html)
        self.assertIn('Matt on &lt;agents&gt;', html)
        self.assertNotIn('Matt on <agents>', html)
        self.assertEqual(result['memory']['morning_attention']['added'], result['kept'])
        again = self.start()  # the next run skips what was shown
        self.assertEqual(again['lists']['morning_attention.x.people']['records'], [])

    def test_a_story_shown_under_another_link_is_held_without_asking_the_model(self):
        from datetime import datetime, timezone
        contract = pipeline.contract_api.load('contract', 'morning_attention')
        pipeline.memory.save(contract, [{'key': 'https://digest.example/sharon', 'list': 'morning_attention.web.inspiring-posts',
                                         'url': 'https://digest.example/sharon',
                                         'title': 'Sharon AI secures up to $400M in GPU-backed debt from Brookfield'}],
                             now=datetime.fromtimestamp(NOW - 86400, timezone.utc))
        state = self.start()
        items = items_from_web()
        items['items'].append({'identifier': 'http://hub.example/sharon', 'url': 'https://hub.example/sharon',
                               'title': 'Sharon AI secures up to US$400 million in GPU-backed debt from Brookfield and says '
                                        'it has deployed its GPU cluster', 'text': 'craft', 'published': '2027-01-14T10:00:00Z',
                               'search_id': 'search_abc'})
        pipeline.ingest(state, 'morning_attention.web.inspiring-posts', items, http=self.http, now=NOW)
        records = {r['url']: r for r in state['lists']['morning_attention.web.inspiring-posts']['records']}
        repeat = records['https://hub.example/sharon']
        self.assertFalse(repeat['kept'])
        self.assertEqual((repeat['repeat_of'], repeat['scores'], repeat['held']),
                         ('https://digest.example/sharon', None, 'Shown before'))
        self.assertIn('Same story as', repeat['reason'])
        self.assertTrue(all(r['scores'] for u, r in records.items() if u != 'https://hub.example/sharon'))  # the rest were judged

    def test_a_test_run_reads_without_memory_and_previews_every_list(self):
        state = self.start()
        pipeline.render(state, http=self.http, now=NOW)
        preview = pipeline.new_state(contract_ids=['morning_attention'], test=True, now=NOW)
        pipeline.collect(preview, runner=self.runner, http=self.http, now=NOW)
        self.assertEqual(len(preview['lists']['morning_attention.x.people']['records']), 2)
        result = pipeline.render(preview, http=self.http, now=NOW)
        self.assertNotIn('memory', result)
        self.assertTrue(result['out'].endswith('test.html'))
        only = pipeline.new_state(contract_ids=['morning_attention'], test=True, only='morning_attention.x.off-map', now=NOW)
        self.assertEqual(set(only['lists']), {'morning_attention.x.off-map', 'morning_attention.x.following',
                                              'morning_attention.x.agent-search'})

    def test_a_spent_budget_skips_the_remaining_lists_visibly(self):
        run = example('runs/morning.json')
        run.update(budget={'usd': 0.0005, 'minutes': 8}, out=str(self.state / 'out.html'))
        self.install('run', run)
        state = self.start()
        skipped = [k for k, e in state['lists'].items() if e['status'] == 'skipped']
        self.assertTrue(skipped)
        self.assertTrue(any('cost budget' in n for n in state['notices']))

    def test_exhausted_budget_withholds_agent_tasks_and_skips_late_handoffs(self):
        for limit in ('cost', 'time'):
            with self.subTest(limit=limit):
                run = pipeline.contract_api.load('run', 'morning')
                state = pipeline.new_state(run, now=NOW)
                now = NOW
                if limit == 'cost':
                    state['charged_micro'] = round(run['budget']['usd'] * 1_000_000)
                else:
                    now += run['budget']['minutes'] * 60
                pipeline.collect(state, runner=self.runner, http=self.http, now=now)
                self.assertEqual(pipeline.summary(state)['agent_tasks'], [])
                self.assertTrue(all(e['status'] == 'skipped' for e in state['lists'].values()))
                waiting = self.start()
                waiting['charged_micro'] = state['charged_micro']
                before = len(self.http.sent)
                key = 'morning_attention.web.inspiring-posts'
                pipeline.ingest(waiting, key, items_from_web(), http=self.http, now=now)
                self.assertEqual(len(self.http.sent), before)
                self.assertEqual(waiting['lists'][key]['status'], 'skipped')
                self.assertEqual(pipeline.summary(waiting)['agent_tasks'], [])
                self.assertTrue(any(key in n and limit + ' budget' in n for n in waiting['notices']))

    def test_a_charged_partial_answer_cannot_start_a_fallback_or_more_items_after_budget(self):
        from unittest.mock import patch
        state = self.start()
        key = 'morning_attention.web.inspiring-posts'
        spec = pipeline.spec_of(state, key)
        state['contracts']['morning_attention']['classifiers'][spec['classify']]['fallback_model'] = 'other/model'
        limit = round(state['budget']['usd'] * 1_000_000)
        state['charged_micro'] = limit - 20
        calls = []

        def partial(url, key_env, body):
            calls.append(body['model'])
            return {'model': body['model'], 'answers': {}, 'usage': {'cost': 0.00002}}

        with patch.object(pipeline.classify, 'WORKERS', 1):
            pipeline.ingest(state, key, items_from_web(2), http=partial, now=NOW)
        self.assertEqual(len(calls), 1)
        self.assertEqual(state['charged_micro'], limit)
        self.assertFalse(pipeline.summary(state)['agent_tasks'])
        self.assertTrue(all(r['held'] == 'No answer' for r in state['lists'][key]['records']))
        self.assertTrue(any(key in n and 'cost budget' in n for n in state['notices']))

    def test_a_partial_treg_read_keeps_successes_and_reports_the_gap_everywhere(self):
        import feed_server
        import usage
        original = self.runner

        def partial(argv):
            if 'mattshumer_' in ' '.join(argv):
                raise ValueError('temporarily down')
            return original(argv)

        self.runner = partial
        state = self.start()
        key = 'morning_attention.x.people'
        entry = state['lists'][key]
        self.assertEqual(len(entry['records']), 1)
        self.assertTrue(any(key in n and 'temporarily down' in n for n in state['notices']))
        self.assertEqual(usage.list_status(entry), 'partial')
        view = {'sections': [{'from': key, 'label': 'People'}]}
        rows = feed_server.coverage(state['contracts'], view, [state])
        self.assertEqual((rows[0]['status'], rows[0]['checked']), ('partial', None))
        entry['coverage'] = {'failed_calls': [{'call': {}, 'error': 'old run'}]}
        self.assertEqual(usage.list_status(entry), 'partial')

    def test_an_answer_without_readable_items_is_an_alert_not_silence(self):
        self.runner = treg_runner({SEARCH: [{'text': 'no id, no link'}]})
        state = self.start()
        self.assertIn('morning_attention.x.agent-search: the source answered, but with no readable items', state['notices'])

    def test_state_survives_a_round_trip_through_the_run_folder(self):
        state = self.start()
        pipeline.save(state)
        again = pipeline.load_state(state['dir'])
        self.assertEqual(json.dumps(again, sort_keys=True), json.dumps(state, sort_keys=True))


class BuiltinSearchTests(MorningRun):
    """A stream read with the host's own web search, not a connector."""
    LIST = 'morning_attention.news.macro'

    def setUp(self):
        super().setUp()
        contract = example('contracts/morning_attention.json')
        contract['coverage_threads']['news'] = {'source': 'agent-web', 'lists': {'macro': {
            'fetch': {'query': ['ECB rate decision', 'US inflation data'], 'max': 10}, 'classify': 'inspiring', 'keep': {'top': 3}}}}
        self.install('contract', contract)

    def results(self, via='WebSearch', url='https://news{i}.example/ecb'):
        return {'via': via, 'items': [{'identifier': url.format(i=i), 'url': url.format(i=i), 'title': f'Essay {i} on craft',
                                       'text': 'inspiring lessons on craft', 'published': datetime.fromtimestamp(NOW - 3600, timezone.utc).isoformat()} for i in range(2)]}

    def test_only_the_hosts_own_search_and_https_links_are_taken(self):
        state = self.start()
        task = {t['list']: t for t in pipeline.summary(state)['agent_tasks']}[self.LIST]
        self.assertEqual(task['call']['tool'], 'WebSearch')
        for via in ('mcp__claude_ai_Parallel_Web_Systems__web_search', 'mcp__claude_ai_Exa__web_search_exa', 'Bash'):
            with self.assertRaisesRegex(ValueError, 'via must be one of'):
                pipeline.ingest(state, self.LIST, self.results(via=via), http=self.http, now=NOW)
        with self.assertRaisesRegex(ValueError, 'missing proof field url'):
            pipeline.ingest(state, self.LIST, self.results(url='http://news{i}.example/ecb'), http=self.http, now=NOW)
        pipeline.ingest(state, self.LIST, self.results(via='functions.web_search'), http=self.http, now=NOW)  # Codex
        records = state['lists'][self.LIST]['records']
        self.assertEqual((state['lists'][self.LIST]['status'], len(records), records[0]['via']), ('done', 2, 'functions.web_search'))

    def test_a_page_without_a_date_is_refused(self):
        state = self.start()
        results = self.results()
        for unread in (None, '2025-01-01T12:00:00', 'last week'):  # a date nobody can read is none
            results['items'][1]['published'] = unread
            with self.assertRaisesRegex(ValueError, 'No date that can be read for https://news1.example/ecb'):
                pipeline.ingest(state, self.LIST, results, http=self.http, now=NOW)
        results['items'].pop()
        pipeline.ingest(state, self.LIST, results, http=self.http, now=NOW)
        self.assertEqual(len(state['lists'][self.LIST]['records']), 1)

    def test_an_intent_stream_validates_and_waits_for_the_agent(self):
        contract = example('contracts/morning_attention.json')
        contract['coverage_threads']['news'] = {'source': 'agent-web', 'lists': {'macro': {
            'fetch': {'intent': 'The most important macroeconomic news.', 'max': 10}, 'classify': 'inspiring', 'keep': {'top': 3}}}}
        self.install('contract', contract)
        pipeline.contract_api.check('contract', contract)
        state = self.start()
        task = {t['list']: t for t in pipeline.summary(state)['agent_tasks']}[self.LIST]
        self.assertEqual(task['call']['intent'], 'The most important macroeconomic news.')
        pipeline.ingest(state, self.LIST, self.results(), http=self.http, now=NOW)
        self.assertEqual(state['lists'][self.LIST]['status'], 'done')

    def test_a_missing_search_shows_as_not_checked(self):
        state = self.start()
        pipeline.ingest(state, self.LIST, unavailable='web search not loaded', http=self.http, now=NOW)
        self.assertIn('agent-web not checked: web search not loaded', state['notices'])


class NormalizeTests(unittest.TestCase):
    def test_an_http_address_an_agent_read_becomes_an_https_link(self):
        item = pipeline.normalize({'identifier': 'http://news.example/a', 'url': 'http://news.example/a'}, None, None, 'web_search')
        self.assertEqual((item['identifier'], item['url']), ('http://news.example/a', 'https://news.example/a'))


class RefreshTests(MorningRun):
    """A Refresh, as the feed starts it: the Python-read lists only, traced, no page, nothing remembered."""

    def setUp(self):
        super().setUp()
        self.contract = self.install('contract', dict(self.contract, memory=dict(self.contract['memory'], traces=True)))

    def refresh(self, now=NOW):
        return pipeline.refresh(pipeline.contract_api.load('run', 'morning'), now=now, runner=self.runner, http=self.http)

    def test_a_refresh_reads_only_the_python_lists_traces_them_and_writes_no_page(self):
        import ranking
        import traces
        result = self.refresh()
        state = pipeline.load_state(result['dir'])
        self.assertEqual(set(state['lists']), {'morning_attention.x.people', 'morning_attention.x.following',
                                               'morning_attention.x.agent-search'})  # no mail, no web search, no pool
        self.assertTrue(all(e['status'] == 'done' for e in state['lists'].values()))
        self.assertEqual((state['refresh'], state.get('rendered')), ('done', None))
        self.assertTrue(result['dir'].endswith('-morning-refresh'))
        judged = sum(len(e['records']) for e in state['lists'].values())
        self.assertEqual(result['traces']['morning_attention']['added'], judged)
        self.assertEqual({t['run'] for t in traces.load(self.contract)}, {Path(result['dir']).name})
        self.assertEqual(pipeline.memory.seen(self.contract), set())  # not remembered as shown
        self.assertFalse((self.state / 'latest' / 'morning.html').exists())  # the newspaper is left as it was
        self.assertFalse(list(Path(result['dir']).glob('*.html')))
        view = {'sections': [{'from': key, 'label': key} for key in state['lists']]}
        self.assertEqual(len(ranking.order('morning', view, NOW + 60)['ranked']), result['kept'])  # the feed counts it

    def test_a_second_refresh_with_nothing_new_makes_no_decision_call(self):
        self.refresh()
        asked = len(self.http.sent)
        self.assertGreater(asked, 0)
        second = self.refresh(now=NOW + 600)
        self.assertEqual(len(self.http.sent), asked)
        self.assertEqual(second['kept'], 0)
        self.assertEqual(sum(len(e['records']) for e in pipeline.load_state(second['dir'])['lists'].values()), 0)

    def test_a_refresh_asks_again_about_what_the_model_left_unanswered(self):
        answer, down = self.http, [True]

        def http(url, key_env, body):
            if down[0]:
                raise ValueError('answered 400')
            return answer(url, key_env, body)

        self.http = http
        first = pipeline.load_state(self.refresh()['dir'])
        unanswered = {r['key'] for e in first['lists'].values() for r in e['records'] if r.get('held') == 'No answer'}
        self.assertTrue(unanswered)
        down[0] = False
        second = pipeline.load_state(self.refresh(now=NOW + 600)['dir'])
        again = {r['key'] for e in second['lists'].values() for r in e['records'] if r.get('scores')}
        self.assertEqual(again, unanswered)

    def test_the_next_scheduled_run_judges_the_refreshed_items_again(self):
        refreshed = {r['key'] for e in pipeline.load_state(self.refresh()['dir'])['lists'].values() for r in e['records']}
        state = self.start()
        judged = {r['key'] for key in ('people', 'following', 'agent-search') for r in state['lists'][f'morning_attention.x.{key}']['records']}
        self.assertEqual(judged, refreshed)


if __name__ == '__main__':
    unittest.main()
