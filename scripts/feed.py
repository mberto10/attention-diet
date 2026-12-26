#!/usr/bin/env python3
"""Read one RSS or Atom feed named in a contract, bounded before any entry text leaves this helper.

The feed URL comes from the contract, never from the caller, so this helper cannot be pointed at an
arbitrary address. It returns at most the requested number of unseen entries in document order,
each with a stable identifier and a deterministic comparison basis, and says whether the document
holds more. No sign-in, cookies or credentials are used; a feed is public by definition here.
"""
from collections import Counter
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.parse import urljoin
import urllib.request
import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import again, require, tls_context, validate_public_https, web_link  # noqa: E402
import item_identity as identity  # noqa: E402

MAX_BYTES = 5 * 1024 * 1024
TIMEOUT_SECONDS = 20
TEXT_LIMIT = 1000  # Fixed, so the comparison basis of an unchanged entry is identical across runs.
USER_AGENT = 'AttentionDiet/2 (+https://github.com/mberto10/attention-diet)'
ACCOUNT_KEY = 'feed:public'

ATOM = '{http://www.w3.org/2005/Atom}'
RSS1 = '{http://purl.org/rss/1.0/}'
DC = '{http://purl.org/dc/elements/1.1/}'
CONTENT = '{http://purl.org/rss/1.0/modules/content/}'
MEDIA = '{http://search.yahoo.com/mrss/}'


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {'p', 'br', 'li', 'div', 'h1', 'h2', 'h3', 'h4', 'blockquote'}:
            self.parts.append(' ')


def plain(value):
    """Markup in a feed is data: keep its visible text, drop tags, collapse whitespace."""
    if not value:
        return ''
    parser = _Text()
    parser.feed(value)
    parser.close()
    return ' '.join(''.join(parser.parts).split())


def clip(text, limit=TEXT_LIMIT):
    return (text[:limit].rstrip() + '…', True) if len(text) > limit else (text, False)


def timestamp(value):
    if not value or not value.strip():
        return None
    value = value.strip()
    try:
        parsed = parsedate_to_datetime(value)  # RSS: RFC 822
    except (TypeError, ValueError, IndexError, OverflowError):
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))  # Atom: RFC 3339
        except ValueError:
            return None
    if parsed.tzinfo is None:
        return None  # A time without a zone is not an absolute source time.
    try:
        return parsed.astimezone(timezone.utc).isoformat()
    except OverflowError:  # year 1 or 9999, a placeholder rather than a date
        return None


def _text(element, *paths):
    for path in paths:
        found = element.find(path)
        if found is not None and (found.text or '').strip():
            return found.text.strip()
    return ''


def _atom_link(entry):
    links = entry.findall(ATOM + 'link')
    for link in links:
        if link.get('rel', 'alternate') == 'alternate' and link.get('href'):
            return link.get('href').strip()
    return links[0].get('href', '').strip() if links else ''


def is_page(document):
    head = document[:4096].lstrip(b'\xef\xbb\xbf \t\r\n').lower()
    return head.startswith((b'<!doctype html', b'<html')) or (b'<html' in head and b'<rss' not in head and b'<feed' not in head)


def identity_of(ident, link, links, header):
    """An entry's own id where it can only mean this entry. A bare number or a short word repeats from feed to feed,
    so there the link says which entry it is, or the feed's own address when the link does not tell entries apart."""
    if not ident or len(ident) >= 20 or re.search(r'[:/]', ident):
        return ident or link
    if link and links[link] == 1:
        return link
    return f'{link or header["link"] or header["title"]}#{ident}'


