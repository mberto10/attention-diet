#!/usr/bin/env python3
"""The newspaper edition (plugin:newspaper): a front page and sections, rendered in Python.

The page reads without scripts; the template's script only adds the reason toggle, like, dislike,
comment and export. Fonts are embedded (font-src data:), so the page still loads nothing but the
pictures its Content-Security-Policy allows.
"""
import base64
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

FONTS = Path(__file__).resolve().parents[1] / 'interfaces' / 'newspaper' / 'fonts'
FONT_FACES = (('Newsreader', 'normal', 'newsreader-roman.woff2'), ('Newsreader', 'italic', 'newsreader-italic.woff2'),
              ('Plex Sans', 'normal', 'plex-sans.woff2'))
UPPER = {'ai', 'llm', 'llms', 'mcp', 'api', 'ui', 'ux', 'gpu', 'tpu'}


def fonts_css():
    """@font-face rules with the fonts inlined; an empty string if the font files are missing."""
    rules = []
    for family, style, name in FONT_FACES:
        path = FONTS / name
        if path.is_file():
            data = base64.b64encode(path.read_bytes()).decode()
            rules.append(f'@font-face{{font-family:"{family}";font-style:{style};font-weight:200 800;font-display:swap;'
                         f'src:url(data:font/woff2;base64,{data}) format("woff2")}}')
    return ''.join(rules)


def words(text):
    """A tag or list name as words: generative_ai → Generative AI, the-information → The Information."""
    parts = str(text or '').replace('_', ' ').replace('-', ' ').split()
    return ' '.join(p.upper() if p.lower() in UPPER else p[:1].upper() + p[1:] for p in parts)


def person(author):
    """A sender without the address: 'James Clear <james@…>' → 'James Clear'."""
    name = str(author or '').split('<')[0].strip().strip('"')
    return name or str(author or '').strip('<>')


def publication(entry):
    """Where an item comes from, as a reader would name it."""
    service, list_name = entry.get('service'), entry['list'].split('.')[-1]
    if service == 'github':
        return 'GitHub'
    if service == 'reddit':
        path = urlsplit(entry.get('url') or '').path.split('/')
        return f'r/{path[2]}' if len(path) > 2 and path[1] == 'r' else 'Reddit'
    if service in ('huggingface', 'arxiv'):
        return person(entry.get('author')) or 'Papers'
    if service in ('youtube', 'gmail'):
        return person(entry.get('author'))
    return words(list_name)


def byline_author(entry):
    """The person behind an item, when the publication does not already name them."""
    if entry.get('service') in ('huggingface', 'arxiv', 'youtube', 'gmail'):
        return ''
    if entry.get('service') == 'github':
        return entry.get('original') or person(entry.get('author'))
    return person(entry.get('author'))


