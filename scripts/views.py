#!/usr/bin/env python3
"""One renderer for every view: kept records in, one offline HTML page out.

A view (views/<id>.json) names an interface (interfaces.py) or a template, and its sections, each one list
as `contract.thread.list` (or `contract.thread.*`). Source text is always escaped; pages load
nothing from the network, and the needs-you filters work with CSS alone, so no script is needed.
The page shows state and controls only: alerts stay visible, nothing else is reported on it.
"""
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
from string import Template
from urllib.parse import urlsplit

import adapters
import interfaces

PLUGIN = Path(__file__).resolve().parents[1]
TEMPLATES = {'needs-you': PLUGIN / 'interfaces/needs-you/template.html',
             'front-page': PLUGIN / 'interfaces/front-page/template.html'}

VIDEO_HOSTS = ('youtube.com', 'youtu.be', 'vimeo.com', 'tiktok.com')
POST_HOSTS = ('x.com', 'twitter.com', 'bsky.app', 'threads.net', 'reddit.com', 'news.ycombinator.com', 'linkedin.com')


def kind(entry):
    """Video, post or article, from the entry's link; an entry without a link counts as an article."""
    host = (urlsplit(entry.get('url') or '').hostname or '').removeprefix('www.')
    if any(host == h or host.endswith('.' + h) for h in VIDEO_HOSTS):
        return 'video'
    if any(host == h or host.endswith('.' + h) for h in POST_HOSTS):
        return 'post'
    return 'article'


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-') or 'other'


def entries_of(data):
    """Every entry with its section name attached, in selection order."""
    return [dict(entry, section=section['name']) for section in data['sections'] for entry in section['entries']]


def link(entry, text, cls=''):
    attr = f' class="{cls}"' if cls else ''
    if entry.get('url'):
        return f'<a{attr} href="{escape(entry["url"], quote=True)}">{escape(text)}</a>'
    return f'<span{attr}>{escape(text)}</span>'


def summary(entry):
    """The summary, unless it only repeats the title."""
    text, title = entry.get('summary') or '', entry['title'].rstrip('…').strip()
    return '' if not text or text.startswith(title) else f'<p class="sum">{escape(text)}</p>'


REASONS = ('<input type="checkbox" id="why" class="toggle">'
           '<label for="why" class="why-toggle">Reasons</label>')


def held_back(data):
    rows = data.get('held_back') or []
    if not rows:
        return ''
    items = ''.join(f'<li><span>{escape(r["reason"])}</span><b>{int(r["count"])}</b></li>' for r in rows)
    return f'<details class="held"><summary>Held back</summary><ul>{items}</ul></details>'


def kicker(entry, sections, sources):
    """Section and source, each only when the page holds more than one."""
    parts = ([entry['section']] if len(sections) > 1 else []) + ([entry['source']] if len(sources) > 1 else [])
    return ' · '.join(parts)


def needs_you(data):
    entries = entries_of(data)
    sections = list(dict.fromkeys(e['section'] for e in entries))
    sources = list(dict.fromkeys(e['source'] for e in entries))
    filters = [('all', 'All')]
    filters += [('s-' + slug(s), s) for s in sections if len(sections) > 1]
    filters += [('o-' + slug(s), s) for s in sources if len(sources) > 1]
    radios = ''.join(f'<input type="radio" name="f" id="f-{key}"{" checked" if key == "all" else ""}>' for key, _ in filters)
    chips = ''.join(f'<label for="f-{key}">{escape(name)}</label>' for key, name in filters) if len(filters) > 1 else ''
    rules = ''.join(f'#f-{key}:checked~.list article:not(.{key}){{display:none}}'
                    f'#f-{key}:checked~.chips label[for=f-{key}]{{background:var(--accent);color:var(--on-accent);border-color:var(--accent)}}'
                    for key, _ in filters if key != 'all')
    rules += '#f-all:checked~.chips label[for=f-all]{background:var(--accent);color:var(--on-accent);border-color:var(--accent)}'
    cards = []
    for n, e in enumerate(entries):
        classes = f's-{slug(e["section"])} o-{slug(e["source"])}'
        caveats = ''.join(f'<p class="caveat">{escape(c)}</p>' for c in e.get('caveats', []))
        tag = kicker(e, sections, sources)
        cards.append(f'<article class="{classes}" style="animation-delay:{n * 0.05:.2f}s">'
                     + (f'<p class="src">{escape(tag)}</p>' if tag else '') +
                     f'{link(e, e["title"], "title")}'
                     f'{summary(e)}<p class="why">{escape(e["why"])}</p>{caveats}</article>')
    empty = '<p class="empty">Nothing new worth your time.</p>' if not entries else ''
    return (f'<style>{rules}</style>{REASONS if entries else ""}{radios}<div class="chips" role="group" aria-label="Filter">{chips}</div>'
            f'<div class="list">{"".join(cards)}{empty}</div>{held_back(data)}')


