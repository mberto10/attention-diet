#!/usr/bin/env python3
"""Read public posts through treg (treg.to), bounded before any text leaves.

treg is only for sources that are hard to read without a custom adapter, such as X. The calls come
from a source adapter (sources/x-treg.json) filled with a list's values, never from the caller, so
this module cannot call a tool the adapter did not name. treg relays each call to a data vendor and
bills the treg account signed in with the `treg` CLI; this module holds no credentials. Every row is
normalized into one entry shape: a stable identifier, the text, and engagement counts.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import require, web_link  # noqa: E402
import item_identity as identity  # noqa: E402

ACCOUNT_KEY = 'treg:public'
TEXT_LIMIT = 1000  # Fixed, so the comparison basis of an unchanged post is identical across runs.
TIMEOUT_SECONDS = 60
MAX_OUTPUT_BYTES = 8 * 1024 * 1024

# Field names vendors use for the same thing. Dotted paths reach into nested objects.
FIELDS = {
    'id': 'id_str id rest_id aweme_id video_id post_id objectID',
    'url': 'permalink share_url url link hn_url web_url',  # Reddit: the thread, not the linked image
    'text': 'full_text text title desc description selftext caption content story_text tagline',
    'author': 'authorUsername author.userName author.username author.unique_id author.screen_name user.screen_name channel.name '
              'author.name author username screen_name',
    'created': 'created_at createdAt created_utc createdUtc create_time createTime published_at '
               'publishedAt timestamp time',
    'likes': 'favorite_count likeCount like_count likes ups score points statistics.digg_count digg_count',
    'comments': 'reply_count replyCount num_comments comment_count comments statistics.comment_count',
    'shares': 'retweet_count retweetCount reposts share_count statistics.share_count',
    'views': 'view_count viewCount views play_count statistics.play_count',
}
TIMEFRAMES = ((48, 'day'), (168, 'week'), (744, 'month'), (float('inf'), 'year'))  # top of day for runs every day or two
WRAPPERS = ('aweme_info', 'data', 'legacy', 'tweet', 'post')  # vendors that wrap each row once more
PLACEHOLDER = re.compile(r'\{(since_unix|since_iso|since_date|timeframe|account|from_accounts|query)\}')


def _get(row, path):
    value = row
    for part in path.split('.'):
        value = value.get(part) if isinstance(value, dict) else None
    return value


def first(row, field):
    for path in FIELDS[field].split():
        value = _get(row, path)
        if value not in (None, '', [], {}):
            return value
    return None


def count(value):
    """A number from 1234, '1,234', '1.2K' or '3M views'; 0 when nothing numeric is there."""
    if isinstance(value, bool):
        return 0
    if isinstance(value, (int, float)):
        return int(value)
    match = re.search(r'([\d][\d.,]*)\s*([kmb])?', str(value or '').lower())
    if not match:
        return 0
    number = float(match.group(1).replace(',', '') or 0)
    return int(number * {'k': 1e3, 'm': 1e6, 'b': 1e9}.get(match.group(2) or '', 1))


DAY_ONLY = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def moment(value):
    """An absolute UTC time from epoch seconds or milliseconds, ISO 8601 or Twitter's format; else None.
    A date without a time of day (2026-11-30, as Parallel gives it) is that day at 00:00 UTC."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and value.strip().isdigit()):
        seconds = float(value)
        seconds = seconds / 1000 if seconds > 1e12 else seconds
        return datetime.fromtimestamp(seconds, timezone.utc)
    text = str(value).strip()
    if DAY_ONLY.match(text):
        return datetime.strptime(text, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    for parse in (lambda v: datetime.fromisoformat(v.replace('Z', '+00:00')),
                  lambda v: datetime.strptime(v, '%a %b %d %H:%M:%S %z %Y')):
        try:
            parsed = parse(text)
        except ValueError:
            continue
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None  # no zone, no absolute time
    return None


def unwrapped(row):
    inner = next((row[key] for key in WRAPPERS if isinstance(row.get(key), dict)), None)
    return {**row, **inner} if inner else row


def rows(document):
    """The largest list of objects anywhere in a vendor answer, each row unwrapped once."""
    best = []

    def is_post(row):
        row = unwrapped(row)
        return first(row, 'created') is not None and first(row, 'text') is not None

    def walk(node):
        nonlocal best
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            objects = [item for item in node if isinstance(item, dict)]
            if len(objects) > len(best):
                best = objects
            for item in objects:
                if not is_post(item):  # what is inside a post (its links, its replies) is not the list of posts
                    walk(item)

    walk(document)
    return [unwrapped(row) for row in best]


def _post_url(url):
    if isinstance(url, str) and url.startswith('/r/'):
        url = 'https://www.reddit.com' + url
    if isinstance(url, str) and re.search(r'(^|\.)(x|twitter|tiktok)\.com/', url):
        url = url.split('?')[0]  # tracking parameters are not part of a post's identity
    return web_link(url.rstrip('/')) if isinstance(url, str) else None


def entry(row, source_label, catalog_id, default_author=None):
    """One normalized entry, or None when the row has neither a post link nor a vendor id."""
    url = _post_url(first(row, 'url'))
    raw_id = first(row, 'id')
    if not url and raw_id is None:
        return None
    identifier = identity.canonical_identifier(url or f'{catalog_id}:{raw_id}')
    title = row['title'] if isinstance(row.get('title'), str) and 'subreddit' in row else None  # a Reddit post
    body = ' — '.join(p for p in (title, row.get('selftext')) if p) if title else first(row, 'text')
    text = ' '.join(str(body or '').split())
    clipped = text[:TEXT_LIMIT].rstrip() + '…' if len(text) > TEXT_LIMIT else text
    author = first(row, 'author')
    author = author if isinstance(author, str) and author.strip() else default_author  # a timeline names no author
    created = moment(first(row, 'created'))
    sender = ('@' + author.lstrip('@')) if author else source_label
    basis = {'sender': sender, 'text': clipped or identifier}
    if created:
        basis['occurred_at'] = created.isoformat()
    engagement = {name: count(first(row, name)) for name in ('likes', 'comments', 'shares', 'views')}
    linked = row.get('url') if isinstance(row.get('url'), str) else ''
    image = linked if re.match(r'https://(i|preview)\.redd\.it/\S+\.(jpe?g|png|webp|gif)(\?\S*)?$', linked) else None
    return {'identifier': identifier, 'url': url, 'title': ' '.join(title.split())[:300] if title else None, 'author': author,
            'image': image,
            'published': created.isoformat() if created else None,
            'text': clipped, 'text_truncated': len(text) > TEXT_LIMIT, 'engagement': engagement, 'basis': basis}


def window_values(window_hours, now):
    since = now - window_hours * 3600
    return {'since_unix': str(int(since)),
            'since_iso': datetime.fromtimestamp(since, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
            'since_date': datetime.fromtimestamp(since, timezone.utc).strftime('%Y-%m-%d'),
            'timeframe': next(name for limit, name in TIMEFRAMES if window_hours <= limit)}


def fill(value, values):
    """Replace window placeholders in every string of a query or body; other values pass unchanged."""
    if isinstance(value, str):
        return PLACEHOLDER.sub(lambda m: values[m.group(1)], value)
    if isinstance(value, dict):
        return {key: fill(item, values) for key, item in value.items()}
    if isinstance(value, list):
        return [fill(item, values) for item in value]
    return value


def interleave(groups):
    """Round-robin across calls, so the batch limit never cuts every post of a later handle."""
    out = []
    for i in range(max((len(g) for g in groups), default=0)):
        out += [g[i] for g in groups if i < len(g)]
    return out


def treg_binary():
    found = os.environ.get('TREG_BIN') or shutil.which('treg') or str(Path('~/.local/bin/treg').expanduser())
    require(Path(found).is_file(), 'The treg CLI is not installed; see https://treg.to/llms.txt and sign in with treg login')
    return found


def run_treg(argv):
    """Run the treg CLI without a shell; return its parsed JSON."""
    done = subprocess.run(argv, capture_output=True, timeout=TIMEOUT_SECONDS, check=False)
    require(len(done.stdout) <= MAX_OUTPUT_BYTES, 'treg answer exceeds 8 MB; not read')
    if done.returncode != 0:
        message = (done.stderr or done.stdout).decode('utf-8', 'replace').strip().splitlines()
        raise ValueError('treg call failed: ' + (message[-1] if message else f'exit {done.returncode}'))
    try:
        return json.loads(done.stdout)
    except ValueError:
        raise ValueError('treg answered with something other than JSON') from None


def call_argv(binary, call):
    argv = [binary, '--json', 'call', call['catalog_id']]
    if call.get('method', 'GET') != 'GET':
        argv += ['--method', call['method'], '--data', json.dumps(call['body'], ensure_ascii=False)]
    for key, value in call['query'].items():
        argv += ['--query', f'{key}={value}']
    return argv


def fetch_calls(spec, value_sets, label, window_hours, max_items, seen=(), runner=None, now=None, retries=1):
    """One bounded read across several calls of one fetch kind: at most max_items unseen entries inside the window."""
    require(type(max_items) is int and max_items >= 0, 'max_items must be a nonnegative integer')
    now = time.time() if now is None else now
    binary = treg_binary() if runner is None else 'treg'
    skip_replies = spec.get('skip_replies', False)
    identified, unidentified, outside, replies, charged = 0, 0, 0, 0, 0
    keys = set(seen)
    cutoff = now - window_hours * 3600
    window = window_values(window_hours, now)
    per_call, made, failed, retried = [], [], [], 0
    for extra in value_sets:
        values = {**window, **extra}
        call = {'catalog_id': spec['catalog_id'], 'method': spec.get('method', 'GET'),
                'body': fill(spec.get('body', {}), values), 'query': {k: str(v) for k, v in fill(spec.get('query', {}), values).items()}}
        made.append(call['query'] or call['body'])
        payload, error, attempt = None, None, 0
        for attempt in range(retries + 1):  # a routed provider sometimes answers with nothing usable; ask again
            try:
                answer = (runner or run_treg)(call_argv(binary, call))
            except (ValueError, subprocess.TimeoutExpired) as caught:
                error = caught
                continue
            cost = (answer.get('_treg') or {}).get('charged_micro') if isinstance(answer, dict) else None
            if isinstance(cost, (int, float)):
                charged += int(cost)
            payload, error = (answer.get('result', answer) if isinstance(answer, dict) else answer), None
            if any(entry(row, label, spec['catalog_id']) for row in rows(payload)):
                break
        retried += attempt
        if payload is None:
            failed.append({'call': made[-1], 'error': str(error)})
            continue
        found = []
        for row in rows(payload):
            item = entry(row, label, spec['catalog_id'], extra.get('account'))
            if item is None:
                unidentified += 1  # counted, never given a made-up identity
                continue
            identified += 1
            if item['published'] and datetime.fromisoformat(item['published']).timestamp() < cutoff:
                outside += 1
                continue
            if skip_replies and item['text'].startswith('@'):
                replies += 1
                continue
            key = identity.count_key(item['identifier'])
            if key not in keys:  # also drops a row the vendor listed twice
                keys.add(key)
                found.append(item)
        per_call.append(found)
    require(per_call or not made, 'treg call failed: ' + (failed[0]['error'] if failed else 'no call made'))
    entries = interleave(per_call)
    return {'entries': entries[:max_items], 'charged_micro': charged,
            'coverage': {'calls': len(made), 'failed_calls': failed, 'retried_calls': retried, 'identified': identified,
                         'unidentified': unidentified, 'outside_window': outside, 'replies_skipped': replies,
                         'more_available': len(entries) > max_items}}
