#!/usr/bin/env python3
"""The newspaper edition (plugin:newspaper): a front page and sections, rendered in Python.

The page reads without scripts; the template's script only adds the reason toggle, like, dislike,
comment and export. Fonts are embedded (font-src data:), so the page still loads nothing but the
pictures its Content-Security-Policy allows.
"""
import base64
import re
from datetime import datetime, timezone
from html import escape
from pathlib import Path
from urllib.parse import urlsplit

FONTS = Path(__file__).resolve().parents[1] / 'interfaces' / 'newspaper' / 'fonts'
FONT_FACES = (('Newsreader', 'normal', 'newsreader-roman.woff2'), ('Newsreader', 'italic', 'newsreader-italic.woff2'),
              ('Attention Sans', 'normal', 'attention-sans.woff2'))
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


def shows(entry):
    """What the item's source says it is (its adapter's `display`): repository, paper, video, mail, discussion."""
    return (entry.get('look') or {}).get('shows')


def publication(entry):
    """Where an item comes from, as a reader would name it."""
    look, kind, list_name = entry.get('look') or {}, shows(entry), entry['list'].split('.')[-1]
    if kind == 'repository':
        return look.get('name') or words(list_name)
    if kind == 'discussion':  # the community, where the link names one
        path = urlsplit(entry.get('url') or '').path.split('/')
        return f'r/{path[2]}' if len(path) > 2 and path[1] == 'r' else look.get('name') or words(list_name)
    if kind == 'paper':
        return person(entry.get('author')) or 'Papers'
    if kind in ('video', 'mail'):
        return person(entry.get('author'))
    return words(list_name)


def byline_author(entry):
    """The person behind an item, when the publication does not already name them."""
    if shows(entry) in ('paper', 'video', 'mail'):
        return ''
    if shows(entry) == 'repository':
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
        return f'{entry["likes"]:,} {(entry.get("look") or {}).get("reach") or "likes"}'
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
    src = picture_src(entry) if picture else None
    if src:
        play = '<span class="play" aria-hidden="true"></span>' if picture == 'frame' else ''
        image = (f'<figure class="pic {picture}"><img src="{escape(src, quote=True)}" alt="" loading="lazy" '
                 f'referrerpolicy="no-referrer">{play}</figure>')
    has = f' has-{picture}' if image else ''
    return (f'<article class="story {kind}{has}" data-key="{key}" data-run="{run}" '
            f'data-list="{lst}">{image}<div class="body"><div class="kickrow"><p class="kicker"><span class="n">{entry["n"]}</span>'
            f'{escape(kicker)}</p><span class="tools">{tools}</span></div><h3 class="hed">{head}</h3>{dek}'
            f'<p class="byline">{" · ".join(by)}</p>'
            f'<p class="why" hidden>{escape(entry["reason"])}</p>{comment}</div></article>')


def anchor(name):
    return 's-' + ''.join(c if c.isalnum() else '-' for c in name.lower()).strip('-')


OWNER = re.compile(r'^https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/[^/]+/?$')


def picture_src(entry):
    """The picture an item can show: a video still, a paper's first page, a repository owner's avatar, a Reddit image.
    GitHub's preview cards repeat the text as an image, so a repository shows its owner instead."""
    kind, image = shows(entry), entry.get('image')
    if kind == 'repository':
        match = OWNER.match(entry.get('url') or '')
        return f'https://avatars.githubusercontent.com/{match.group(1)}?s=160' if match else None
    if kind in ('video', 'paper', 'discussion'):
        return image
    return None


def picture_for(entry, first=False):
    """How a picture sits in its story: frame (video), page or pagethumb (paper), avatar (repository), thumb."""
    if not picture_src(entry):
        return None
    return {'video': 'frame', 'repository': 'avatar', 'discussion': 'thumb',
            'paper': 'page' if first else 'pagethumb'}.get(shows(entry))


def is_screen(section):
    """A section of videos, each with its still: shown as a full-width band of pictures."""
    return all(shows(e) == 'video' and e.get('image') for e in section['entries'])


def section_html(section, now, feedback):
    layout, entries = section.get('layout', 'list'), section['entries']
    head = f'<h2 class="sechead"><span>{escape(section["name"])}</span></h2>'
    if is_screen(section):
        body = '<div class="reel">' + ''.join(story(e, 'screen', now, feedback, -1, 'frame') for e in entries) + '</div>'
        return f'<section class="sec screen" id="{anchor(section["name"])}">{head}{body}</section>'
    if layout == 'half':
        body = ''.join(story(e, 'half', now, feedback, 150, picture_for(e, i == 0)) for i, e in enumerate(entries))
    elif layout == 'lead':
        body = ''.join(story(e, 'second', now, feedback, 170) for e in entries)
        body = f'<div class="seconds">{body}</div>'
    else:
        body = '<div class="briefs">' + ''.join(story(e, 'brief', now, feedback, -1, picture_for(e)) for e in entries) + '</div>'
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
                     + story(top, 'lead', now, feedback, 0, picture_for(top, True))
                     + (f'<div class="seconds">{"".join(story(e, "second", now, feedback, 170) for e in seconds)}</div>'
                        if seconds else '') + '</div>')
    if rail:
        kind = 'box' if rail is box else 'brief'
        title = 'For your attention' if rail is box else rail['name']
        front.append(f'<aside class="rail {"attention" if rail is box else "inbrief"}" id="{anchor(rail["name"])}">'
                     f'<h2 class="sechead"><span>{escape(title)}</span></h2>'
                     + ''.join(story(e, kind, now, feedback, -1, picture_for(e)) for e in rail['entries']) + '</aside>')
    if front:
        parts.append(f'<div class="front{" solo" if len(front) == 1 else ""}">' + ''.join(front) + '</div>')

    screens = [s for s in rest if is_screen(s)]
    parts += [section_html(s, now, feedback) for s in screens]  # pictures high on the page
    rest = [s for s in rest if s not in screens]
    halves = [s for s in rest if s.get('layout') == 'half']
    lone = halves[-1] if len(halves) % 2 else None
    pair = []
    for s in rest:
        node = section_html(s, now, feedback)
        if s is lone:
            if pair:
                parts.append('<div class="pair">' + ''.join(pair) + '</div>')
                pair = []
            parts.append(f'<div class="pair solo">{node}</div>')
            continue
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