def front_page(data):
    entries = entries_of(data)
    if not entries:
        return '<p class="empty">Nothing new worth your time.</p>' + held_back(data)

    sections = list(dict.fromkeys(e['section'] for e in entries))
    sources = list(dict.fromkeys(e['source'] for e in entries))

    def story(e, cls):
        caveats = ''.join(f'<p class="caveat">{escape(c)}</p>' for c in e.get('caveats', []))
        tag = kicker(e, sections, sources)
        return (f'<article class="{cls} {kind(e)}">' + (f'<p class="kicker">{escape(tag)}</p>' if tag else '') +
                f'<h3>{link(e, e["title"])}</h3>{summary(e)}'
                f'<p class="why">{escape(e["why"])}</p>{caveats}</article>')

    lead, rest = entries[0], entries[1:]
    side, rest = rest[:2], rest[2:]
    parts = ['<section class="top">' + story(lead, 'lead') + '<div class="side">' + ''.join(story(e, 'second') for e in side) + '</div></section>']
    for name, label in (('video', 'Watch'), ('post', 'Posts'), ('article', 'Read')):
        group = [e for e in rest if kind(e) == name]
        if group:
            parts.append(f'<section class="row {name}"><h2>{label}</h2><div class="grid">' + ''.join(story(e, 'card') for e in group) + '</div></section>')
    return REASONS + ''.join(parts) + held_back(data)


FEEDBACK_HOOKS = ('data-key', 'data-run', 'data-feedback="like"', 'data-feedback="dislike"', 'data-feedback="comment"')
TARGET_HOOKS = {'html': ('data-feedback="export"',), 'artifact': ('claude.use("db")',)}


def section_of(view, record):
    """The label of the section that shows this record's list, or None."""
    contract_id, thread, name = record['list'].split('.')
    for section in view['sections']:
        c, t, n = section['from'].split('.')
        if (c, t) == (contract_id, thread) and n in (name, '*'):
            return section['label']
    return None


def headline(record, line_mode):
    """The agent's line, else the item's own title, else its first words."""
    if line_mode == 'agent' and record.get('line'):
        return record['line']
    text = record.get('title') or record.get('text') or record.get('url') or record['key']
    text = ' '.join(str(text).split())
    return text if len(text) <= 140 else text[:139].rstrip() + '…'


TEXT_CHARS = 280
IMAGE_HOSTS = ('opengraph.githubassets.com', 'cdn-thumbnails.huggingface.co', 'i.ytimg.com', 'i.redd.it', 'preview.redd.it')


def image_of(record):
    """A picture the page may load: https, and only from the hosts its Content-Security-Policy allows."""
    url = record.get('image')
    if not isinstance(url, str):
        return None
    parts = urlsplit(url)
    return url if parts.scheme == 'https' and parts.hostname in IMAGE_HOSTS and not parts.username else None


