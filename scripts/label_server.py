#!/usr/bin/env python3
"""Save a page's likes and dislikes the moment they are clicked.

A small server on 127.0.0.1 serves the latest pages and takes their labels, so labelling needs no
export and no /label. Pages rendered while it is set up carry its address and a token; a label is
written to the traces' labels.jsonl like any other (see traces.py). Without the server, the page
keeps labels in the browser and offers Export, as before.

  setup      Write the server's address and token (label-server.json in the config home).
  serve      Run the server (what the login item runs).
  install    Preview, then with --yes add a login item (launchd) that keeps the server running.
  uninstall  Preview, then with --yes remove the login item.
  status     Whether it is set up, installed and answering.

Requests must come to 127.0.0.1 or localhost; labels need the token, so another website cannot
write them. Nothing here changes a contract.
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import subprocess
import sys
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import home, read_json, require, state_home, write_json  # noqa: E402

PORT = 47821
AGENT = 'local.attention-diet.labels'
MAX_BODY = 64 * 1024
PAGE = re.compile(r'^/pages/([A-Za-z0-9_-]{1,80})\.html$')


def config_path():
    return home() / 'label-server.json'


def config():
    """The server's address and token, or None when it is not set up."""
    path = config_path()
    if not path.is_file():
        return None
    document = read_json(path)
    return document if document.get('token') and document.get('port') else None


def origin(conf):
    return f'http://127.0.0.1:{conf["port"]}'


def setup(port=PORT):
    current = config()
    if current and current['port'] == port:
        return {'config': str(config_path()), 'url': origin(current), 'created': False}
    document = {'port': port, 'token': secrets.token_urlsafe(24)}
    write_json(config_path(), document)
    return {'config': str(config_path()), 'url': origin(document), 'created': True}


def page_url(out_path):
    """Where a rendered page can be opened through the server, when it is set up and answering."""
    conf = config()
    out = Path(out_path).expanduser()
    if not conf or out.parent != state_home() / 'latest' or not PAGE.match(f'/pages/{out.name}'):
        return None
    return f'{origin(conf)}/pages/{out.name}' if alive(conf) else None


def alive(conf, timeout=0.5):
    try:
        with urlopen(f'{origin(conf)}/health', timeout=timeout) as response:
            return response.status == 200
    except OSError:
        return False


def labels_for_run(run):
    """The latest label of every item shown in one run, across contracts."""
    import contract as contract_api  # noqa: E402
    import traces  # noqa: E402
    rows = []
    for contract_id in contract_api.listed('contract'):
        contract = contract_api.load('contract', contract_id)
        if traces.enabled(contract):
            rows += [r for r in traces.labels(contract).values() if r['run'] == run]
    return rows


def save_labels(rows):
    import labels as labels_api  # noqa: E402
    return labels_api.add(labels_api.normalize_rows({'labels': rows}))


