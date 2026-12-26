#!/usr/bin/env python3
"""The feed on a local address: the kept items of a run's last days as one ranked column, with labels that save.

  serve   Serve the feed of an installed run on 127.0.0.1 until it is stopped (Ctrl-C).
          --run names the run definition whose run folders count, --view a view with target
          "server": its sections name the feed's lists, its template is the page. It prints the
          address to open.

The page is ordered by ranking.py. A click on + or - is written to the traces' labels.jsonl at once
(see traces.py); the same click again withdraws it. The server binds 127.0.0.1 only, answers 403 to
a request for another host, and makes a new token at each start that every write must carry. It
runs in the foreground: no login item, no background service. It writes labels.jsonl and, for the
items that need you, feed/state.json in the state home: snoozed, done or dismissed. A contract
changes only when the reader saves a stream in the Attention Contract view (see editor.py).

Refresh reads local and connected sources under one budget. Only a manual click can ask the
launching agent for remaining streams. Optional schedules run while this server is open.
"""
import argparse
from datetime import date, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
from pathlib import Path
import secrets
import signal
import threading
import sys
import time
from urllib.parse import urlsplit
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import PLUGIN, digest, read_json, require, state_home, write_json  # noqa: E402
import adapters  # noqa: E402
import contract as contract_api  # noqa: E402
import contract_view  # noqa: E402
import editor as editor_api  # noqa: E402
import keys  # noqa: E402
import labels as labels_api  # noqa: E402
import pipeline  # noqa: E402
import history  # noqa: E402
import ranking  # noqa: E402
import refresh as refresh_api  # noqa: E402
import themes  # noqa: E402
import traces  # noqa: E402
import usage  # noqa: E402
import views  # noqa: E402

MAX_BODY = 64 * 1024
VERSION = read_json(PLUGIN / '.claude-plugin' / 'plugin.json')['version']  # as this server started, not as the folder is now
POLICY = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; font-src data:; "
          'img-src data: ' + ' '.join('https://' + host for host in views.IMAGE_HOSTS) + '; '
          "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

# A finished page talks to no server; it may bring its own fonts inside the file.
PAGE_POLICY = POLICY.replace("connect-src 'self'; ", '')


SAME_LOOK = 120  # seconds from its first page: a reload this soon is the same look
STATES = ('new', 'snoozed', 'done', 'dismissed')


def states_path():
    return state_home() / 'feed' / 'state.json'


def prefs_path():
    return state_home() / 'feed' / 'prefs.json'


def seen_path(run_id):
    return state_home() / 'feed' / 'seen' / f'{run_id}.json'


def looks_path(run_id):
    return state_home() / 'feed' / 'looks' / f'{run_id}.json'


def iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec='seconds') if seconds is not None else None


def coverage(contracts, view, states):
    """Report each configured source list by the last run that tried to read it, with its last success. `current` says
    whether that was the newest run: a Refresh in the feed and one made from a chat each read their own streams.
    `unjudged` counts the items of a source that was read but whose items the model did not answer: not the site's fault."""
    rows = []
    for ident, contract in contracts.items():
        for thread, spec in contract['coverage_threads'].items():
            for name, rule in spec['lists'].items():
                key = f'{ident}.{thread}.{name}'
                section = ranking.section_for(view, key)
                if 'from' in rule or not section:
                    continue
                source = contract_api.load('source', spec['source'])
                is_agent = adapters.reads_by(source) == 'agent'
                status = None
                checked = None
                reason = None
                current = False
                unjudged = more = 0
                for state in reversed(states):
                    item = state['lists'].get(key)
                    if not item or (is_agent and item.get('reason') == refresh_api.NEEDS_AGENT):
                        continue
                    result = usage.list_status(item)
                    if item['status'] == 'unavailable' and is_agent:
                        result = 'unavailable'
                    if status is None:
                        status, current = result, state is states[-1]
                        more = bool((item.get('coverage') or {}).get('more_available'))
                        if result == 'partial' and item.get('errors'):
                            unjudged, reason = len(item['errors']), keys.why_unanswered(item['errors'])
                            if not adapters.coverage_failures(item.get('coverage') or {}):
                                status = 'unjudged'
                        if result in ('unavailable', 'failed', 'skipped') and item.get('reason'):
                            reason = item['reason']
                    if result == 'checked':
                        checked = iso(item.get('checked_at', state['started']))
                        break
                row = {'name': section['label'] if section['from'] == key else section['label'] + ' / ' + name,
                       'source': spec['source'], 'service': source['service'], 'label': adapters.display(source),
                       'agent': is_agent, 'status': status or 'skipped', 'checked': checked, 'current': current,
                       **({'unjudged': unjudged} if unjudged else {}), **({'more': True} if more else {})}
                if status is None and is_agent:
                    reason = 'Read in your chat'
                if reason:
                    row['reason'] = reason
                rows.append(row)
    return rows