def after_headline(title, text):
    """The text past a headline it opens with and a separator. A sentence that only starts like the headline stays."""
    if not title or not text.startswith(title):
        return text
    rest = text[len(title):]
    if not rest:
        return ''
    cut = re.match(r'(?:\s*[—–|·:]|\s+-|\.)\s+', rest)
    return rest[cut.end():] if cut else text


def item(record, line_mode, run, n):
    scores = record.get('scores') or {}
    engagement = record.get('engagement') or {}
    text = ' '.join(str(record.get('text') or '').split())
    if len(text) > TEXT_CHARS:
        text = text[:TEXT_CHARS].rsplit(' ', 1)[0].rstrip(',;:') + '…'  # end on a whole word
    proof = record.get('proof')
    url = record.get('url') or (proof if isinstance(proof, str) and proof.startswith('https://') else None)  # a mail opens its thread
    return {'n': n, 'key': record['key'], 'list': record['list'], 'run': run, 'title': headline(record, line_mode),
            'url': url, 'why': record['reason'], 'reason': record['reason'],
            'source': record['list'].split('.')[1].title(), 'author': record.get('author'),
            'published': record.get('published'), 'caveats': record.get('caveats', []), 'summary': '',
            'text': text, 'original': record.get('title'),
            'score': scores.get('relevance'), 'tag': record.get('sorted') or scores.get('best_interest'),
            'likes': engagement.get('likes') or None, 'stars': engagement.get('stars') or None,
            'comments': engagement.get('comments') or None, 'image': image_of(record), 'service': record.get('service'),
            'look': adapters.look(record.get('service'))}


def page_data(view, records, held, run=None, borderline=()):
    """Sections in view order; inside a section by score or time; at most the view's max_items.
    Every item gets a page number n, the held-back items for labelling continue the numbering."""
    line_mode = (view.get('item') or {}).get('line', 'agent')
    by_label = {s['label']: [] for s in view['sections']}
    layouts = {s['label']: s.get('layout', 'list') for s in view['sections']}
    for r in records:
        label = section_of(view, r)
        if label is not None:
            by_label[label].append(r)
    order = view.get('order_in_section', 'score')
    budget = view.get('max_items', 40)
    sections, n = [], 0
    for label, rows in by_label.items():
        rows.sort(key=(lambda r: -(r.get('rank') or 0)) if order == 'score' else (lambda r: r.get('published') or ''),
                  reverse=order == 'time')
        rows = rows[:max(0, budget)]
        budget -= len(rows)
        if rows or view.get('empty_section') == 'show':
            entries = []
            for r in rows:
                n += 1
                entries.append(item(r, line_mode, run, n))
            sections.append({'name': label, 'entries': entries, 'layout': layouts.get(label, 'list')})
    held_items = []
    for r in borderline:
        n += 1
        held_items.append(item(r, 'text', run, n))
    return {'sections': sections, 'held_back': held, 'held_items': held_items}


def mark(entry):
    """What the right-hand side of a paper row shows: stars, upvotes, the score, else a pointer to the reason."""
    if entry.get('stars'):
        return f'{entry["stars"]:,}★'
    if entry.get('likes'):
        return f'{entry["likes"]:,}'
    return f'{entry["score"]:.2f}' if entry.get('score') is not None else 'why'


def short(text, limit):
    return text if len(text) <= limit else text[:limit].rsplit(' ', 1)[0].rstrip(',;:') + '…'


ICONS = {  # line icons drawn into the page, one per kind of source: no request, no tracking
    'gmail': '<path d="M3 6h18v12H3z"/><path d="m3 7 9 6 9-6"/>',
    'feed': '<path d="M4 5h13v14H6a2 2 0 0 1-2-2z"/><path d="M17 9h3v8a2 2 0 0 1-2 2"/><path d="M7 9h7M7 12h7M7 15h4"/>',
    'web': '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
    'github': '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M14 5l-4 14"/>',
    'huggingface': '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 12h7M9 15h7M9 18h4"/>',
    'arxiv': '<path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4M9 12h7M9 15h7M9 18h4"/>',
    'reddit': '<path d="M4 5h16v10H9l-5 4z"/><path d="M8 9h8M8 12h5"/>',
    'youtube': '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/>',
    'x': '<path d="m4 4 16 16M20 4 4 20"/>',
}


