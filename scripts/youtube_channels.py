"""YouTube channel ids for handles, looked up once and remembered.

A channel's feed needs its id (UC + 22 characters); people know channels by handle. A handle, a
channel URL or an id is accepted. A handle is looked up on its channel page once and stored under
<state>/sources/youtube/channels.json, so later runs read only the feeds.
"""
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import again, read_json, require, state_home, tls_context, write_json  # noqa: E402

CHANNEL_ID = re.compile(r'UC[0-9A-Za-z_-]{22}')
USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AttentionDiet/2'
PAGE_PATTERNS = (r'"externalId":"(UC[0-9A-Za-z_-]{22})"',
                 r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[0-9A-Za-z_-]{22})"')


def cache_path():
    return state_home() / 'sources' / 'youtube' / 'channels.json'


def handle_of(value):
    """'@name', 'name', 'youtube.com/@name' or a channel URL -> ('id', UC…) or ('handle', name)."""
    text = value.strip()
    found = CHANNEL_ID.fullmatch(text) or re.search(r'youtube\.com/channel/(UC[0-9A-Za-z_-]{22})', text)
    if found:
        return 'id', found.group(found.lastindex or 0)
    match = re.search(r'youtube\.com/@([\w.-]+)', text) or re.fullmatch(r'@?([\w.-]+)', text)
    require(match, f'Not a YouTube handle, channel URL or channel id: {value}')
    return 'handle', match.group(1).lower()


def page(handle, opener=None):
    opener = opener or urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls_context()))
    request = urllib.request.Request(f'https://www.youtube.com/@{handle}', headers={'User-Agent': USER_AGENT,
                                                                                    'Accept-Language': 'en'})
    def read():
        with opener.open(request, timeout=20) as response:
            return response.read(3_000_000).decode('utf-8', 'replace')
    try:
        return again(read)
    except urllib.error.HTTPError as error:
        raise ValueError(f'YouTube channel @{handle} not found (HTTP {error.code}); check the handle') from None


def channel_id(value, opener=None):
    kind, found = handle_of(value)
    if kind == 'id':
        return found
    path = cache_path()
    known = read_json(path) if path.is_file() else {}
    if found in known:
        return known[found]
    html = page(found, opener)
    match = next((m for m in (re.search(p, html) for p in PAGE_PATTERNS) if m), None)
    require(match, f'No channel id on the page of @{found}; give the channel id (UC…) instead')
    known[found] = match.group(1)
    write_json(path, known)
    return known[found]