class Feed:
    """One run's feed: the data block the page reads, and the labels it writes."""

    def __init__(self, run_id, view_id, clock=time.time, refresher=None):
        self.preview = None
        self.sample = None  # a preview may show another feed than its own: none, many or awkward stories
        self.copy = False   # a preview of the reader's own stories, served from a copy of their profile
        self.preview_prefs = {}  # what a preview's reader chose: kept while it runs, never written
        self.run = contract_api.load('run', run_id)
        view_id = view_id or self.run['view']
        self.view = contract_api.load('view', view_id)
        require(self.view.get('target') == 'server', f'View {view_id} is not a feed view: the feed serves a view with '
                                                     'target "server", such as examples/views/feed.json')
        contract_api.check_view_against(self.view, list(self.contracts().values()))
        self.clock = clock
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.refresher = refresher
        self.target = refresh_api.bridge()
        self.schedule = refresh_api.Schedule(run_id)
        self.editor = editor_api.Editor(self)
        self.progress = None
        self.refreshing = None  # the thread of the Refresh that is running
        self.refreshed = None   # what the last Refresh of this server answered
        for contract in self.contracts().values():
            require(traces.enabled(contract), f'Contract {contract["id"]} has memory.traces off: the feed saves labels, '
                                              'and a label needs the trace of its item. Turn memory.traces on first.')

    def contracts(self):
        return {c: contract_api.load('contract', c) for c in self.run['contracts']}

    def _current_view(self):
        if not self.preview and contract_api.path_for('view', self.view['id']).is_file():
            self.view = contract_api.load('view', self.view['id'])
        return self.view

    def data(self):
        now = self.clock()
        contracts = self.contracts()
        view = self._current_view()
        past = history.run_states(self.run['id'])
        feed = ranking.order(self.run['id'], view, now, contracts, states=past, fold=views.shows_others(view))
        states = self.states()
        feed['pinned'] = [r for r in feed['pinned'] if not self.hidden(states.get(r['key']), now)]
        marks = {key: row for contract in contracts.values() for key, row in traces.labels(contract).items()}
        host = {'labels': 'server', 'states': True, 'rail': self.prefs()['rail'], **({'fold': True} if self.prefs().get('fold') == 'on' else {}), 'refresh': True, 'refreshing': self.refresh_status()['running'], 'last_checked': iso(feed['last_checked']),
                'token': self.token}
        if self.preview:
            host.update(preview=self.preview, copy=self.copy, refresh=False, last_checked=None)
        else:
            host['coverage'] = coverage(contracts, view, past)
            unjudged = [row for row in host['coverage'] if row.get('unjudged')]
            if unjudged:
                host['unjudged'] = {'items': sum(row['unjudged'] for row in unjudged), 'why': unjudged[0]['reason']}
            host['schedule'] = self.schedule.read()['mode']
            host['usage'] = True
            host['contract'] = True
            host['run'] = self.run['id']
            host['full_check'] = f'Run the attention-diet check for run {self.run["id"]}.'
            if any(row['agent'] for row in host['coverage']):
                host['chat_refresh'] = (f'Refresh my attention-diet run {self.run["id"]} here: only the streams an agent reads '
                                        f'(pipeline.py start --run {self.run["id"]} --agent).')
            if past and past[-1].get('refresh') == 'done':
                host['last_run_kind'] = 'refresh'
            if (self.refreshed or {}).get('error'):
                host['refresh_failed'] = True
        if not views.shows_feed(view):  # the Feed shows every story; other live pages go on where the reader stopped
            seen = self.seen()
            host['seen'] = [r['key'] for r in feed['ranked'] if r['key'] in seen]
        looked = self.looked(now, max((r['first_found'] for r in feed['ranked']), default=0))
        if looked:
            host['looked'] = iso(looked)
        block = views.feed_block(view, feed, marks, host, datetime.fromtimestamp(now, timezone.utc), looked,
                                 {(c['id'], name): {i['id']: i['focus'] for i in k.get('interests', []) if i.get('focus')}
                                  for c in contracts.values() for name, k in c['classifiers'].items()})
        return self.sample(block) if self.preview and self.sample else block

    def page(self):
        data = self.data()
        if self.preview and hasattr(self.sample, 'opening'):
            data = self.sample.opening(data)
        return views.feed_page(self._current_view(), data, datetime.fromtimestamp(self.clock()).astimezone())

    def states(self):
        """{key: {state, until, at}} of the pinned items that were snoozed, done or dismissed."""
        path = states_path()
        return read_json(path) if path.is_file() else {}

    @staticmethod
    def hidden(entry, now):
        """Done and dismissed items are gone; a snoozed one is gone until its time."""
        if not entry or entry['state'] == 'new':
            return False
        return entry['state'] != 'snoozed' or datetime.fromisoformat(entry['until']).timestamp() > now

    def saves(self, write):
        """A sample's stories are made up, so a preview that shows one answers every mark and keeps none."""
        return lambda row: {'sample': True} if self.preview and self.sample else write(row)

    def set_state(self, row):
        """One card state {key, state, until} for a pinned item of this feed; written to feed/state.json."""
        require(isinstance(row, dict) and row.get('state') in STATES, 'state is one of ' + ', '.join(STATES))
        now = self.clock()
        pinned = {r['key'] for r in ranking.order(self.run['id'], self._current_view(), now, self.contracts())['pinned']}
        require(row.get('key') in pinned, 'Only an item that needs you has a state')
        until = None
        if row['state'] == 'snoozed':
            require(isinstance(row.get('until'), str), 'A snoozed item needs until, a time with its zone')
            moment = datetime.fromisoformat(row['until'].replace('Z', '+00:00'))
            require(moment.tzinfo is not None, 'until needs a time zone')
            until = moment.astimezone(timezone.utc).isoformat(timespec='seconds')
        with self.lock:
            cutoff = now - 2 * ranking.PIN_DAYS * 86400  # entries of items that left the feed long ago
            states = {k: v for k, v in self.states().items() if datetime.fromisoformat(v['at']).timestamp() > cutoff}
            states[row['key']] = {'state': row['state'], 'until': until, 'at': iso(now)}
            write_json(states_path(), states)
        return {'key': row['key'], 'state': row['state'], 'until': until}

    def seen(self):
        """{key: when} of the stories the reader moved past. Only the reader's place: nothing ranks or learns from it."""
        path = seen_path(self.run['id'])
        return read_json(path) if path.is_file() else {}

    def set_seen(self, row):
        """{key}: the reader moved past this story of the feed; written to feed/seen/<run>.json."""
        require(isinstance(row, dict) and isinstance(row.get('key'), str), 'Supply the key of a story')
        now = self.clock()
        ranked = {r['key'] for r in ranking.order(self.run['id'], self._current_view(), now, self.contracts())['ranked']}
        require(row['key'] in ranked, 'Not a story of this feed')
        with self.lock:
            # A story no run holds any more needs no entry. Another view of this run keeps its own place.
            held = {r['key'] for state in history.run_states(self.run['id']) for e in state['lists'].values() for r in e['records']}
            kept = {k: v for k, v in self.seen().items() if k in held}
            write_json(seen_path(self.run['id']), {**kept, row['key']: iso(now)})
        return {'key': row['key']}

    def looks(self):
        path = looks_path(self.run['id'])
        return read_json(path) if path.is_file() and not self.preview else {}

    def looked(self, now, newest=None):
        """When the reader looked at this feed before now: what was found since is new. A reload within SAME_LOOK
        belongs to the look before it, so it does not take the new stories away, unless a check found some in
        between: then the last look is the line. None: a first look."""
        looks = self.looks()
        last = looks.get('last')
        if newest is None:
            feed = ranking.order(self.run['id'], self._current_view(), now, self.contracts(), states=history.run_states(self.run['id']))
            newest = max((r['first_found'] for r in feed['ranked']), default=0)
        return last if last and (now - last > SAME_LOOK or newest > last) else looks.get('before')

    def look(self, row):
        """The page was on screen. Only what is new depends on it: nothing ranks or learns from it."""
        now = self.clock()
        if not self.preview:
            with self.lock:
                before, looks = self.looked(now), self.looks()
                same = 'last' in looks and before == looks.get('before') and now - looks['last'] <= SAME_LOOK
                write_json(looks_path(self.run['id']), {'last': looks['last'] if same else now, 'before': before})
        return {'looked': iso(now)}

    def usage(self):
        """What the run's lists read, kept and cost in the last days (usage.py)."""
        return usage.report(self.run, self._current_view(), self.contracts(), history.run_states(self.run['id']), self.clock())

    def contract(self):
        """The run's contracts as the page draws them (contract_view.outline)."""
        now = self.clock()
        today = datetime.fromtimestamp(now).date()
        span = self.prefs().get('contract') or {'days': usage.DAYS}
        since = date.fromisoformat(span['since']) if 'since' in span else today - timedelta(days=span['days'])
        start = datetime.combine(since, datetime.min.time()).timestamp()  # midnight where the reader is
        drawn = contract_view.outline(self.run, self._current_view(), self.contracts(), history.run_states(self.run['id']),
                                      now, (now - start) / 86400)
        return {**drawn, 'days': max(1, (today - since).days), 'since': since.isoformat(), 'today': today.isoformat()}

    def prefs(self):
        """How the reader left the page: the sidebar shown or hidden, seen stories folded away or not, and how far back the Attention Contract
        counts ({days} or {since}) once chosen. Kept across ports in feed/prefs.json."""
        path = prefs_path()
        saved = read_json(path) if path.is_file() else {}
        if self.preview:
            saved = {**saved, **self.preview_prefs}
        return {'rail': 'off' if saved.get('rail') == 'off' else 'on', **({'fold': saved['fold']} if saved.get('fold') else {}),
                **({'contract': saved['contract']} if saved.get('contract') else {})}

    def set_prefs(self, row):
        """{rail}, {fold} or {contract: {days} or {since}}: only what is named changes."""
        require(isinstance(row, dict) and row and set(row) <= {'rail', 'fold', 'contract'}, 'Supply rail, fold or contract')
        require(row.get('fold', 'on') in ('on', 'off'), 'fold is on or off')
        require(row.get('rail', 'on') in ('on', 'off'), 'rail is on or off')
        if 'contract' in row:
            span = row['contract']
            require(isinstance(span, dict) and len(span) == 1 and set(span) <= {'days', 'since'}, 'contract takes days or since')
            if 'days' in span:
                require(type(span['days']) is int and 1 <= span['days'] <= 3650, 'days is a whole number from 1 to 3650')
            else:
                since = date.fromisoformat(span['since'])
                require(date(2000, 1, 1) <= since <= datetime.fromtimestamp(self.clock()).date(), 'since is a past date or today')
                row = {**row, 'contract': {'since': since.isoformat()}}
        with self.lock:
            changed = {**self.prefs(), **row}
            if self.preview:  # a preview leaves nothing behind
                self.preview_prefs = changed
            else:
                write_json(prefs_path(), changed)
        return changed

    def refresh_status(self):
        running = bool(self.refreshing and self.refreshing.is_alive())
        return {'running': running, 'last': self.refreshed,
                **({'progress': self.progress} if running and self.progress else {})}

    def set_schedule(self, row):
        require(not self.preview and isinstance(row, dict) and set(row) == {'mode'}, 'Supply a schedule')
        with self.lock:
            return self.schedule.set(row['mode'], self.clock())

    def automatic(self, opened=False):
        if self.preview or self.schedule.read()['mode'] == 'off':
            return False
        # a chat's Refresh read other streams, and a check that reached nothing was none
        past = [s for s in history.run_states(self.run['id']) if not s.get('agent_only') and not refresh_api.reached_nothing(s)]
        return self.refresh(automatic=True, opened=opened, last_run=past[-1]['started'] if past else None)

    def refresh(self, automatic=False, opened=False, last_run=None):
        """Start one Refresh run of this feed's run definition, unless one is running."""
        if self.preview:
            return False

        def progress(message):
            self.progress = message

        def work(before):
            missed = True
            try:
                run = contract_api.load('run', self.run['id'])
                if self.refresher:
                    result = self.refresher(run)
                else:
                    target = None if automatic else self.target
                    result = pipeline.refresh(run, connected=lambda state: refresh_api.connect(state, target, progress),
                                              progress=progress)
                self.refreshed = {'kept': result.get('kept'), 'notices': result.get('notices', [])}
                missed = 'dir' in result and refresh_api.reached_nothing(pipeline.load_state(result['dir']))
            except Exception as error:  # noqa: BLE001  whatever a source or the model raised: shown, not fatal
                self.refreshed = {'error': str(error)}
            if missed:
                self.schedule.missed(self.clock(), before)
            else:
                self.schedule.reached()

        with self.lock:
            if self.refresh_status()['running']:
                return False
            now = self.clock()
            if automatic and not self.schedule.due(now, opened, last_run):
                return False
            before = self.schedule.read()['last']
            self.schedule.mark(now)
            self.progress = 'Checking sources'
            self.refreshing = threading.Thread(target=work, args=(before,), daemon=True)
            self.refreshing.start()
            return True

    def label(self, row):
        """One label {key, list, run, label, comment} for an item of this run's contracts."""
        require(isinstance(row, dict) and isinstance(row.get('list'), str) and row['list'].split('.')[0] in self.run['contracts'],
                'The label names no list of this run')
        return labels_api.add(labels_api.normalize_rows([{k: row.get(k) for k in ('key', 'list', 'run', 'label', 'comment')}]))


