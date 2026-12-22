"""Exa search: web pages published inside a list's window, and Exa Decisions for watch lists.

`query` lists run one Exa search per query and hand the results on as entries, with the page's
highlights as text; the list's classifier judges them like any other entry. `watch` lists run one
search and attach the list's questions as Exa Decisions: Exa answers each question once, from the
top results of that search, and the pipeline turns the answer into one watch record.

Calls go to Exa's default endpoint (Decisions are not served on its EU endpoint) with EXA_API_KEY
from the environment or ~/.config/attention-diet/.env. Only POST /search is used.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import classify  # noqa: E402  (key lookup shared with the decision models)
from common import again, refused_for_now, require, tls_context, web_link  # noqa: E402
import item_identity as identity  # noqa: E402

SEARCH_URL = 'https://api.exa.ai/search'
KEY_ENV = 'EXA_API_KEY'
TIMEOUT_SECONDS = 60
TEXT_LIMIT = 1000
WATCH_RESULTS = 10
SEARCH_TYPES = ('lite', 'auto', 'deep')


def post(payload, opener=None):
    key = classify.api_key(KEY_ENV)
    require(key, f'{KEY_ENV} is not set (environment or {classify.key_file()})')
    request = urllib.request.Request(SEARCH_URL, data=json.dumps(payload).encode(), method='POST', headers={
        'x-api-key': key, 'Content-Type': 'application/json', 'Accept': 'application/json'})
    opener = opener or urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls_context()))
    def read():
        with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
            return json.loads(response.read())
    try:
        return again(read, passing=refused_for_now)  # a search that timed out may have run, and is paid for
    except urllib.error.HTTPError as error:
        detail = error.read(2000).decode('utf-8', 'replace')
        raise ValueError(f'Exa answered {error.code}: {detail}') from None


def body(query, hours, results, options, now, watch=None):
    """One /search request: the query, the window as a published-date floor, highlights, and decisions for a watch."""
    since = datetime.fromtimestamp(now, timezone.utc) - timedelta(hours=hours)
    payload = {'query': query, 'type': options.get('search_type', 'auto'), 'numResults': results,
               'startPublishedDate': since.strftime('%Y-%m-%dT%H:%M:%S.000Z'), 'contents': {'highlights': True}}
    if options.get('domains'):
        payload['includeDomains'] = list(options['domains'])
    if options.get('exclude_domains'):
        payload['excludeDomains'] = list(options['exclude_domains'])
    if watch:
        payload['decisions'] = {'questions': watch['questions']}
        if watch.get('decision_prompt'):
            payload['decisions']['decisionPrompt'] = watch['decision_prompt']
    return payload


def entry(row, request_id):
    url = web_link(row.get('url'))
    if not url:
        return None
    text = ' '.join(' '.join(str(h) for h in row.get('highlights') or [] if h).split()) or ' '.join(str(row.get('text') or '').split())
    host = (urlsplit(url).hostname or '').removeprefix('www.')
    image = row.get('image')
    return {'identifier': identity.canonical_identifier(url), 'url': url,
            'title': ' '.join(str(row.get('title') or '').split())[:300] or None,
            'author': row.get('author') or host or None, 'published': row.get('publishedDate'),
            'text': text[:TEXT_LIMIT] + ('…' if len(text) > TEXT_LIMIT else ''),
            'image': image if isinstance(image, str) and image.startswith('https://') else None,
            'proof': request_id}


def charge(reply):
    total = (reply.get('costDollars') or {}).get('total')
    return round(total * 1_000_000) if isinstance(total, (int, float)) and not isinstance(total, bool) else 0


def read(reply, seen, keys, coverage):
    """Entries of one reply, each page once; shown pages are counted but not returned."""
    found = []
    for row in reply.get('results') or []:
        one = entry(row, reply.get('requestId'))
        if one is None:
            coverage['unidentified'] += 1
            continue
        coverage['identified'] += 1
        key = identity.count_key(one['identifier'])
        if key in keys:
            continue
        keys.add(key)
        one['already_shown'] = key in seen
        found.append(one)
    return found


def fetch(kind, value, hours, limit, options, seen=(), watch=None, opener=None, now=None, http=None):
    """Read one list. `query`: entries of every query. `watch`: the one search's pages and its typed answers."""
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    call = http or (lambda payload: post(payload, opener))
    require(options.get('search_type', 'auto') in SEARCH_TYPES, f'search_type is one of {", ".join(SEARCH_TYPES)}')
    coverage = {'calls': 0, 'identified': 0, 'outside_window': 0, 'unidentified': 0, 'more_available': False}
    keys, seen, charged, entries = set(), set(seen), 0, []
    if kind == 'watch':
        require(watch, 'A watch list needs its watch questions')
        require(isinstance(value, str) and value.strip(), 'A watch list searches one query')
        reply = call(body(value, hours, min(limit, WATCH_RESULTS * 2), options, now, watch))
        coverage['calls'] = 1
        pages = read(reply, seen, keys, coverage)
        decisions = reply.get('decisions') or {}
        return {'entries': [], 'pages': pages, 'answers': decisions.get('answers') or {},
                'request_id': reply.get('requestId'), 'charged_micro': charge(reply), 'coverage': coverage}
    failed = []
    queries = value if isinstance(value, list) else [value]
    for query in queries:
        try:
            reply = call(body(query, hours, limit, options, now))
        except (ValueError, OSError) as error:  # the other searches are paid for and still count
            if len(failed) + 1 == len(queries):
                raise
            failed.append(f'the search "{query[:60]}" failed ({str(error)[:160]})')
            continue
        coverage['calls'] += 1
        charged += charge(reply)
        entries += [e for e in read(reply, seen, keys, coverage) if not e.pop('already_shown')]
    if failed:
        coverage['failed'] = failed
    coverage['more_available'] = len(entries) > limit
    return {'entries': entries[:limit], 'charged_micro': charged, 'coverage': coverage}


def settled(answer):
    """The answer's probability for the record line and the gate: noul as given, a choice's own option."""
    if not isinstance(answer, dict):
        return None
    if answer.get('type') == 'noul':
        return answer.get('noul')
    if answer.get('type') == 'choice':
        return (answer.get('probabilities') or {}).get(answer.get('choice'))
    return None


def words(name, answer):
    """One answer as a few words for the reason line."""
    if not isinstance(answer, dict) or answer.get('type') in (None, 'refusal'):
        return f'{name}: no answer'
    if answer['type'] == 'noul':
        return f'{name}: {answer.get("noul", 0):.2f}'
    if answer['type'] == 'choice':
        return f'{name}: {answer.get("choice")} {settled(answer) or 0:.2f}'
    if answer['type'] == 'score':
        top = max((int(k) for k in (answer.get('legend') or {'0': ''})), default=0)
        return f'{name}: {answer.get("score", 0):.2f} of {top}'
    return f'{name}: {answer["type"]}'
