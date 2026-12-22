"""The feed server: one ranked page on 127.0.0.1, and labels that save as they are clicked. Local socket only."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from helpers import NOW, common, contract_api, pipeline
import feed_server
import labels as labels_cli
import traces
from test_feedback import FEEDBACK_VIEW, FeedbackRun, xonly

FEED_VIEW = {'schema': 'attention-view/2.0', 'id': 'feed', 'title': 'Feed', 'template': 'custom', 'template_path': 'plugin:feed',
             'target': 'server', 'sections': [{'from': 'xonly.x.search', 'label': 'Search'}]}
RUN = {'schema': 'attention-run/2.0', 'id': 'daily', 'contracts': ['xonly'], 'view': FEEDBACK_VIEW['id'],
       'budget': {'usd': 1.0, 'minutes': 10}}


class FeedServerTests(FeedbackRun):
    def setUp(self):
        super().setUp()
        common.write_json(contract_api.path_for('view', FEEDBACK_VIEW['id']), FEEDBACK_VIEW)
        self.install('view', FEED_VIEW)
        self.run_def = self.install('run', dict(RUN, out=str(self.state / 'latest' / 'daily.html')))
        self.run_state = self.real_run()
        self.clock = [NOW + 3600]
        self.server = self.serve('feed')
        self.base = f'http://127.0.0.1:{self.server.server_address[1]}'
        self.token = self.server.feed.token

    def serve(self, view_id, **kw):
        server = feed_server.make_server('daily', view_id, clock=lambda: self.clock[0], **kw)
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server

    def real_run(self, test=False, render=True, now=NOW):
        state = pipeline.new_state(self.run_def, test=test, now=now)
        pipeline.collect(state, runner=self.runner, http=self.http, now=now)
        if render:
            pipeline.render(state, http=self.http, now=now)
        pipeline.save(state)
        return state

    def call(self, method, path, body=None, token=None, host=None):
        headers = {'Content-Type': 'application/json'}
        if token is not False:
            headers['X-Attention-Token'] = token or self.token
        request = Request(self.base + path, method=method, headers=headers,
                          data=json.dumps(body).encode() if body is not None else None)
        if host:
            request.add_unredirected_header('Host', host)
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, response.read()
        except HTTPError as error:
            return error.code, error.read()

    def feed(self):
        return json.loads(self.call('GET', '/feed')[1])

    def test_the_page_shows_the_kept_items_of_the_run_in_ranked_order(self):
        status, body = self.call('GET', '/')
        self.assertEqual(status, 200)
        html = body.decode()
        block = json.loads(html.split('id="attention-data">')[1].split('</script>')[0])
        run = Path(self.run_state['dir']).name
        self.assertEqual([(i['title'], i['run'], i['section']) for i in block['feed']],
                         [('agent memory paper with numbers', run, 'Search'), ('ROADMAP hype thread on agents', run, 'Search')])
        self.assertEqual(block['host'].pop('coverage'), [{'name': 'Search', 'source': 'x-treg', 'service': 'x', 'label': None, 'agent': False,
                                                         'status': 'checked', 'checked': '2027-01-15T08:00:00+00:00', 'current': True}])
        self.assertEqual(block['host'], {'last_run': '20270115T080000Z-daily', 'labels': 'server', 'states': True, 'rail': 'on', 'refresh': True, 'refreshing': False, 'token': self.token,
                                         'last_checked': '2027-01-15T08:00:00+00:00', 'schedule': 'off',
                                         'usage': True, 'contract': True, 'run': 'daily', 'full_check': 'Run the attention-diet check for run daily.'})
        self.assertEqual(self.feed()['feed'], block['feed'])
        self.assertEqual([(s['label'], s['items']) for s in block['sections']], [('Search', block['feed'])])
        self.assertNotIn('<script src', html)

    def test_test_runs_and_unrendered_runs_are_not_in_the_feed(self):
        before = self.feed()['feed']
        self.real_run(test=True, now=NOW + 60)
        self.real_run(render=False, now=NOW + 120)
        self.assertEqual(len(list((self.state / 'runs').iterdir())), 3)
        self.assertEqual(self.feed()['feed'], before)

    def test_theme_selection_persists_across_ports_without_changing_the_feed(self):
        before = self.feed()
        choice = {'id': 'folio', 'mode': 'dark'}
        self.assertEqual(self.call('POST', '/theme', choice, token=False)[0], 403)
        for bad in [dict(choice, id='../other'), dict(choice, id='absent'), dict(choice, mode='unknown'),
                    dict(choice, css='body{}'), {'id': 'index'}, []]:
            self.assertEqual(self.call('POST', '/theme', bad)[0], 400)
        self.assertFalse((self.home / 'appearance.json').exists())
        self.assertEqual(self.call('POST', '/theme', choice)[0], 200)
        self.assertEqual(self.feed(), before)
        self.assertEqual(json.loads(self.call('GET', '/themes')[1])['id'], 'folio')
        self.assertEqual(common.read_json(self.home / 'appearance.json'), {'views': {'feed': choice}})  # this feed only
        page = self.serve('feed').feed.page()
        appearance = json.loads(page.split('id="appearance-data">')[1].split('</script>')[0])
        self.assertEqual((appearance['id'], appearance['mode']), ('folio', 'dark'))

    def test_a_click_is_a_row_in_labels_jsonl_and_the_same_click_again_withdraws_it(self):
        first = self.feed()['feed'][0]
        row = {'key': first['key'], 'list': first['list'], 'run': first['run'], 'comment': None}
        status, body = self.call('POST', '/labels', dict(row, label='like'))
        self.assertEqual(status, 200, body)
        self.assertEqual(labels_cli.show(self.contract)['xonly.x.search']['like'], 1)
        self.assertEqual(len((traces.folder(self.contract) / 'labels.jsonl').read_text().splitlines()), 1)
        self.assertEqual([i['label'] for i in self.feed()['feed']], ['like', None])
        self.call('POST', '/labels', dict(row, label='dislike', comment='hype'))
        marked = self.feed()['feed'][0]
        self.assertEqual((marked['label'], marked['comment']), ('dislike', 'hype'))
        self.assertEqual(self.call('POST', '/labels', dict(row, label='clear'))[0], 200)
        self.assertEqual(labels_cli.show(self.contract)['xonly.x.search'], {'traced': 6, 'like': 0, 'dislike': 0, 'comments': 0})
        self.assertEqual([i['label'] for i in self.feed()['feed']], [None, None])

    def test_labels_do_not_change_the_order(self):
        before = [i['key'] for i in self.feed()['feed']]
        last = self.feed()['feed'][-1]
        self.call('POST', '/labels', {'key': last['key'], 'list': last['list'], 'run': last['run'], 'label': 'like'})
        first = self.feed()['feed'][0]
        self.call('POST', '/labels', {'key': first['key'], 'list': first['list'], 'run': first['run'], 'label': 'dislike'})
        self.assertEqual([i['key'] for i in self.feed()['feed']], before)

    def test_a_request_for_another_host_gets_403(self):
        self.assertEqual(self.call('GET', '/', host='evil.example')[0], 403)
        self.assertEqual(self.call('GET', '/feed', host=f'evil.example:{self.server.server_address[1]}')[0], 403)
        item = self.feed()['feed'][0]
        self.assertEqual(self.call('POST', '/labels', dict(item, label='like'), host='evil.example')[0], 403)
        self.assertEqual(self.call('GET', '/', host=f'localhost:{self.server.server_address[1]}')[0], 200)
        self.assertEqual(traces.labels(self.contract), {})

    def test_a_write_without_the_token_gets_403(self):
        item = self.feed()['feed'][0]
        row = {'key': item['key'], 'list': item['list'], 'run': item['run'], 'label': 'like'}
        self.assertEqual(self.call('POST', '/labels', row, token=False)[0], 403)
        self.assertEqual(self.call('POST', '/labels', row, token='guess')[0], 403)
        self.assertEqual(traces.labels(self.contract), {})

    def test_a_label_must_name_a_traced_item_of_the_run(self):
        item = self.feed()['feed'][0]
        self.assertEqual(self.call('POST', '/labels', {'key': 'nope', 'list': item['list'], 'label': 'like'})[0], 400)
        self.assertEqual(self.call('POST', '/labels', {'key': item['key'], 'list': 'other.x.search', 'label': 'like'})[0], 400)
        self.assertEqual(self.call('POST', '/labels', {'key': item['key'], 'list': item['list'], 'label': 'meh'})[0], 400)
        self.assertEqual(self.call('POST', '/nowhere', {})[0], 404)
        self.assertEqual(traces.labels(self.contract), {})

    def test_only_https_links_reach_the_page(self):
        path = Path(self.run_state['dir']) / 'state.json'
        state = common.read_json(path)
        kept = [r for r in state['lists']['xonly.x.search']['records'] if r['kept']]
        kept[0]['url'], kept[0]['proof'] = 'javascript:alert(1)', None
        kept[1]['url'] = 'http://plain.example/post'
        common.write_json(path, state)
        self.assertEqual([i['url'] for i in self.feed()['feed']], [None, None])

    def test_the_server_refuses_to_start_when_a_contract_keeps_no_traces(self):
        self.install('contract', xonly(traced=False))
        with self.assertRaisesRegex(ValueError, 'memory.traces off'):
            feed_server.make_server('daily', 'feed')

    def pinned_server(self):
        """A second server whose view pins the list: both kept items need you."""
        self.install('view', dict(FEED_VIEW, id='pins', sections=[{'from': 'xonly.x.search', 'label': 'Needs you', 'layout': 'box'}]))
        server = self.serve('pins')
        self.base, self.token = f'http://127.0.0.1:{server.server_address[1]}', server.feed.token
        return server

    def test_done_and_dismissed_items_are_gone_and_stay_gone_after_a_restart(self):
        self.pinned_server()
        first, second = self.feed()['feed']
        self.assertEqual((first['needs_you'], first['state'], self.feed()['host']['states']), (True, 'new', True))
        self.assertEqual(self.call('POST', '/state', {'key': first['key'], 'state': 'done'})[0], 200)
        self.assertEqual([i['key'] for i in self.feed()['feed']], [second['key']])
        self.pinned_server()  # a new server object reads the saved states
        self.assertEqual([i['key'] for i in self.feed()['feed']], [second['key']])
        self.call('POST', '/state', {'key': second['key'], 'state': 'dismissed'})
        self.assertEqual(self.feed()['feed'], [])
        saved = common.read_json(self.state / 'feed' / 'state.json')
        self.assertEqual({k: v['state'] for k, v in saved.items()}, {first['key']: 'done', second['key']: 'dismissed'})
        self.call('POST', '/state', {'key': first['key'], 'state': 'new'})  # taken back
        self.assertEqual([i['key'] for i in self.feed()['feed']], [first['key']])

    def test_a_snoozed_item_is_back_once_its_time_has_passed(self):
        self.pinned_server()
        first, second = self.feed()['feed']
        row = {'key': first['key'], 'state': 'snoozed', 'until': '2027-01-16T07:00:00+01:00'}
        self.assertEqual(self.call('POST', '/state', row)[0], 200)
        self.assertEqual([i['key'] for i in self.feed()['feed']], [second['key']])
        self.clock[0] = NOW + 21 * 3600  # 05:00Z the next day: an hour before its time
        self.assertEqual([i['key'] for i in self.feed()['feed']], [second['key']])
        self.clock[0] = NOW + 23 * 3600
        self.assertEqual([(i['key'], i['state']) for i in self.feed()['feed']], [(first['key'], 'new'), (second['key'], 'new')])

    def test_a_pinned_item_stays_after_its_run_left_the_window_for_at_most_14_days(self):
        self.pinned_server()
        self.clock[0] = NOW + 10 * 86400
        self.assertEqual(len(self.feed()['feed']), 2)
        self.clock[0] = NOW + 15 * 86400
        self.assertEqual(self.feed()['feed'], [])

    def test_only_an_item_that_needs_you_takes_a_state_and_a_snooze_needs_its_time(self):
        post = self.feed()['feed'][0]
        self.assertEqual(self.call('POST', '/state', {'key': post['key'], 'state': 'done'})[0], 400)  # an ordinary post
        self.pinned_server()
        key = self.feed()['feed'][0]['key']
        self.assertEqual(self.call('POST', '/state', {'key': key, 'state': 'archived'})[0], 400)
        self.assertEqual(self.call('POST', '/state', {'key': key, 'state': 'snoozed'})[0], 400)
        self.assertEqual(self.call('POST', '/state', {'key': key, 'state': 'snoozed', 'until': '2027-01-16T07:00:00'})[0], 400)
        self.assertEqual(self.call('POST', '/state', {'key': key, 'state': 'done'}, token='guess')[0], 403)
        self.assertFalse((self.state / 'feed' / 'state.json').exists())
        self.assertEqual(len(self.feed()['feed']), 2)

    def test_the_hidden_sidebar_is_remembered(self):
        self.assertEqual(self.call('POST', '/prefs', {'rail': 'gone'})[0], 400)
        self.assertEqual(self.call('POST', '/prefs', {'rail': 'off'}, token='guess')[0], 403)
        self.assertEqual(json.loads(self.call('POST', '/prefs', {'rail': 'off'})[1]), {'rail': 'off'})
        self.assertEqual(self.feed()['host']['rail'], 'off')
        self.assertEqual(self.serve('feed').feed.prefs(), {'rail': 'off'})  # another start, another port

    def test_the_contract_outline_names_what_each_list_reads_judges_and_keeps(self):
        outline = json.loads(self.call('GET', '/contract')[1])
        self.assertEqual((outline['run'], outline['days'], outline['budget_usd']), ('daily', 14, 1.0))
        self.assertEqual([(c['id'], c['revision']) for c in outline['contracts']], [('xonly', self.contract['revision'])])
        row, = outline['lists']
        records = self.run_state['lists']['xonly.x.search']['records']
        self.assertEqual((row['list'], row['name'], row['service'], row['agent'], row['section'], row['judge']),
                         ('xonly.x.search', 'search', 'x', False, 'Search', 'xonly/agent-builders'))
        self.assertEqual((row['label'], row['from']), (None, []))
        self.assertEqual((row['reads'], row['keep'], row['rules'], row['status']), ('query: agents (up to 30)', 'the best 2', [], 'checked'))
        self.assertEqual((row['judged'], row['kept']), (len(records), sum(r['kept'] for r in records)))
        judge, = outline['judges']
        classifier = self.contract['classifiers']['agent-builders']
        self.assertEqual((judge['id'], judge['name'], judge['model']), ('xonly/agent-builders', 'agent-builders', classifier['model']))
        self.assertEqual(judge['interests'], [i['focus'] for i in classifier['interests']])

    def test_the_reader_sets_how_far_back_the_contract_counts(self):
        today = datetime.fromtimestamp(self.clock[0]).date()
        first = json.loads(self.call('GET', '/contract')[1])
        self.assertEqual((first['days'], first['since']), (14, (today - timedelta(days=14)).isoformat()))
        self.clock[0] += 20 * 86400  # the run is older than 14 days now
        today += timedelta(days=20)
        read = lambda: json.loads(self.call('GET', '/contract')[1])  # noqa: E731
        self.assertEqual(read()['lists'][0]['judged'], 0)
        self.assertEqual(self.call('POST', '/prefs', {'contract': {'days': 30}})[0], 200)
        self.assertEqual((read()['days'], read()['lists'][0]['judged']), (30, first['lists'][0]['judged']))
        self.server.feed.preview = 'builder'  # a preview keeps the choice while it runs and writes nothing
        self.call('POST', '/prefs', {'contract': {'days': 7}})
        self.assertEqual(read()['days'], 7)
        self.server.feed.preview = None
        self.assertEqual(read()['days'], 30)
        since = (today - timedelta(days=21)).isoformat()
        self.assertEqual(self.call('POST', '/prefs', {'contract': {'since': since}})[0], 200)
        self.assertEqual((read()['days'], read()['since'], read()['lists'][0]['judged']), (21, since, first['lists'][0]['judged']))
        self.call('POST', '/prefs', {'contract': {'since': today.isoformat()}})
        self.assertEqual((read()['since'], read()['lists'][0]['judged']), (today.isoformat(), 0))
        # the sidebar and the time do not overwrite each other, and a wrong time changes nothing
        self.call('POST', '/prefs', {'rail': 'off'})
        for wrong in ({'days': 0}, {'days': True}, {'days': 1, 'since': since}, {'since': 'soon'}, {'since': 5}, {},
                      {'since': (today + timedelta(days=1)).isoformat()}):
            self.assertEqual(self.call('POST', '/prefs', {'contract': wrong})[0], 400, wrong)
        self.assertEqual(self.serve('feed').feed.prefs(), {'rail': 'off', 'contract': {'since': today.isoformat()}})

    def test_usage_counts_what_each_list_judged_kept_and_cost(self):
        report = json.loads(self.call('GET', '/usage')[1])
        self.assertEqual((report['run'], report['days'], report['runs'], report['refreshes']), ('daily', 14, 1, 0))
        self.assertEqual((report['lists_read'], report['lists_total'], report['budget_usd']), (1, 1, 1.0))
        row, = report['lists']
        records = self.run_state['lists']['xonly.x.search']['records']
        self.assertEqual((row['list'], row['name'], row['service'], row['agent'], row['status']),
                         ('xonly.x.search', 'Search', 'x', False, 'checked'))
        self.assertEqual((row['judged'], row['kept']), (len(records), sum(r['kept'] for r in records)))
        self.assertEqual((report['judged'], report['kept']), (row['judged'], row['kept']))
        # the list's own charge is the run's whole charge here: one list read it all
        self.assertEqual(row['charged_usd'], report['charged_usd'])
        self.assertEqual(report['cost_since'], self.run_state['started'])
        self.clock[0] += 15 * 86400  # the run has left the window
        later = json.loads(self.call('GET', '/usage')[1])
        self.assertEqual((later['runs'], later['judged'], later['lists'][0]['charged_usd']), (0, 0, None))

    def test_schedule_requires_token_and_refuses_untrusted_inputs_and_previews(self):
        body = {'mode': 'four-hours'}
        self.assertEqual(self.call('POST', '/schedule', body, token='bad')[0], 403)
        self.assertEqual(self.call('POST', '/opened', {}, token='bad')[0], 403)
        self.assertEqual(self.call('POST', '/schedule', {'mode': 'hourly'})[0], 400)
        self.assertEqual(self.call('POST', '/schedule', dict(body, command='other'))[0], 400)
        self.assertEqual(self.feed()['host']['schedule'], 'off')
        self.assertEqual(self.call('POST', '/schedule', body)[0], 200)
        self.assertEqual(self.feed()['host']['schedule'], 'four-hours')
        self.server.feed.preview = 'builder'
        self.assertEqual(self.call('POST', '/schedule', {'mode': 'morning'})[0], 400)
        self.assertNotIn('schedule', self.feed()['host'])

    def test_one_refresh_runs_at_a_time_and_its_items_join_the_feed(self):
        go, calls = threading.Event(), []

        def refresher(run):
            calls.append(run['id'])
            self.assertTrue(go.wait(5))
            state = pipeline.new_state(run, now=NOW + 1800)
            record = dict(self.run_state['lists']['xonly.x.search']['records'][0], key='fresh', identifier='fresh',
                          title='Found by Refresh', text='Its own text', kept=True)
            state['lists']['xonly.x.search'].update(records=[record], status='done')
            state['refresh'] = 'done'
            state['dir'] += '-refresh'
            pipeline.save(state)
            return {'kept': 1, 'notices': []}

        server = self.serve('feed', refresher=refresher)
        self.base, self.token = f'http://127.0.0.1:{server.server_address[1]}', server.feed.token
        before = [i['key'] for i in self.feed()['feed']]
        self.assertEqual(json.loads(self.call('GET', '/refresh')[1]), {'running': False, 'last': None})
        self.assertEqual(self.call('POST', '/refresh', {}, token='guess')[0], 403)
        self.assertEqual(self.call('POST', '/refresh', {})[0], 202)
        self.assertEqual(self.call('POST', '/refresh', {})[0], 409)  # refused while one runs
        self.assertTrue(self.feed()['host']['refreshing'])
        self.assertEqual([i['key'] for i in self.feed()['feed']], before)
        go.set()
        server.feed.refreshing.join(5)
        self.assertEqual(json.loads(self.call('GET', '/refresh')[1]), {'running': False, 'last': {'kept': 1, 'notices': []}})
        after = self.feed()
        new = [i for i in after['feed'] if i['key'] not in before]
        self.assertEqual([(i['title'], i['excerpt'], i['run'].endswith('-refresh')) for i in new], [('Found by Refresh', 'Its own text', True)])
        self.assertEqual(after['host']['last_checked'], '2027-01-15T08:30:00+00:00')
        self.assertEqual(calls, ['daily'])
        self.assertEqual(self.call('POST', '/refresh', {})[0], 202)  # and again once it has finished
        server.feed.refreshing.join(5)

    def test_a_refresh_that_fails_says_why_and_the_feed_stays(self):
        def refresher(run):
            raise ValueError('the source is away')

        server = self.serve('feed', refresher=refresher)
        self.base, self.token = f'http://127.0.0.1:{server.server_address[1]}', server.feed.token
        self.call('POST', '/refresh', {})
        server.feed.refreshing.join(5)
        self.assertEqual(json.loads(self.call('GET', '/refresh')[1])['last'], {'error': 'the source is away'})
        self.assertEqual(len(self.feed()['feed']), 2)

    def test_the_server_serves_the_template_the_view_names(self):
        own = self.home / 'views' / 'mine.html'
        own.write_text('<title>$title</title><script type="application/json" id="attention-data">$data</script>'
                       '<script>var data = JSON.parse(document.getElementById("attention-data").textContent); data.feed;</script>')
        self.install('view', dict(FEED_VIEW, id='mine', title='My feed', template_path='mine.html'))
        server = feed_server.make_server('daily', 'mine', clock=lambda: self.clock[0])
        self.addCleanup(server.server_close)
        html = server.feed.page()
        self.assertTrue(html.startswith('<title>My feed</title>'))
        self.assertEqual(len(json.loads(html.split('id="attention-data">')[1].split('</script>')[0])['feed']), 2)

    def test_the_server_serves_feed_views_only(self):
        with self.assertRaisesRegex(ValueError, 'not a feed view'):
            feed_server.make_server('daily', FEEDBACK_VIEW['id'])
        with self.assertRaisesRegex(ValueError, 'Start it with --run'):
            pipeline.new_state(contract_ids=['xonly'], view_id='feed', now=NOW)

    def test_a_feed_run_writes_no_page_and_the_feed_shows_it(self):
        self.run_def = self.install('run', dict(RUN, id='daily', view='feed'))
        state = self.real_run(now=NOW + 1800)
        self.assertIsNone(state['out'])
        self.assertTrue(state['rendered'])
        self.assertNotIn('page', state)
        server = feed_server.make_server('daily', None, clock=lambda: self.clock[0])  # the run's own view
        self.addCleanup(server.server_close)
        self.assertEqual(server.feed.view['id'], 'feed')
        self.assertTrue(server.feed.data()['feed'])
        preview = pipeline.new_state(self.run_def, test=True, now=NOW)  # a test still previews on a page
        self.assertTrue(preview['out'].endswith('test.html'))


if __name__ == '__main__':
    unittest.main()