def parse(document):
    """Parse RSS 2.0, RSS 1.0 (RDF) or Atom bytes into a feed header and entries in document order."""
    require(isinstance(document, bytes), 'Feed document must be bytes')
    head = document[:4096].lower()
    require(not is_page(document), 'This address sent a web page, not a feed. If it always does, start.py import finds the feed of the site')
    # Entity declarations are how XML expansion attacks work; ordinary feeds never need them.
    require(b'<!doctype' not in head and b'<!entity' not in document.lower(),
            'Feed declares a DOCTYPE or entities; refusing to parse it')
    try:
        root = ET.fromstring(document)
    except (ET.ParseError, LookupError, ValueError) as error:  # also an encoding Python does not know
        raise ValueError(f'Not a well-formed feed: {error}') from None
    if root.tag == ATOM + 'feed':
        header = {'title': _text(root, ATOM + 'title'), 'link': web_link(_atom_link(root))}
        raw = []
        for entry in root.findall(ATOM + 'entry'):
            author = _text(entry, f'{ATOM}author/{ATOM}name') or _text(root, f'{ATOM}author/{ATOM}name')
            body = (_text(entry, ATOM + 'summary') or _text(entry, f'{MEDIA}group/{MEDIA}description')
                    or _text(entry, ATOM + 'content'))
            raw.append({'id': _text(entry, ATOM + 'id'), 'link': _atom_link(entry), 'title': _text(entry, ATOM + 'title'),
                        'author': author, 'published': _text(entry, ATOM + 'published', ATOM + 'updated'), 'body': body})
        kind = 'atom'
    elif root.tag == 'rss':
        channel = root.find('channel')
        require(channel is not None, 'RSS document has no channel')
        header = {'title': _text(channel, 'title'), 'link': web_link(_text(channel, 'link'))}
        raw = [{'id': _text(item, 'guid'), 'link': _text(item, 'link'), 'title': _text(item, 'title'),
                'author': _text(item, DC + 'creator', 'author'), 'source': _text(item, 'source'), 'published': _text(item, 'pubDate', DC + 'date'),
                'body': _text(item, 'description', MEDIA + 'description', CONTENT + 'encoded')}
               for item in channel.findall('item')]
        kind = 'rss'
    elif root.tag.endswith('RDF'):
        channel = root.find(RSS1 + 'channel')
        header = {'title': _text(channel, RSS1 + 'title') if channel is not None else '',
                  'link': web_link(_text(channel, RSS1 + 'link')) if channel is not None else None}
        raw = [{'id': item.get('{http://www.w3.org/1999/02/22-rdf-syntax-ns#}about', ''), 'link': _text(item, RSS1 + 'link'),
                'title': _text(item, RSS1 + 'title'), 'author': _text(item, DC + 'creator'),
                'published': _text(item, DC + 'date'), 'body': _text(item, RSS1 + 'description', CONTENT + 'encoded')}
               for item in root.findall(RSS1 + 'item')]
        kind = 'rss1'
    else:
        raise ValueError('Not an RSS or Atom feed')
    header['title'] = plain(header['title'])
    entries, unidentified = [], 0
    links = Counter(item['link'].strip() for item in raw)
    for item in raw:
        identifier = identity_of(item['id'].strip(), item['link'].strip(), links, header)
        if not identifier:
            unidentified += 1  # Counted, never given a made-up identity.
            continue
        title, paper = plain(item['title']), plain(item.get('source') or '')
        if paper and title.endswith(' - ' + paper):  # a news search names the paper behind each headline
            title = title[:-len(' - ' + paper)].rstrip()
        text, truncated = clip(plain(item['body']))
        sender = plain(item['author'])
        sender = ('' if sender.strip('()').lower() in ('undefined', 'null', 'none') else sender) or paper or header['title'] or 'Unnamed feed'
        occurred = timestamp(item['published'])
        basis = {'sender': sender, 'text': (title + '\n' + text).strip() or title or identifier}
        if occurred:
            basis['occurred_at'] = occurred
        entries.append({'identifier': identity.canonical_identifier(identifier), 'url': web_link(item['link']),
                        'title': title, 'author': sender, 'published': occurred, 'text': text,
                        'text_truncated': truncated, 'basis': basis})
    return {'format': kind, 'feed': header, 'entries': entries, 'unidentified_entries': unidentified}


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            validate_public_https(newurl)
        except ValueError:
            raise ValueError('Feed redirected away from a public https URL; not followed') from None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read(opener, request):
    with opener.open(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read(MAX_BYTES + 1), getattr(response, 'url', None) or request.full_url


def download(url, opener=None):
    return locate(url, opener)[0]


def locate(url, opener=None):
    """The document at an address, and the address that answered after redirects."""
    validate_public_https(url)
    opener = opener or urllib.request.build_opener(_HttpsOnly(), urllib.request.HTTPSHandler(context=tls_context()))
    request = urllib.request.Request(url, headers={'User-Agent': USER_AGENT,
        'Accept': '*/*'})  # some sites answer 415 now and then to a list of feed types
    body, final = again(lambda: read(opener, request))
    require(len(body) <= MAX_BYTES, 'Feed document exceeds 5 MB; not read')
    return body, final


class _Links(HTMLParser):
    """The feeds a page names in <link rel="alternate">, and its <base>."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.base, self.found = None, []

    def handle_starttag(self, tag, attrs):
        fields = {k: (v or '').strip() for k, v in attrs}
        if tag == 'base' and self.base is None:
            self.base = fields.get('href')
        elif (tag == 'link' and 'alternate' in fields.get('rel', '').lower().split() and fields.get('href')
              and fields.get('type', '').lower().partition(';')[0].strip() in FEED_TYPES):
            self.found.append((fields['href'], fields.get('title', '')))


FEED_TYPES = {'application/rss+xml', 'application/atom+xml', 'application/rdf+xml'}
FEED_PATHS = ('feed', 'rss', 'feed.xml', 'atom.xml', 'rss.xml', 'index.xml')
MAX_NAMED = 5


def discover(url, opener=None):
    """The feed behind an address: the address itself, else a feed its page names, else one at a usual path.
    Returns the feed's address and its parsed document."""
    body, final = locate(url, opener)
    if any(mark in body[:4096].lower() for mark in (b'<rss', b'<feed', b'<rdf:rdf')) and not is_page(body):
        return url, parse(body)  # the address as given: a redirect may be temporary
    page = _Links()
    page.feed(body.decode('utf-8', 'replace'))
    base = urljoin(final, page.base or '')
    # The comments feed of a blog is named like its posts: it goes last.
    named = sorted(page.found, key=lambda link: 'comments' in (link[0] + ' ' + link[1]).lower())[:MAX_NAMED]
    folder = final.partition('?')[0].partition('#')[0].rstrip('/') + '/'
    usual = [urljoin(start, path) for start in dict.fromkeys((folder, urljoin(final, '/'))) for path in FEED_PATHS]
    for candidate in dict.fromkeys(web_link(link) for link in [urljoin(base, href) for href, _ in named] + usual):
        try:
            require(candidate, 'No public address')
            parsed = parse(locate(candidate, opener)[0])
        except (ValueError, OSError):
            continue
        if parsed['entries']:
            return candidate, parsed
    raise ValueError('No feed found on this page')


BACKLOG_SECONDS = 86400


def fetch_url(url, max_items, seen=(), window_hours=None, now=None, opener=None, read_before=True, backlog=False, waiting=()):
    """One bounded read of one feed: at most max_items unseen entries, in the order the feed lists them. A feed read
    before goes on from there: what it listed a day or more before its newest seen entry was passed over then, and
    is not brought back as new. Without dates, that is what stands below its last seen entry, if an earlier read
    left entries over (`backlog`). A stream read for the first time (`read_before` false) only leaves out the seen entries: another
    stream may have shown one of them. `waiting` names entries an earlier check read but the model never answered:
    they are not passed over. `listed` in the answer names the seen entries the feed still holds."""
    require(type(max_items) is int and max_items >= 0, 'max_items must be a nonnegative integer')
    parsed = parse(download(url, opener))
    had, keys, unseen, outside = set(seen), set(seen), [], 0
    today = now or datetime.now(timezone.utc).timestamp()
    window = today - window_hours * 3600 if window_hours else None
    moments = [datetime.fromisoformat(e['published']).timestamp() if e['published'] else None for e in parsed['entries']]
    known = [n for n, e in enumerate(parsed['entries']) if read_before and identity.count_key(e['identifier']) in keys]
    # An entry dated ahead (an event, a typo) says nothing about how far the feed was read.
    read = [moments[n] for n in known if moments[n] and moments[n] <= today]
    below = known[-1] if known and backlog else None
    since = max(read) - BACKLOG_SECONDS if read else None
    for place, item in enumerate(parsed['entries']):  # a feed that lists one entry twice still counts it once
        key, moment = identity.count_key(item['identifier']), moments[place]
        passed = moment < since if moment and since else not moment and below is not None and place > below
        if (window and moment and moment < window) or (passed and key not in waiting):
            outside += 1
            continue
        if key not in keys:
            keys.add(key)
            unseen.append(dict(item, source_title=parsed['feed']['title']))
    listed = [key for key in dict.fromkeys(identity.count_key(e['identifier']) for e in parsed['entries']) if key in had]
    return {'entries': unseen[:max_items], 'charged_micro': 0, 'listed': listed,
            'coverage': {'calls': 1, 'identified': len(parsed['entries']), 'outside_window': outside,
                         'unidentified': parsed['unidentified_entries'], 'more_available': len(unseen) > max_items}}
