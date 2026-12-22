"""Hugging Face daily papers: the papers the community put on huggingface.co/papers, by day.

One request per day of the window (daily_papers?date=YYYY-MM-DD). Papers are counted once,
filtered by a minimum of upvotes (the list's value), sorted by upvotes, and the unseen best up to
the list's max are returned with their abstract as text.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import again, require, tls_context  # noqa: E402
import item_identity as identity  # noqa: E402

API = 'https://huggingface.co/api/daily_papers?date={date}&limit=100'
USER_AGENT = 'AttentionDiet/2 (+https://github.com/mberto10/mberto-compound)'
TEXT_LIMIT = 1000
MAX_BYTES = 5 * 1024 * 1024


def download(url, opener=None):
    opener = opener or urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls_context()))
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    def read():
        with opener.open(request, timeout=30) as response:
            return response.read(MAX_BYTES + 1)
    body = again(read)
    require(len(body) <= MAX_BYTES, 'Hugging Face answer exceeds 5 MB; not read')
    return json.loads(body)


def days(window_hours, now):
    today = datetime.fromtimestamp(now, timezone.utc).date()
    count = max(1, -(-window_hours // 24)) + 1  # a window of 24 hours reaches into yesterday
    return [today - timedelta(days=n) for n in range(count)]


def entry(row):
    paper = row.get('paper') or {}
    paper_id = paper.get('id')
    if not paper_id:
        return None
    url = f'https://huggingface.co/papers/{paper_id}'
    text = ' '.join(str(paper.get('summary') or row.get('summary') or '').split())
    authors = [a.get('name') for a in paper.get('authors') or [] if a.get('name')]
    organization = (paper.get('organization') or row.get('organization') or {}).get('fullname')
    return {'identifier': identity.canonical_identifier(url), 'url': url,
            'title': ' '.join(str(paper.get('title') or row.get('title') or '').split()) or None,
            'author': organization or (authors[0] + (' et al.' if len(authors) > 1 else '') if authors else None),
            'published': paper.get('submittedOnDailyAt') or row.get('publishedAt'),
            'text': text[:TEXT_LIMIT] + ('…' if len(text) > TEXT_LIMIT else ''),
            'image': next((u for u in (row.get('thumbnail'), paper.get('thumbnail')) if isinstance(u, str) and u.startswith('https://')), None),
            'engagement': {'likes': paper.get('upvotes'), 'comments': row.get('numComments'),
                           'github_stars': paper.get('githubStars')}}


def fetch(min_upvotes, window_hours, max_items, seen=(), opener=None, now=None):
    floor = int(min_upvotes or 0)
    now = datetime.now(timezone.utc).timestamp() if now is None else now
    coverage = {'calls': 0, 'identified': 0, 'outside_window': 0, 'unidentified': 0, 'more_available': False}
    keys, found = set(seen), []
    for day in days(window_hours, now):
        rows = download(API.format(date=day.isoformat()), opener)
        coverage['calls'] += 1
        for row in rows if isinstance(rows, list) else []:
            one = entry(row)
            if one is None:
                coverage['unidentified'] += 1
                continue
            coverage['identified'] += 1
            key = identity.count_key(one['identifier'])
            if key in keys or (one['engagement']['likes'] or 0) < floor:
                continue
            keys.add(key)
            found.append(one)
    found.sort(key=lambda e: -(e['engagement']['likes'] or 0))
    coverage['more_available'] = len(found) > max_items
    return {'entries': found[:max_items], 'charged_micro': 0, 'coverage': coverage}