def when(published, now):
    """'3 h ago', 'Yesterday', '28 Nov'; a date without a time of day as a day."""
    try:
        moment = datetime.fromisoformat(str(published).replace('Z', '+00:00'))
    except ValueError:
        return ''
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    local = moment.astimezone(now.tzinfo)
    days = (now.date() - local.date()).days
    dated_only = moment.time() == datetime.min.time()
    if not dated_only and 0 <= (now - moment).total_seconds() < 86400:
        hours = int((now - moment).total_seconds() // 3600)
        return f'{hours} h ago' if hours else 'Just now'
    if days <= 0:
        return 'Today'
    if days == 1:
        return 'Yesterday'
    return f'{local.day} {local:%b}'


def reach(entry):
    if entry.get('stars'):
        return f'{entry["stars"]:,} stars'
    if entry.get('likes'):
        return f'{entry["likes"]:,} upvotes' if entry.get('service') in ('reddit', 'huggingface') else f'{entry["likes"]:,} likes'
    return ''


def short(text, limit):
    text = ' '.join(str(text or '').split())
    return text if not limit or len(text) <= limit else text[:limit].rsplit(' ', 1)[0].rstrip(',;:') + '…'


def story(entry, kind, now, feedback, dek_limit=-1, picture=None):
    """One story: kicker, headline, dek (none below 0, in full at 0), byline with reason toggle and feedback."""
    key, run, lst = (escape(entry[k] or '', quote=True) for k in ('key', 'run', 'list'))
    url = entry.get('url') or ''
    head = escape(entry['title'])
    head = (f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{head}</a>'
            if url.startswith('https://') else head)
    kicker = words(entry.get('tag') or entry.get('source'))
    text = entry.get('text') or ''
    dek = (f'<p class="dek">{escape(short(text, dek_limit))}</p>'
           if dek_limit >= 0 and text and text != entry['title'] else '')
    parts = [publication(entry), byline_author(entry), when(entry.get('published'), now), reach(entry)]
    seen, by = set(), []
    for p in parts:
        if p and p not in seen:
            seen.add(p)
            by.append(escape(p))
    tools = '<button type="button" class="why-toggle" aria-expanded="false">Why</button>'
    if feedback:
        tools += (f'<span class="fb"><button type="button" data-feedback="like" data-key="{key}" data-run="{run}" '
                  f'aria-label="Worth it" title="Worth it">+</button><button type="button" data-feedback="dislike" '
                  f'data-key="{key}" data-run="{run}" aria-label="Not for me" title="Not for me">&minus;</button></span>')
    comment = (f'<input data-feedback="comment" data-key="{key}" data-run="{run}" placeholder="Why? (optional)" hidden>'
               if feedback else '')
    image = ''
    if picture and entry.get('image'):
        image = (f'<img class="{picture}" src="{escape(entry["image"], quote=True)}" alt="" loading="lazy" '
                 'referrerpolicy="no-referrer">')
    has = f' has-{picture}' if image else ''
    return (f'<article class="story {kind}{has}" data-key="{key}" data-run="{run}" '
            f'data-list="{lst}">{image}<div class="body"><div class="kickrow"><p class="kicker"><span class="n">{entry["n"]}</span>'
            f'{escape(kicker)}</p><span class="tools">{tools}</span></div><h3 class="hed">{head}</h3>{dek}'
            f'<p class="byline">{" · ".join(by)}</p>'
            f'<p class="why" hidden>{escape(entry["reason"])}</p>{comment}</div></article>')


def anchor(name):
    return 's-' + ''.join(c if c.isalnum() else '-' for c in name.lower()).strip('-')


def picture_for(entry):
    """Only video frames earn their place: paper previews and GitHub's cards are text too small to read."""
    return 'frame' if entry.get('service') == 'youtube' else None


def section_html(section, now, feedback):
    layout, entries = section.get('layout', 'list'), section['entries']
    head = f'<h2 class="sechead"><span>{escape(section["name"])}</span></h2>'
    if layout == 'half':
        body = ''.join(story(e, 'half', now, feedback, 150, picture_for(e)) for e in entries)
    elif layout == 'lead':
        body = ''.join(story(e, 'second', now, feedback, 170) for e in entries)
        body = f'<div class="seconds">{body}</div>'
    else:
        body = '<div class="briefs">' + ''.join(story(e, 'brief', now, feedback) for e in entries) + '</div>'
    return f'<section class="sec {layout}" id="{anchor(section["name"])}">{head}{body}</section>'


def edition(data, feedback, now):
    """The whole edition below the masthead: index, front page, sections, below the cut."""
    sections = [s for s in data['sections'] if s['entries']]
    if not sections:
        return '<p class="empty">Nothing new worth your time.</p>'
    box = next((s for s in sections if s.get('layout') == 'box'), None)
    lead = next((s for s in sections if s.get('layout') == 'lead'), None)
    rail = box or next((s for s in sections if s.get('layout') == 'list'), None)
    index = ''.join(f'<a href="#{anchor(s["name"])}">{escape(s["name"])}</a>' for s in sections)
    parts = [f'<nav class="index" aria-label="Sections">{index}</nav>']

    front, rest = [], [s for s in sections if s is not lead and s is not rail]
    if lead:
        top, seconds = lead['entries'][0], lead['entries'][1:]
        front.append(f'<div class="main-col" id="{anchor(lead["name"])}"><h2 class="sechead"><span>{escape(lead["name"])}</span></h2>'
                     + story(top, 'lead', now, feedback, 0)
                     + (f'<div class="seconds">{"".join(story(e, "second", now, feedback, 170) for e in seconds)}</div>'
                        if seconds else '') + '</div>')
    if rail:
        kind = 'box' if rail is box else 'brief'
        title = 'For your attention' if rail is box else rail['name']
        front.append(f'<aside class="rail {"attention" if rail is box else "inbrief"}" id="{anchor(rail["name"])}">'
                     f'<h2 class="sechead"><span>{escape(title)}</span></h2>'
                     + ''.join(story(e, kind, now, feedback) for e in rail['entries']) + '</aside>')
    if front:
        parts.append(f'<div class="front{" solo" if len(front) == 1 else ""}">' + ''.join(front) + '</div>')

    pair = []
    for s in rest:
        node = section_html(s, now, feedback)
        if s.get('layout') == 'half':
            pair.append(node)
            if len(pair) == 2:
                parts.append('<div class="pair">' + ''.join(pair) + '</div>')
                pair = []
            continue
        if pair:
            parts.append('<div class="pair">' + ''.join(pair) + '</div>')
            pair = []
        parts.append(node)
    if pair:
        parts.append('<div class="pair">' + ''.join(pair) + '</div>')

    if feedback and data['held_items']:
        rows = ''.join(story(e, 'brief', now, feedback) for e in data['held_items'])
        parts.append('<section class="sec cut" id="s-below-the-cut"><h2 class="sechead"><span>Just below the cut</span></h2>'
                     f'<p class="hint">Would you have wanted any of these?</p><div class="briefs">{rows}</div></section>')
    return ''.join(parts)


def edition_name(now):
    return 'Morning edition' if now.hour < 12 else 'Afternoon edition' if now.hour < 18 else 'Evening edition'
