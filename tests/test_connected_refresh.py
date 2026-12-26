"""Real refresh and handoff, isolated profiles, synthetic data and fake service transports."""
from datetime import datetime
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from helpers import Homes, NOW, common, contract_api, pipeline
from test_mixed_setup import gmail_items
from test_presets import FixtureFeeds
import direct_sources
import feed_server
import history
import presets
import refresh
import traces
import usage


class ConnectedRefreshTests(Homes):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, {'ATTENTION_DIET_PARALLEL_RUNS': '', 'PARALLEL_API_KEY': ''})
        env.start()
        self.addCleanup(env.stop)
        self.run = presets.install(dict(presets.bundled()['builder'], sources=['github']),
                                   gmail='reader@example.com', parallel=['bike lanes'])
        self.mail = 'builder.email.inbox'
        self.web = 'builder.web.searches'

    def check_feed(self, target=None):
        result = pipeline.refresh(self.run, opener=FixtureFeeds(), connected=lambda state: refresh.connect(state, target))
        return pipeline.load_state(result['dir'])

    def test_without_a_bridge_keeps_public_stories_and_reports_skips(self):
        with patch('refresh.send', side_effect=AssertionError), patch('direct_sources.request', side_effect=AssertionError):
            state = self.check_feed()
        self.assertEqual(state['lists'][self.mail]['status'], 'skipped')
        self.assertEqual(state['lists'][self.web]['status'], 'skipped')
        self.assertTrue(pipeline.kept_records(state))
        self.assertEqual(state['refresh'], 'done')
        self.assertFalse(state.get('rendered'))

    def test_t3_never_answers_a_question_or_interrupts_work(self):
        for status, pending, active in [('waiting', 1, None), ('completed', 1, None), ('running', 0, 'active')]:
            info = {'thread': dict(threadId='fixture', status=status, pendingRequestCount=pending, activeRunId=active)}
            with patch('refresh.subprocess.run') as call:
                call.return_value.stdout = json.dumps(info)
                with self.assertRaises(ValueError):
                    refresh.send(('t3', '/t3', 'fixture'), 'ignored', time.time() + 30)
                self.assertEqual(call.call_count, 1)
        with patch('refresh.subprocess.run') as call:
            info['thread'].update(status='completed', activeRunId=None)
            call.return_value.stdout = json.dumps(info)
            refresh.send(('t3', '/t3', 'fixture'), 'fixed prompt', time.time() + 30)
            self.assertEqual(call.call_args.args[0], ['/t3', 'thread', 'send', '--wait', 'fixture', '-'])
            self.assertEqual(call.call_args.kwargs['input'], 'fixed prompt')

    def test_one_run_for_public_and_agent_results_with_no_second_fetch(self):
        def simulate(target, prompt, deadline):
            self.assertNotIn('reader@example.com', prompt)
            cmd = shlex.split(prompt.split('Run ', 1)[1].split(' and follow', 1)[0])
            tasks = json.loads(subprocess.check_output(cmd))
            self.assertEqual([task['list'] for task in tasks['agent_tasks']], [self.mail, self.web])
            self.assertNotIn('A repeatable method', json.dumps(tasks))
            data = gmail_items()
            data['items'][0].pop('published')
            ingest = cmd[:2] + ['ingest', '--dir', tasks['dir'], '--list']
            subprocess.run(ingest + [self.mail, '--input', '-'], input=json.dumps(data),
                           check=True, capture_output=True, text=True)
            subprocess.run(ingest + [self.web, '--unavailable', 'missing connector'], check=True, capture_output=True)
        with patch('refresh.send', side_effect=simulate) as send:
            state = self.check_feed(('command', '/fixture', None))
        send.assert_called_once()
        self.assertEqual(len(history.run_states('builder')), 1)
        self.assertEqual(state['lists'][self.web]['status'], 'unavailable')
        self.assertEqual(state['lists'][self.mail]['records'][0]['key'], 'msg-101')
        self.assertFalse(list((self.state / 'feed').glob('pending-*')))
        self.assertEqual(len(traces.load(state['contracts']['builder'])), len(pipeline.kept_records(state)))

    def cli(self, *args, **more):
        script = Path(pipeline.__file__)
        done = subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, **more)
        return done.returncode, json.loads(done.stdout or done.stderr)

    def test_a_chat_reads_only_the_agent_streams_and_finishes_a_refresh(self):
        first = self.check_feed()
        code, started = self.cli('start', '--run', 'builder', '--agent')
        self.assertEqual(code, 0, started)
        self.assertEqual([t['list'] for t in started['agent_tasks']], [self.mail, self.web])
        self.assertEqual(set(started['lists']), {self.mail, self.web})  # the feed's own sources are left alone
        self.assertEqual(len(history.run_states('builder')), 1)  # not in the feed before it is finished
        folder = started['dir']
        items = gmail_items()
        items['items'][0].pop('published')
        self.cli('ingest', '--dir', folder, '--list', self.mail, '--input', '-', input=json.dumps(items))
        common.write_json(pipeline.refreshed_path('builder'),  # the feed finished a Refresh meanwhile
                          {**common.read_json(pipeline.refreshed_path('builder')), 'other': time.time()})
        code, done = self.cli('render', '--dir', folder, '--input', '-', input=json.dumps({'lines': {'msg-101': 'A line'}}))
        self.assertEqual((code, done['kept']), (0, 1), done)
        state = pipeline.load_state(folder)
        self.assertEqual((state['refresh'], state['agent_only'], state.get('rendered')), ('done', True, None))
        self.assertEqual(state['lists'][self.web]['status'], 'unavailable')  # never handed over: said, not hidden
        self.assertFalse(list(Path(folder).glob('*.html')))
        self.assertFalse(pipeline.memory.seen(state['contracts']['builder']))
        self.assertLessEqual({'msg-101', 'other'}, set(common.read_json(pipeline.refreshed_path('builder'))))
        self.assertEqual(self.cli('render', '--dir', folder)[0], 1)  # finished once
        feed = feed_server.Feed('builder', 'builder-feed')
        data = feed.data()
        self.assertEqual([i['excerpt'] for i in data['feed'] if i['key'] == 'msg-101'], ['Can you approve the renewal terms by Thursday?'])
        self.assertIn('--run builder --agent', data['host']['chat_refresh'])
        rows = {row['source']: (row['status'], row['current']) for row in data['host']['coverage']}
        self.assertEqual(rows['gmail'], ('checked', True))
        self.assertEqual(rows['feed'], ('checked', False))
        feed.set_schedule({'mode': 'open'})  # the chat's Refresh does not postpone the feed's own
        with patch.object(feed, 'refresh') as again:
            feed.automatic(opened=True)
        self.assertEqual(again.call_args.kwargs['last_run'], first['started'])
        again = self.cli('start', '--run', 'builder', '--agent')[1]
        self.assertIn('msg-101', pipeline.load_state(again['dir'])['shown'])

    def test_a_chat_refresh_needs_a_run_with_agent_streams(self):
        self.assertIn('--agent goes with --run alone', self.cli('start', '--contract', 'builder', '--agent')[1]['error'])
        presets.install(dict(presets.bundled()['builder'], id='public', sources=['github']))
        self.assertIn('needs an agent', self.cli('start', '--run', 'public', '--agent')[1]['error'])
        self.assertFalse((self.state / 'runs').exists() and list((self.state / 'runs').iterdir()))
        self.assertNotIn('chat_refresh', feed_server.Feed('public', 'public-feed').data()['host'])

    def test_failed_handoff_preserves_the_local_result(self):
        with patch('refresh.send', side_effect=subprocess.TimeoutExpired('fixture', 1)):
            state = self.check_feed(('command', '/fixture', None))
        self.assertTrue(pipeline.kept_records(state))
        self.assertIn('timed out', state['lists'][self.mail]['reason'])

    def test_native_web_search_handoff_remains_separate_from_parallel(self):
        doc = contract_api.load('contract', 'builder')
        doc['coverage_threads']['news'] = {'source': 'agent-web', 'lists': {'local': {
            'fetch': {'query': ['Local transit news'], 'max': 5}, 'keep': 'every_post'}}}
        self.install('contract', doc)

        def finish(state, target):
            pipeline.ingest(state, self.mail, unavailable='No mailbox')
            pipeline.ingest(state, self.web, unavailable='No Parallel')
            key = 'builder.news.local'
            self.assertEqual(state['lists'][key]['task']['call']['queries'], ['Local transit news'])
            pipeline.ingest(state, key, {'via': 'web_search', 'items': [
                {'url': 'https://example.org/transit', 'text': 'New bike lanes', 'published': datetime.now().astimezone().isoformat()}]})

        with patch('refresh.handoff', side_effect=finish):
            state = self.check_feed(('command', '/fixture', None))
        self.assertEqual(state['lists'][self.web]['status'], 'unavailable')
        record, = state['lists']['builder.news.local']['records']
        self.assertEqual(record['proof'], 'https://example.org/transit')

    def grant(self):
        common.write_json(direct_sources.credentials('reader@example.com'),
                          {'client_id': 'example', 'client_secret': 'private-client', 'refresh_token': 'private-grant'})

    def test_wrong_gmail_account_stops_before_reading_any_threads(self):
        self.grant()
        with patch('direct_sources.request', side_effect=[{'access_token': 'token'},
                                                          {'emailAddress': 'another@example.com'}]) as call:
            state = self.check_feed()
        self.assertEqual(call.call_count, 2)
        self.assertTrue(call.call_args.args[0].endswith('/profile'))
        self.assertEqual(state['lists'][self.mail]['status'], 'unavailable')
        self.assertIn('another account', state['lists'][self.mail]['reason'])

    def test_oauth_only_stores_grant_after_profile_verification(self):
        client = self.home / 'client.json'
        common.write_json(client, {'installed': {'client_id': 'desktop', 'client_secret': 'private'}})

        def browser(url):
            from threading import Thread
            from urllib.request import urlopen
            query = parse_qs(urlsplit(url).query)
            self.assertEqual(query['scope'], [direct_sources.SCOPE])
            self.assertEqual(query['code_challenge_method'], ['S256'])
            callback = query['redirect_uri'][0] + '?code=fixture&state=' + query['state'][0]
            Thread(target=lambda: urlopen(callback, timeout=3).close(), daemon=True).start()
            return True

        with patch('direct_sources.webbrowser.open', browser), patch('direct_sources.request', side_effect=[
                {'access_token': 'ephemeral', 'refresh_token': 'grant'}, {'emailAddress': 'reader@example.com'}]):
            direct_sources.authorize(client, 'reader@example.com')
        path = direct_sources.credentials('reader@example.com')
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertNotIn('ephemeral', path.read_text())

    def test_direct_reads_keep_proof_use_limits_and_never_serialize_keys(self):
        self.grant()
        os.environ.update(ATTENTION_DIET_PARALLEL_RUNS='builder', PARALLEL_API_KEY='private-search')

        def api(url, headers=None, data=None):
            if url == direct_sources.TOKEN:
                return {'access_token': 'private-oauth'}
            if url == direct_sources.SEARCH:
                self.assertEqual(headers['x-api-key'], 'private-search')
                self.assertEqual(json.loads(data)['search_queries'], ['bike lanes'])
                return dict(search_id='search_example', results=[dict(url='https://example.org/a',
                            title='A new trail', excerpts=['A bicycle trail.'])])
            self.assertEqual(headers['Authorization'], 'Bearer private-oauth')
            if url.endswith('/profile'):
                return {'emailAddress': 'reader@example.com'}
            if '/threads?' in url:
                self.assertIn('maxResults=20', url)
                return {'threads': [{'id': 't1'}]}
            self.assertIn('/threads/t1?', url)
            return {'messages': [dict(id='latest', internalDate=str(int(time.time()*1000)), snippet='Review?',
                                      payload={'headers': [{'name': 'Subject', 'value': 'Budget'}]})]}

        with patch('direct_sources.request', api), patch('refresh.send', side_effect=AssertionError):
            state = self.check_feed(('command', '/fixture', None))
            again = self.check_feed()
        self.assertEqual(state['charged_micro'], 5000)
        mail, = state['lists'][self.mail]['records']
        self.assertEqual(mail['via'], 'gmail-api')
        self.assertIn('authuser=reader%40example.com', mail['proof'])
        self.assertEqual(state['lists'][self.web]['records'][0]['proof'], 'search_example')
        self.assertNotIn('private-', json.dumps(state))
        self.assertFalse(pipeline.kept_records(again))

    def test_a_direct_connection_that_answered_counts_as_a_check(self):
        os.environ.update(ATTENTION_DIET_PARALLEL_RUNS='builder', PARALLEL_API_KEY='private')
        answer = dict(search_id='search_example', results=[dict(url='https://example.org/a', title='A new trail', excerpts=['A trail.'])])

        def check(**search):
            with patch.object(FixtureFeeds, 'open', side_effect=OSError('offline')), patch('direct_sources.request', **search):
                return self.check_feed()
        state = check(return_value=answer)
        self.assertEqual([state['lists'][k]['status'] for k in ('builder.feeds.github', self.web)], ['unavailable', 'done'])
        self.assertFalse(refresh.reached_nothing(state))  # no early retry, which would pay for the search again
        self.assertTrue(refresh.reached_nothing(check(side_effect=OSError('offline'))))
        direct_only = {**state, 'lists': {self.web: dict(state['lists'][self.web], status='unavailable')}}
        self.assertTrue(refresh.reached_nothing(direct_only))

    def test_no_direct_search_over_budget(self):
        os.environ.update(ATTENTION_DIET_PARALLEL_RUNS='builder', PARALLEL_API_KEY='private')
        self.run['budget']['usd'] = .001
        with patch('direct_sources.request', side_effect=AssertionError):
            state = self.check_feed()
        self.assertEqual(state['lists'][self.web]['status'], 'skipped')
        self.assertIn('budget', state['lists'][self.web]['reason'])

    def test_schedules_are_opt_in_persistent_and_direct_only(self):
        clock = [NOW]
        feed = feed_server.Feed('builder', 'builder-feed', clock=lambda: clock[0])
        feed.target = ('command', '/fixture', None)
        self.assertFalse(feed.automatic())
        feed.set_schedule({'mode': 'four-hours'})
        self.assertEqual(refresh.Schedule('builder').read()['mode'], 'four-hours')
        self.assertFalse(refresh.Schedule('other').due(NOW, False, None))
        clock[0] += 4 * 3600
        with patch('pipeline.refresh', side_effect=lambda run, connected, progress: connected({'lists': {}}) or {}), \
                patch('refresh.connect') as connect:
            self.assertTrue(feed.automatic())
            feed.refreshing.join(2)
            self.assertIsNone(connect.call_args.args[1])
            self.assertFalse(feed.automatic())
        feed.set_schedule({'mode': 'open'})
        clock[0] += 3600
        self.assertFalse(feed.automatic())
        self.assertTrue(feed.schedule.due(clock[0], True, NOW))
        self.assertFalse(feed.schedule.due(clock[0], True, clock[0] - 1))
        morning = datetime(2027, 1, 2, 8).timestamp()
        feed.schedule.set('morning', morning - 60)
        self.assertFalse(feed.schedule.due(morning - 1, False, None))
        self.assertTrue(feed.schedule.due(morning, False, None))
        feed.schedule.mark(morning)
        self.assertFalse(feed.schedule.due(morning + 10, False, None))

    def test_a_damaged_schedule_is_off_and_the_feed_still_opens(self):
        feed = feed_server.Feed('builder', 'builder-feed', clock=lambda: NOW)
        for text in ('{', '[]', '{"mode": "hourly", "last": 0}', '{"mode": "open"}'):
            common.write_private(feed.schedule.path, text)
            self.assertEqual(feed.data()['host']['schedule'], 'off')
            self.assertFalse(feed.automatic())
        self.assertEqual(feed.set_schedule({'mode': 'morning'}), {'mode': 'morning'})

    def test_a_skipped_stream_does_not_hide_its_last_real_read_in_usage(self):
        self.check_feed()
        report = usage.for_run('builder', 'builder-feed')
        rows = {row['list']: row for row in report['lists']}
        self.assertEqual((rows[self.mail]['runs'], rows[self.mail]['status']), (0, None))
        self.assertEqual(rows['builder.feeds.github']['runs'], 1)

    def mailbox(self, messages):
        def api(url, headers=None, data=None):
            if url == direct_sources.TOKEN:
                return {'access_token': 'token'}
            if url.endswith('/profile'):
                return {'emailAddress': 'reader@example.com'}
            return {'threads': [{'id': 't1'}]} if '/threads?' in url else {'messages': messages}
        return api

    def test_gmail_skips_unsent_drafts_and_reads_snippets_as_text(self):
        self.grant()
        task = {'account': 'reader@example.com', 'fetch': {'value': 'in:inbox', 'max': 5}}
        message = dict(id='sent', internalDate='1000', labelIds=['INBOX'], snippet='It&#39;s due', payload={'headers': []})
        draft = dict(message, id='draft', internalDate='2000', labelIds=['DRAFT'])
        with patch('direct_sources.request', self.mailbox([message, draft])):
            item, = direct_sources.gmail(task, lambda: None)
        self.assertEqual((item['identifier'], item['text']), ('sent', "It's due"))
        with patch('direct_sources.request', self.mailbox([draft])):
            self.assertEqual(direct_sources.gmail(task, lambda: None), [])

    def test_an_expired_gmail_grant_says_what_to_do(self):
        self.grant()
        with patch('direct_sources.request', side_effect=ValueError('oauth2.googleapis.com request failed (400)')):
            state = self.check_feed()
        self.assertIn('Connect the account again', state['lists'][self.mail]['reason'])
        self.assertTrue(pipeline.kept_records(state))

    def test_a_broken_answer_fails_one_stream_and_not_the_refresh(self):
        self.grant()
        with patch('urllib.request.OpenerDirector.open', side_effect=IncompleteRead(b'')):
            state = self.check_feed()
        self.assertEqual(state['lists'][self.mail]['status'], 'unavailable')
        self.assertEqual(state['refresh'], 'done')

    def test_one_bad_link_does_not_lose_a_search(self):
        task = {'call': {'args': {'search_queries': ['q'], 'objective': 'o'}}, 'fetch': {'max': 5}}
        reply = dict(search_id='search_1', results=[dict(url='ftp://a.example/x'), dict(url='https://a.example/y', title='Y')])
        with patch('direct_sources.request', return_value=reply):
            self.assertEqual([i['title'] for i in direct_sources.parallel(task, 'key')], ['Y'])