def local_handler(token, page, reads, writes, refresh=None, policy=POLICY):
    """Same loopback and write protections for the timeline and the separate blind review."""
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
            self.send_header('Content-Security-Policy', policy)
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
                    return self._send(200, page(), 'text/html; charset=utf-8')
                if path in reads:
                    return self._send(200, reads[path]())
            except (ValueError, OSError, KeyError, TypeError) as error:
                return self._send(500, {'error': str(error)})
            return self._send(404, {'error': 'not found'})

        def do_POST(self):
            if not self._host_ok():
                return self._send(403, {'error': 'wrong host'})
            if not hmac.compare_digest(self.headers.get('X-Attention-Token') or '', token):
                return self._send(403, {'error': 'token'})
            if refresh and urlsplit(self.path).path == '/refresh':
                started = refresh()
                return self._send(202 if started else 409, {'started': started, **reads['/refresh']()})
            action = writes.get(urlsplit(self.path).path)
            if not action:
                return self._send(404, {'error': 'not found'})
            try:
                length = int(self.headers.get('Content-Length') or 0)
            except ValueError:
                length = 0
            if not 0 < length <= MAX_BODY:
                return self._send(413, {'error': 'body size'})
            try:
                result = action(json.loads(self.rfile.read(length)))
            except (ValueError, KeyError, TypeError, OSError) as error:
                return self._send(400, {'error': str(error)})
            return self._send(200, result)

    return Handler


