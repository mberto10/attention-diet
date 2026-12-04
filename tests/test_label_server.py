"""The label server: a page saves likes and dislikes as they are clicked. Local socket only."""
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from helpers import common, pipeline
import label_server
import traces
from test_feedback import FEEDBACK_VIEW, FeedbackRun


class LabelServerTests(FeedbackRun):
    def setUp(self):
        super().setUp()
        self.conf = {'port': 0, 'token': 'secret-token'}
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), label_server.Handler)
        self.conf['port'] = self.server.server_address[1]
        common.write_json(label_server.config_path(), self.conf)
        label_server.Handler.conf = self.conf
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.conf["port"]}'

    def call(self, method, path, body=None, token='secret-token', host=None):
        request = Request(self.base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                          headers={'Content-Type': 'application/json', 'X-Attention-Token': token})
        if host:
            request.add_unredirected_header('Host', host)
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, dict(response.headers), response.read()
        except HTTPError as error:
            return error.code, dict(error.headers), error.read()

    def test_a_page_rendered_with_the_server_saves_labels_and_reads_them_back(self):
        view = dict(FEEDBACK_VIEW, id='paper', template_path='plugin:newspaper')
        state, result = self.run_once(view)
        html = Path(state['out']).read_text()
        self.assertIn(f'connect-src {self.base};', html)
        block = json.loads(html.split('id="attention-data">')[1].split('</script>')[0])
        self.assertEqual(block['label_server'], {'url': self.base, 'token': 'secret-token'})
        self.assertEqual(result['open'], state['out'])  # not in the latest folder of this home: opened as a file
        row = state['page'][0]
        status, headers, body = self.call('POST', '/labels', {'labels': [dict(row, label='dislike', comment='hype')]})
        self.assertEqual(status, 200, body)
        self.assertEqual(headers['Access-Control-Allow-Origin'], '*')
        self.assertEqual(traces.labels(self.contract)[(row['list'], row['key'])]['comment'], 'hype')
        status, _, body = self.call('GET', f'/labels?run={row["run"]}')
        self.assertEqual([(r['key'], r['label']) for r in json.loads(body)['labels']], [(row['key'], 'dislike')])
        self.call('POST', '/labels', {'labels': [dict(row, label='clear')]})  # clicking the same button again
        self.assertEqual(traces.labels(self.contract), {})
        self.assertEqual(json.loads(self.call('GET', f'/labels?run={row["run"]}')[2])['labels'], [])

    def test_labels_need_the_token_and_the_local_host(self):
        state, _ = self.run_once()
        row = state['page'][0]
        self.assertEqual(self.call('POST', '/labels', {'labels': [dict(row, label='like')]}, token='guess')[0], 403)
        self.assertEqual(self.call('GET', '/labels?run=x', token='')[0], 403)
        self.assertEqual(self.call('GET', '/health', host='evil.example')[0], 421)
        self.assertEqual(self.call('POST', '/labels', {'labels': [{'key': 'nope', 'label': 'like', 'list': 'xonly.x.search'}]})[0], 400)
        self.assertEqual(traces.labels(self.contract), {})

    def test_the_server_serves_the_latest_pages_only(self):
        latest = common.state_home() / 'latest'
        common.write_private(latest / 'today.html', '<p>page</p>')
        status, headers, body = self.call('GET', '/pages/today.html')
        self.assertEqual((status, body), (200, b'<p>page</p>'))
        self.assertNotIn('Access-Control-Allow-Origin', headers)  # other sites cannot read the page or its token
        self.assertEqual(self.call('GET', '/pages/..%2Fsecret.html')[0], 404)
        self.assertEqual(label_server.page_url(latest / 'today.html'), f'{self.base}/pages/today.html')

    def test_without_the_server_the_page_keeps_labels_for_export(self):
        label_server.config_path().unlink()
        view = dict(FEEDBACK_VIEW, id='paper', template_path='plugin:newspaper')
        state, result = self.run_once(view)
        html = Path(state['out']).read_text()
        self.assertNotIn('connect-src', html)
        self.assertNotIn('label_server', html.split('id="attention-data">')[1].split('</script>')[0])
        self.assertIn('data-feedback="export"', html)

    def test_install_previews_before_it_changes_anything(self):
        before = label_server.agent_path().is_file()
        preview = label_server.install(yes=False)
        self.assertEqual(label_server.agent_path().is_file(), before)
        self.assertEqual(preview['preview']['runs'][-1], 'serve')
        self.assertEqual(preview['apply'], 'label_server.py install --yes')

if __name__ == '__main__':
    unittest.main()