class Handler(BaseHTTPRequestHandler):
    server_version = 'attention-labels'
    conf: dict = {}

    def log_message(self, format, *args):  # noqa: A002  quiet: no request log with item keys
        pass

    def _host_ok(self):
        return self.headers.get('Host') in (f'127.0.0.1:{self.conf["port"]}', f'localhost:{self.conf["port"]}')

    def _token_ok(self):
        return hmac.compare_digest(self.headers.get('X-Attention-Token') or '', self.conf['token'])

    def _send(self, status, body, kind='application/json', cors=False):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        if cors:  # pages opened as files have origin null; the token, not the origin, guards the labels
            self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        if not self._host_ok() or urlsplit(self.path).path != '/labels':
            return self._send(404, {'error': 'not found'})
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, X-Attention-Token')
        self.send_header('Access-Control-Allow-Private-Network', 'true')
        self.send_header('Access-Control-Max-Age', '600')
        self.end_headers()

    def do_GET(self):
        if not self._host_ok():
            return self._send(421, {'error': 'wrong host'})
        parts = urlsplit(self.path)
        if parts.path == '/health':
            return self._send(200, {'ok': True})
        page = PAGE.match(parts.path)
        if page:
            path = state_home() / 'latest' / f'{page.group(1)}.html'
            return self._send(200, path.read_bytes(), 'text/html; charset=utf-8') if path.is_file() else self._send(404, {'error': 'no such page'})
        if parts.path == '/labels':
            if not self._token_ok():
                return self._send(403, {'error': 'token'}, cors=True)
            run = (parse_qs(parts.query).get('run') or [''])[0]
            return self._send(200, {'labels': labels_for_run(run) if run else []}, cors=True)
        return self._send(404, {'error': 'not found'})

    def do_POST(self):
        if not self._host_ok() or urlsplit(self.path).path != '/labels':
            return self._send(404, {'error': 'not found'})
        if not self._token_ok():
            return self._send(403, {'error': 'token'}, cors=True)
        length = int(self.headers.get('Content-Length') or 0)
        if not 0 < length <= MAX_BODY:
            return self._send(413, {'error': 'body size'}, cors=True)
        try:
            result = save_labels(json.loads(self.rfile.read(length))['labels'])
        except (ValueError, KeyError, TypeError, OSError) as error:
            return self._send(400, {'error': str(error)}, cors=True)
        return self._send(200, result, cors=True)


def serve():
    conf = config()
    require(conf, f'Not set up: run label_server.py setup first ({config_path()})')
    Handler.conf = conf
    ThreadingHTTPServer(('127.0.0.1', conf['port']), Handler).serve_forever()


def agent_path():
    return Path('~/Library/LaunchAgents').expanduser() / f'{AGENT}.plist'


def agent_plist():
    log = state_home() / 'label-server.log'
    return {'Label': AGENT, 'ProgramArguments': [sys.executable, str(Path(__file__).resolve()), 'serve'],
            'RunAtLoad': True, 'KeepAlive': True, 'StandardErrorPath': str(log), 'StandardOutPath': str(log),
            'EnvironmentVariables': {k: os.environ[k] for k in ('ATTENTION_DIET_HOME', 'ATTENTION_DIET_STATE',
                                                                  'XDG_CONFIG_HOME', 'XDG_STATE_HOME') if k in os.environ}}


def launchctl(*args):
    return subprocess.run(['launchctl', *args], capture_output=True, text=True)


def install(yes):
    preview = {'plist': str(agent_path()), 'runs': agent_plist()['ProgramArguments'],
               'what': 'A login item that keeps the label server running on 127.0.0.1.'}
    if not yes:
        return {'preview': preview, 'apply': 'label_server.py install --yes'}
    setup_result = setup()
    path = agent_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(plistlib.dumps(agent_plist()))
    domain = f'gui/{os.getuid()}'
    launchctl('bootout', f'{domain}/{AGENT}')
    loaded = launchctl('bootstrap', domain, str(path))
    require(loaded.returncode == 0, f'launchctl bootstrap failed: {loaded.stderr.strip()}')
    return {'installed': str(path), **setup_result}


def uninstall(yes):
    if not yes:
        return {'preview': {'remove': str(agent_path())}, 'apply': 'label_server.py uninstall --yes'}
    launchctl('bootout', f'gui/{os.getuid()}/{AGENT}')
    agent_path().unlink(missing_ok=True)
    return {'removed': str(agent_path())}


def status():
    conf = config()
    return {'set_up': bool(conf), 'installed': agent_path().is_file(),
            'answering': bool(conf) and alive(conf), 'url': origin(conf) if conf else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['setup', 'serve', 'install', 'uninstall', 'status'])
    parser.add_argument('--port', type=int, default=PORT)
    parser.add_argument('--yes', action='store_true', help='install/uninstall: apply, after the preview was confirmed')
    args = parser.parse_args()
    try:
        if args.command == 'serve':
            serve()
            return 0
        result = {'setup': lambda: setup(args.port), 'install': lambda: install(args.yes),
                  'uninstall': lambda: uninstall(args.yes), 'status': status}[args.command]()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, OSError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