def icon(service):
    path = ICONS.get(service or '')
    return (f'<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">{path}</svg>' if path else '')


def paper_row(entry, layout, first, feedback):
    """One row of the morning paper, readable without scripts; the script only adds feedback."""
    key, run, lst = escape(entry['key'], quote=True), escape(entry['run'] or '', quote=True), escape(entry['list'], quote=True)
    url = entry.get('url') or ''
    title = escape(entry['title'])
    title = (f'<a class="title" href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{title}</a>'
             if url.startswith('https://') else f'<span class="title">{title}</span>')  # a new tab: Gmail and GitHub refuse frames
    text = entry.get('text') or ''
    show_text = text and text != entry['title'] and layout in ('lead', 'half')
    limit = 120 if layout == 'half' else (None if first else 220)  # every lead story has its teaser, the first in full
    body = f'<p class="text">{escape(short(text, limit) if limit else text)}</p>' if show_text else ''
    tag = f'<span class="tag">{escape((entry.get("tag") or entry["source"]).replace("-", " ").replace("_", " "))}</span>' if layout == 'box' else ''
    buttons = (f'<span class="fb"><button type="button" data-feedback="like" data-key="{key}" data-run="{run}" aria-label="Worth it">+</button>'
               f'<button type="button" data-feedback="dislike" data-key="{key}" data-run="{run}" aria-label="Not for me">&minus;</button></span>'
               if feedback else '')
    comment = (f'<input data-feedback="comment" data-key="{key}" data-run="{run}" placeholder="Why? (optional)" hidden>' if feedback else '')
    cls = 'row first' if layout == 'lead' and first else 'row'
    picture = ''
    if entry.get('image') and layout != 'box':
        wide = (entry.get('look') or {}).get('shows') == 'video'  # a video gets its frame at full width
        cls += ' wide' if wide else ' pic'
        picture = (f'<img class="{"frame" if wide else "thumb"}" src="{escape(entry["image"], quote=True)}" alt="" '
                   'loading="lazy" referrerpolicy="no-referrer">')
    return (f'<div class="{cls}" data-key="{key}" data-run="{run}" data-list="{lst}">{tag}{picture}<div>{title}{body}</div>'
            f'<div class="side"><button type="button" class="mark" title="{escape(entry["reason"], quote=True)}">{escape(mark(entry))}</button>'
            f'{buttons}</div><p class="why" hidden>{escape(entry["reason"])}</p>{comment}</div>')


def paper(data, feedback):
    """The morning paper's sections as HTML: box, lead, half (side by side in pairs) and list."""
    parts, pair = [], []

    def close_pair():
        if pair:
            parts.append('<div class="two">' + ''.join(pair) + '</div>')
            pair.clear()

    for s in data['sections']:
        if not s['entries']:
            continue
        layout = s.get('layout', 'list')
        rows = ''.join(paper_row(e, layout, i == 0, feedback) for i, e in enumerate(s['entries']))
        if layout == 'box':
            close_pair()
            parts.append(f'<section class="box"><div class="t">{icon(s["entries"][0].get("service"))}{escape(s["name"])}</div>{rows}</section>')
            continue
        mark_ = icon(s['entries'][0].get('service'))
        node = (f'<section class="sec {layout}"><div class="t"><b>{mark_}{escape(s["name"])}</b><span>{len(s["entries"])}</span></div>'
                f'{rows}</section>')
        if layout == 'half':
            pair.append(node)
            if len(pair) == 2:
                close_pair()
        else:
            close_pair()
            parts.append(node)
    close_pair()
    if not parts:
        parts.append('<p class="empty">Nothing new worth your time.</p>')
    if feedback and data['held_items']:
        rows = ''.join(paper_row(e, 'list', False, feedback) for e in data['held_items'])
        parts.append('<section class="sec held"><div class="t">Just below the cut</div>'
                     f'<p class="hint">Would you have wanted any of these?</p>{rows}</section>')
    return ''.join(parts)


