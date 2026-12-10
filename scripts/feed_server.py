#!/usr/bin/env python3
"""The feed on a local address: the kept items of a run's last days as one ranked column, with labels that save.

  serve   Serve the feed of an installed run on 127.0.0.1 until it is stopped (Ctrl-C).
          --run names the run definition whose run folders count, --view the view whose sections
          name the feed's lists. It prints the address to open.

The page is ordered by ranking.py. A click on + or - is written to the traces' labels.jsonl at once
(see traces.py); the same click again withdraws it. The server binds 127.0.0.1 only, answers 403 to
a request for another host, and makes a new token at each start that every write must carry. It
runs in the foreground: no login item, no background service. It reads no source and changes no
contract; the only file it writes is labels.jsonl.
"""
import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
from pathlib import Path
import secrets
import signal
from string import Template
import sys
import time
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import PLUGIN, require  # noqa: E402
import contract as contract_api  # noqa: E402
import labels as labels_api  # noqa: E402
import ranking  # noqa: E402
import traces  # noqa: E402
import views  # noqa: E402

MAX_BODY = 64 * 1024
TEMPLATE = PLUGIN / 'interfaces' / 'feed' / 'template.html'
POLICY = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; "
          "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec='seconds') if seconds is not None else None


class Feed:
    """One run's feed: the data block the page reads, and the labels it writes."""

    def __init__(self, run_id, view_id, clock=time.time):
        self.run = contract_api.load('run', run_id)
        self.view = contract_api.load('view', view_id)
        self.clock = clock
        self.token = secrets.token_urlsafe(24)
        for contract in self.contracts().values():
            require(traces.enabled(contract), f'Contract {contract["id"]} has memory.traces off: the feed saves labels, '
                                              'and a label needs the trace of its item. Turn memory.traces on first.')

    def contracts(self):
        return {c: contract_api.load('contract', c) for c in self.run['contracts']}

    def data(self):
        now = self.clock()
        contracts = self.contracts()
        feed = ranking.order(self.run['id'], self.view, now, contracts)
        marks = {key: row for contract in contracts.values() for key, row in traces.labels(contract).items()}
        items = []
        for n, record in enumerate(feed['pinned'] + feed['ranked'], 1):
            entry = views.item(record, 'agent', record['run'], n)
            mark = marks.get((record['list'], record['key'])) or {}
            if not (entry['url'] or '').startswith('https://'):
                entry['url'] = None
            items.append({**entry, 'section': record['section'], 'needs_you': record['needs_you'],
                          'found': iso(record['first_found']), 'labels': not record.get('watch'),
                          'label': mark.get('label'), 'comment': mark.get('comment')})
        return {'schema': 'attention-page/1',
                'view': {'id': self.view['id'], 'title': self.view.get('title'), 'target': 'server'},
                'generated': iso(now), 'feed': items,
                'host': {'labels': 'server', 'states': False, 'refresh': False,
                         'last_checked': iso(feed['last_checked']), 'token': self.token}}

    def page(self):
        block = json.dumps(self.data(), ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
        title = self.view.get('title') or self.view['id']
        return Template(TEMPLATE.read_text()).safe_substitute(title=views.escape(title), data=block)

    def label(self, row):
        """One label {key, list, run, label, comment} for an item of this run's contracts."""
        require(isinstance(row, dict) and isinstance(row.get('list'), str) and row['list'].split('.')[0] in self.run['contracts'],
                'The label names no list of this run')
        return labels_api.add(labels_api.normalize_rows([{k: row.get(k) for k in ('key', 'list', 'run', 'label', 'comment')}]))


def handler(feed):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'attention-feed'

        def log_message(self, format, *args):  # noqa: A002  quiet: no request log with item keys
            pass

        def _host_ok(self):
            port = self.server.server_address[1]
            return self.headers.get('Host') in (f'127.0.0.1:{port}', f'localhost:{port}')

        def _send(self, status, body, kind='application/json'):
            data = body.encode() if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy', POLICY)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {'error': 'wrong host'})
            path = urlsplit(self.path).path
            try:
                if path == '/':
                    return self._send(200, feed.page(), 'text/html; charset=utf-8')
                if path == '/feed':
                    return self._send(200, feed.data())
            except (ValueError, OSError, KeyError, TypeError) as error:
                return self._send(500, {'error': str(error)})
            return self._send(404, {'error': 'not found'})

        def do_POST(self):
            if not self._host_ok():
                return self._send(403, {'error': 'wrong host'})
            if not hmac.compare_digest(self.headers.get('X-Attention-Token') or '', feed.token):
                return self._send(403, {'error': 'token'})
            if urlsplit(self.path).path != '/labels':
                return self._send(404, {'error': 'not found'})
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                length = 0
            if not 0 < length <= MAX_BODY:
                return self._send(413, {'error': 'body size'})
            try:
                result = feed.label(json.loads(self.rfile.read(length)))
            except (ValueError, KeyError, TypeError, OSError) as error:
                return self._send(400, {'error': str(error)})
            return self._send(200, result)

    return Handler


def make_server(run_id, view_id, port=0, clock=time.time):
    """The server, bound to 127.0.0.1 and not yet serving; port 0 takes a free one."""
    feed = Feed(run_id, view_id, clock)
    server = ThreadingHTTPServer(('127.0.0.1', port), handler(feed))
    server.daemon_threads = True
    server.feed = feed
    return server


def serve(run_id, view_id, port=0):
    server = make_server(run_id, view_id, port)

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    print(f'http://127.0.0.1:{server.server_address[1]}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['serve'])
    parser.add_argument('--run', required=True, help='an installed run id')
    parser.add_argument('--view', required=True, help='an installed view id; its sections name the feed\'s lists')
    parser.add_argument('--port', type=int, default=0, help='the port on 127.0.0.1 (default: a free one)')
    args = parser.parse_args()
    try:
        serve(args.run, args.view, args.port)
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