class FeedServer(ThreadingHTTPServer):
    next_check = 0

    def service_actions(self):
        if time.monotonic() >= self.next_check:
            self.next_check = time.monotonic() + 30
            try:
                self.feed.automatic()
            except (OSError, ValueError, KeyError, TypeError):
                self.feed.refreshed = {'error': 'Could not read the refresh schedule'}


def make_server(run_id, view_id, port=0, clock=time.time, refresher=None):
    """The server, bound to 127.0.0.1 and not yet serving; port 0 takes a free one."""
    feed = Feed(run_id, view_id, clock, refresher)
    reads = {'/feed': feed.data, '/refresh': feed.refresh_status, '/usage': feed.usage}
    reads['/contract'] = feed.contract
    writes = {'/labels': feed.saves(feed.label), '/state': feed.saves(feed.set_state), '/prefs': feed.set_prefs,
              '/seen': feed.saves(feed.set_seen), '/look': feed.look}
    reads['/whoami'] = lambda: whoami(run_id, feed.view['id'])
    writes['/schedule'] = feed.set_schedule
    editor = feed.editor
    writes.update({'/stream': editor.open, '/stream/preview': editor.preview, '/stream/score': editor.score,
                   '/stream/save': editor.save, '/stream/undo': editor.undo})
    writes['/opened'] = lambda _: {'started': feed.automatic(opened=True)}
    if views.shows_feed(feed.view):
        view_id = feed.view['id']
        reads['/themes'] = lambda: themes.library(view_id=view_id)
        writes['/theme'] = lambda choice: themes.select(choice, view_id)
    handler = local_handler(feed.token, feed.page, reads, writes, feed.refresh)
    server = FeedServer(('127.0.0.1', port), handler)
    server.daemon_threads = True
    server.feed = feed
    return server