def notices_html(notices):
    return ''.join(f'<p class="alert">{escape(n)}</p>' for n in notices)


def template_path(view):
    view = interfaces.wired(view)
    if view['template'] != 'custom':
        return TEMPLATES[view['template']]
    if view['template_path'].startswith('plugin:'):  # a template the plugin ships, such as plugin:feedback-html
        return PLUGIN / 'interfaces' / view['template_path'][len('plugin:'):] / 'template.html'
    if view['template_path'].startswith('own:'):  # an interface of your own
        return interfaces.folder(view['template_path'][len('own:'):]) / 'layout.html'
    path = Path(view['template_path']).expanduser()
    if not path.is_absolute():
        from common import home  # noqa: E402  (a sibling module; only needed for custom templates)
        path = home() / 'views' / path
    return path


def check_template(view, text=None):
    """A custom template must place the data block; with feedback, the hooks that tie a label to its trace."""
    view = interfaces.wired(view)
    text = interfaces.template_text(template_path(view)) if text is None else text
    missing = [] if view['template'] != 'custom' or '$data' in text else ['$data']
    if view.get('target') == 'server':  # the feed: one ranked list, labels saved by the server that serves it
        missing += [] if 'data.feed' in text else ['data.feed']
    elif (view.get('feedback') or {}).get('enabled'):
        require_custom = view['template'] == 'custom'
        if not require_custom:
            missing.append('feedback needs a custom template')
        own_rows = '$paper' in text or '$edition' in text or 'data.feed' in text  # rows rendered here, or by a feed template
        rows_hooks = () if own_rows else FEEDBACK_HOOKS
        missing += [hook for hook in rows_hooks + TARGET_HOOKS[view.get('target', 'html')] if hook not in text]
    if '<script src' in text.replace(' ', '').replace('<scriptsrc', '<script src'):
        missing.append('no external scripts')
    return missing


ITEM_KEYS = ('n', 'key', 'list', 'run', 'title', 'url', 'reason', 'source', 'author', 'published', 'text', 'score', 'tag',
             'likes', 'stars', 'comments', 'image', 'service')


FEED_KEYS = ITEM_KEYS + ('original', 'excerpt', 'section', 'needs_you', 'state', 'found', 'labels', 'label', 'comment')


