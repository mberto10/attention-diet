"""Opt-in, read-only API clients for the feed's local refresh. No connector credentials are borrowed."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import html
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import time
from urllib.parse import parse_qs, quote, urlencode, urlsplit
import urllib.request
import webbrowser

from classify import api_key
from common import home, read_json, require, tls_context, web_link, write_json

GMAIL = 'https://gmail.googleapis.com/gmail/v1/users/me/'
TOKEN = 'https://oauth2.googleapis.com/token'
SCOPE = 'https://www.googleapis.com/auth/gmail.readonly'
SEARCH = 'https://api.parallel.ai/v1/search'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, headers=None, data=None):
    opener = urllib.request.build_opener(NoRedirect(), urllib.request.HTTPSHandler(context=tls_context()))
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with opener.open(req, timeout=25) as response:
            result = json.load(response)
    except (OSError, ValueError, HTTPException) as error:
        # Provider errors and callback URLs can contain secrets or account data.
        raise ValueError(f'{urlsplit(url).hostname} request failed ({getattr(error, "code", "connection")})') from None
    require(isinstance(result, dict), 'Invalid API response')
    return result


def credentials(account):
    return home() / 'gmail' / (hashlib.sha256(account.strip().lower().encode()).hexdigest() + '.json')


def gmail_headers(token, account):
    headers = {'Authorization': 'Bearer ' + token}
    profile = request(GMAIL + 'profile', headers)
    require(profile.get('emailAddress', '').lower() == account.strip().lower(), 'Gmail signed in as another account')
    return headers


def authorize(client, account):
    """Desktop OAuth with a single-use loopback callback and PKCE. No tokens go through the feed."""
    installed = read_json(client).get('installed')
    require(installed, 'Use the JSON of an OAuth client of the type Desktop app')
    app = {k: installed[k] for k in ('client_id', 'client_secret')}
    nonce, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    codes = []

    class Callback(BaseHTTPRequestHandler):
        timeout = 5  # a browser may open a connection it never uses: it must not hold up the real callback

        def log_message(self, *args):
            pass

        def do_GET(self):
            parts = urlsplit(self.path)
            params = parse_qs(parts.query)
            if (parts.path != '/' or self.headers.get('Host') != host or
                    not hmac.compare_digest(params.get('state', [''])[0].encode(), nonce.encode())):
                return self.send_error(400)
            codes.append(params.get('code', [''])[0])
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(b'You can close this tab and return to the terminal.')

    with HTTPServer(('127.0.0.1', 0), Callback) as server:
        host = f'127.0.0.1:{server.server_port}'
        redirect = 'http://' + host + '/'
        server.timeout = 1
        url = 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(dict(
            client_id=app['client_id'], redirect_uri=redirect, response_type='code', scope=SCOPE,
            access_type='offline', prompt='consent', login_hint=account, state=nonce,
            code_challenge_method='S256', code_challenge=challenge))
        if not webbrowser.open(url):
            print(url)
        deadline = time.monotonic() + 180
        while not codes and time.monotonic() < deadline:
            server.handle_request()
    require(codes and codes[0], 'Gmail authorization cancelled or timed out')
    reply = request(TOKEN, data=urlencode(dict(app, code=codes[0], code_verifier=verifier, redirect_uri=redirect,
                                               grant_type='authorization_code')).encode())
    gmail_headers(reply['access_token'], account)
    write_json(credentials(account), dict(app, refresh_token=reply['refresh_token']))


def gmail(task, check):
    account = task['account']
    auth = read_json(credentials(account))
    check()
    try:
        token = request(TOKEN, data=urlencode(dict(auth, grant_type='refresh_token')).encode())
    except ValueError as error:
        require('(400)' not in str(error), 'Gmail access expired or was revoked. Connect the account again.')
        raise
    check()
    headers = gmail_headers(token['access_token'], account)
    fetch = task['fetch']
    query = {'q': fetch['value'], 'maxResults': min(fetch['max'], 500)}
    items = []
    while len(items) < fetch['max']:
        check()
        page = request(GMAIL + 'threads?' + urlencode(query), headers)
        for thread in page.get('threads', []):
            check()
            tid = thread['id']
            fields = 'messages(id,internalDate,labelIds,snippet,payload(headers))'
            result = request(GMAIL + 'threads/' + quote(tid, safe='') + '?' + urlencode({'fields': fields}), headers)
            sent = [m for m in result.get('messages', []) if 'DRAFT' not in m.get('labelIds', [])]
            if not sent:
                continue  # an unsent draft is nobody's message yet
            latest = max(sent, key=lambda m: int(m['internalDate']))
            names = {h['name'].lower(): h['value'] for h in latest['payload']['headers']}
            url = 'https://mail.google.com/mail/?' + urlencode({'authuser': account}) + '#all/' + quote(tid, safe='')
            when = datetime.fromtimestamp(int(latest['internalDate']) / 1000, timezone.utc)
            items.append(dict(identifier=latest['id'], title=names.get('subject'), author=names.get('from'),
                              text=html.unescape(latest.get('snippet') or ''), published=when.isoformat(), url=url, view_url=url))
            if len(items) == fetch['max']:
                break
        if not page.get('nextPageToken'):
            break
        query['pageToken'] = page['nextPageToken']
    return items


def parallel(task, key):
    args = task['call']['args']
    queries = args['search_queries']
    body = dict(objective=args['objective'], search_queries=queries if isinstance(queries, list) else [queries],
                advanced_settings={'max_results': task['fetch']['max']})
    result = request(SEARCH, {'x-api-key': key, 'Content-Type': 'application/json'}, json.dumps(body).encode())
    require(result['search_id'].startswith('search_'), 'Parallel returned no search ID')
    items = []
    for row in result['results']:
        url = web_link(row.get('url'))
        if not url:
            continue
        items.append(dict(identifier=url, url=url, title=row.get('title'), author=urlsplit(url).hostname,
                          published=row.get('publish_date'), text=' '.join(row.get('excerpts') or []),
                          search_id=result['search_id']))
    return items


def reader(run_id, task):
    """Return a direct reader only for an explicitly connected source. Cost is in microdollars."""
    if task['fetch']['kind'] != 'query':
        return None
    if task['source'] == 'gmail' and task.get('connector') == 'Gmail' and task.get('account') and credentials(task['account']).is_file():
        return 'gmail-api', 0, lambda check: gmail(task, check)
    if (task['source'] == 'parallel-web' and task.get('connector') == 'Parallel'
            and run_id in (api_key('ATTENTION_DIET_PARALLEL_RUNS') or '').replace(',', ' ').split()):
        key = api_key('PARALLEL_API_KEY')
        require(key, 'Set PARALLEL_API_KEY for direct search')
        cost = 5000 + 1000 * max(0, task['fetch']['max'] - 10)
        return 'parallel-api', cost, lambda check: parallel(task, key)
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('account', help='Gmail address to authorize for read-only local refresh')
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--client', type=Path, help='Google desktop OAuth client JSON')
    group.add_argument('--disconnect', action='store_true', help='Remove this local grant')
    args = parser.parse_args()
    if args.disconnect:
        credentials(args.account).unlink(missing_ok=True)
        print('Local grant removed. Revoke access in your Google account to invalidate it there.')
    else:
        authorize(args.client.expanduser(), args.account)
        print('Gmail connected for read-only refresh.')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError) as error:
        raise SystemExit(f'Gmail setup failed: {error}') from None