def ports_path():
    return state_home() / 'feed' / 'ports.json'


def known_ports():
    try:
        return read_json(ports_path())
    except (OSError, ValueError):
        return {}


def open_already(run_id, view_id, port):
    """What answers at that port, if it is this very feed: the same run, view and state home. Else None."""
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{port}/whoami', timeout=2) as answer:
            found, own = json.loads(answer.read(2000)), whoami(run_id, view_id)
            return found if all(found.get(k) == own[k] for k in ('run', 'view', 'state')) else None
    except (OSError, ValueError, AttributeError):
        return None


def whoami(run_id, view_id):
    return {'run': run_id, 'view': view_id, 'state': digest(str(state_home().resolve())), 'version': VERSION, 'pid': os.getpid()}


def serve(run_id, view_id, port=0, preview=None, launch=False, sample=None, copy=False):
    """Serve a feed at its own address: the port it had last time, while nothing else uses it."""
    view_id = view_id or contract_api.load('run', run_id)['view']
    name, server = f'{run_id}/{view_id}', None
    last = None if preview or port else known_ports().get(name)
    if last:
        found = open_already(run_id, view_id, last)
        if found:
            url = f'http://127.0.0.1:{last}/'
            print(url, flush=True)
            print('This feed is already open at this address.', file=sys.stderr)
            if found.get('version') != VERSION:
                process = f' (process {found["pid"]})' if isinstance(found.get('pid'), int) else ''
                print(f'It still runs version {found.get("version") or "2.81 or earlier"}, and {VERSION} is installed. '
                      f'Stop that server{process} and open the feed again to use the new one.', file=sys.stderr)
            if launch:
                import webbrowser
                webbrowser.open(url)
            return
        try:
            server = make_server(run_id, view_id, last)
        except OSError:  # another program has the port now
            pass
    server = server or make_server(run_id, view_id, port)
    if not preview:
        write_json(ports_path(), {**known_ports(), name: server.server_address[1]})
    server.feed.preview, server.feed.sample, server.feed.copy = preview, sample, copy
    run_server(server, launch)


def make_page_server(page, port=0):
    """Serves one finished page, drawn again on every load, so an edited theme shows after a reload. Saves nothing."""
    server = ThreadingHTTPServer(('127.0.0.1', port), local_handler(secrets.token_urlsafe(24), page, {}, {}, policy=PAGE_POLICY))
    server.daemon_threads = True
    return server


def run_server(server, launch=False):
    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    url = f'http://127.0.0.1:{server.server_address[1]}/'
    print(url, flush=True)
    if launch:
        import webbrowser
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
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
    parser.add_argument('--view', help='an installed view id with target "server" (default: the run\'s view)')
    parser.add_argument('--port', type=int, default=0, help='the port on 127.0.0.1 (default: the one this feed had last, else a free one)')
    args = parser.parse_args()
    try:
        serve(args.run, args.view, args.port)
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