def safe_json(block):
    return json.dumps(block, ensure_ascii=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')


def page_block(view, data, notices, now, run):
    feedback = (view.get('feedback') or {}).get('enabled', False)
    block = {'schema': 'attention-page/1', 'view': {'id': view['id'], 'title': view.get('title'),
                                                    'target': view.get('target', 'html'), 'feedback': feedback},
             'run': run, 'generated': now.isoformat(timespec='seconds'),
             'sections': [{'label': s['name'], 'layout': s.get('layout', 'list'),
                           'items': [{k: e[k] for k in ITEM_KEYS} for e in s['entries']]} for s in data['sections']],
             'held_back': [{k: e[k] for k in ITEM_KEYS} for e in data['held_items']],
             'held_counts': data['held_back'], 'notices': list(notices)}
    return block


def plainly(reason, subjects=None):
    """A keep rule's reason as a sentence for the reader: the subject as they named it, without the score.
    `subjects` gives the words of each interest; its id is cut to a few of them."""
    said = re.sub(r'\s*\(\d(?:\.\d+)?\)', '', reason or '')
    fits = re.match(r'(?:Matches|In the (?:best \d+|top \d+%)( by upvotes)? of this stream:) ([a-z0-9_-]+)(?=$|[,\s])(.*)', said, re.S)
    if not fits:
        return said
    best = ', and among the best its source had' + (' by upvotes' if fits[1] else '') if said.startswith('In the') else ''
    return f'It is about “{(subjects or {}).get(fits[2]) or re.sub("[-_]", " ", fits[2])}”, which you asked for{best}{fits[3]}'


def feed_block(view, feed, marks, host, now, looked=None, subjects=None):
    """The data block of a feed view: `feed` is ranking.order's result, `marks` the latest label per
    (list, key), `host` what the page's host can do. `feed` holds the pinned items, then the ranked
    ones; `sections` holds the same items grouped by section, for templates that read sections. What was
    found after `looked`, the reader's last look, is `fresh` and comes first."""
    items = []
    def new(record):
        return looked is not None and record['first_found'] > looked
    for n, record in enumerate(feed['pinned'] + sorted(feed['ranked'], key=lambda r: not new(r)), 1):
        entry = item(record, 'text', record['run'], n)  # headline and excerpt are the source's own, never the agent's line
        if not (entry['url'] or '').startswith('https://'):
            entry['url'] = None
        mark = marks.get((record['list'], record['key'])) or {}
        found = datetime.fromtimestamp(record['first_found'], timezone.utc).isoformat(timespec='seconds')
        excerpt = None  # the start of the story's own text, past the headline when it opens with it
        body = after_headline(' '.join(str(record.get('title') or '').split()), entry['text'])
        repeats = body.startswith(entry['title'].rstrip('…')) and len(body) - len(entry['title']) < 40
        if body and not repeats:
            excerpt = body if len(body) <= 160 else body[:160].rsplit(' ', 1)[0] + '…'
        entry.update(excerpt=excerpt, section=record['section'], needs_you=record['needs_you'], state='new', found=found,
                     labels=not record.get('watch'), label=mark.get('label'), comment=mark.get('comment'))
        out_item = {k: entry[k] for k in FEED_KEYS}
        out_item['reason'] = plainly(entry['reason'], (subjects or {}).get((record['list'].split('.')[0], record.get('classifier'))))
        if new(record) and not record['needs_you']:
            out_item['fresh'] = True
        if record.get('why_factors'):
            out_item['why_factors'] = list(record['why_factors'])
        if record.get('alternatives'):
            out_item['alternatives'] = [
                {
                    **{k: alt.get(k) for k in ('title', 'section', 'author', 'published', 'update')},
                    **({'fresh': True} if looked is not None and (alt.get('first_found') or 0) > looked else {}),
                    'url': alt.get('url') if isinstance(alt.get('url'), str) and alt.get('url', '').startswith('https://') else None,
                }
                for alt in record['alternatives']
            ]
        if record.get('updates'):
            out_item['updates'] = [
                {
                    **{k: upd.get(k) for k in ('title', 'published', 'section')},
                    'url': upd.get('url') if isinstance(upd.get('url'), str) and upd.get('url', '').startswith('https://') else None,
                }
                for upd in record['updates']
            ]
        items.append(out_item)
    sections = [{'label': s['label'], 'layout': s.get('layout', 'list'),
                 'items': [i for i in items if i['section'] == s['label']]} for s in view['sections']]
    return {'schema': 'attention-page/1',
            'view': {'id': view['id'], 'title': view.get('title'), 'target': view.get('target', 'html'), 'feedback': True},
            'run': None, 'generated': now.isoformat(timespec='seconds'), 'feed': items, 'host': host,
            'sections': [s for s in sections if s['items'] or view.get('empty_section') == 'show'],
            'held_back': [], 'held_counts': [], 'notices': []}


def feed_page(view, block, now):
    """A feed view's template with its data block filled in."""
    text = interfaces.template_text(template_path(view))
    missing = check_template(view, text)
    if missing:
        raise ValueError(f'Template of view {view["id"]} is missing: ' + ', '.join(missing))
    title = view.get('title') or view['id'].replace('-', ' ').replace('_', ' ').title()
    return Template(text).safe_substitute(title=escape(title), meta=escape(now.strftime('%A %d %B · %H:%M')),
                                          data=safe_json(block), **page_theme(view), **feed_appearance(view, local=True))


def shows_feed(view):
    """Whether the view uses the plugin's Feed page, which has the theme picker."""
    return interfaces.wired(view).get('template_path') == 'plugin:feed'


def shows_others(view):
    """Whether the page lists the other reports of a story's event. One that does not gets every story by itself."""
    path = interfaces.wired(view).get('template_path')
    return shows_feed(view) or bool(re.search(r'\balternatives\b|\balso\(', Path(template_path(view)).read_text()))


def takes_theme(view):
    ident = interfaces.name_of(view)
    if ident and not interfaces.entry_of(ident).get('themes', True):
        return False
    return shows_feed(view) or '$theme' in interfaces.template_text(template_path(view))


def page_theme(view):
    """What a page needs for the theme chosen for its view. Without a choice it keeps the interface's own look."""
    import themes  # noqa: E402  (a sibling module)
    choice = themes.chosen(view['id'])
    if not choice:
        return {'theme': '', 'scheme': ''}
    theme, mode = choice
    return {'theme': themes.page_style(theme), 'scheme': '' if mode == 'system' else f' data-theme="{mode}"'}


def feed_appearance(view, local=False):
    if not shows_feed(view):
        return {}
    import themes  # noqa: E402  (a sibling module)
    return {'appearance': safe_json(themes.library(local=local, view_id=view['id']))}


def build(view, records, held=(), notices=(), now=None, run=None, borderline=(), contracts=None):
    """The page and the numbered rows it shows, for labels by number."""
    view = interfaces.wired(view)
    now = now or datetime.now().astimezone()
    data = page_data(view, records, list(held), run, borderline)
    if view['template'] == 'custom':
        missing = check_template(view)
        if missing:
            raise ValueError(f'Template of view {view["id"]} is missing: ' + ', '.join(missing))
        content = needs_you(data)
    else:
        content = (front_page if view['template'] == 'front-page' else needs_you)(data)
        if (view.get('item') or {}).get('reasons') == 'hidden':
            content = content.replace(REASONS, '')
    title = view.get('title') or view['id'].replace('-', ' ').replace('_', ' ').title()
    text = interfaces.template_text(template_path(view))
    feedback = (view.get('feedback') or {}).get('enabled', False)
    look = page_theme(view)
    extra = {**look, **feed_appearance(view)}
    if '$edition' in text:  # the newspaper: rendered here, fonts inlined only when the template asks
        import newspaper  # noqa: E402  (a sibling module)
        extra = {**look, 'edition': newspaper.edition(data, feedback, now), 'edition_name': newspaper.edition_name(now),
                 'fonts': newspaper.fonts_css() if '$fonts' in text and not look['theme'] else ''}
    block = page_block(view, data, notices, now, run)
    if 'data.feed' in text:  # a feed template on a page of one run: that run's kept items in the feed's order
        import ranking  # noqa: E402  (a sibling module)
        host = {'labels': 'db' if view.get('target') == 'artifact' else None, 'states': False, 'refresh': False,
                'last_checked': now.isoformat(timespec='seconds')}
        ranked = feed_block(view, ranking.one_run(view, records, run, now.timestamp(), contracts), {}, host, now)
        block.update(feed=ranked['feed'], host=host)
    html = Template(text).safe_substitute(
        title=escape(title), meta=escape(now.strftime('%A %d %B · %H:%M')), overview='', content=content,
        notices=notices_html(notices), data=safe_json(block),
        paper=paper(data, (view.get('feedback') or {}).get('enabled', False)),
        dateline=escape(f'{now:%A} {now.day} {now:%B %Y}'), items=str(sum(len(s['entries']) for s in data['sections'])),
        held=str(sum(h['count'] for h in data['held_back'])), **extra)
    rows = [{'n': e['n'], 'key': e['key'], 'list': e['list'], 'run': run}
            for e in [e for s in data['sections'] for e in s['entries']] + data['held_items']]
    return {'html': html, 'page': rows}


def render(view, records, held=(), notices=(), now=None):
    """The full page for a view."""
    return build(view, records, held, notices, now)['html']
