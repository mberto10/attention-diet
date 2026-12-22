"""Checks an interface: reads its layout, then draws it in a browser with awkward feeds and tries its controls.

The browser part needs Playwright with Chromium. Without it the result says so, and `preview --stories` shows the
same feeds by hand. Fictional stories only; nothing of the reader's is read or written.
"""
from pathlib import Path
import re
import tempfile
import threading

import interfaces

# What a layout must not hold, and why. The page's own policy would block most of it, silently.
REFUSED = ((r'<script[^>]*\ssrc\s*=', 'loads a script. Write it in the layout: the page loads nothing from the network.'),
           (r'<link\b|@import', 'loads a stylesheet. Write the styles in the layout.'),
           (r'url\(\s*["\']?https?:', 'loads a picture or font from the network. Put the file beside the layout and name it url(./file.woff2).'),
           (r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\b', 'makes requests of its own. Use rate, settle, seen, refresh or bind.'),
           (r'\beval\(|new Function\(', 'runs text as code, which the page does not allow.'))


# Each sample is a function of the preview's data block. One with `opening` shows that on the first load.
TITLES = ('Why the night train came back', 'A map of every bench in the city', 'Two hundred years of rain, measured by hand', 'Concrete that heals',
          'The bridge that hums', 'How to read a tide table', 'What the archive forgot', 'Bees', 'A quieter fan, by listening to owls', 'The last lamplighter',
          'Rust, slowly', 'Notes from a week without search', 'Ink from soot', 'Glass is not a liquid', 'The museum of failed kitchens',
          'Learning to sharpen', 'An index of small islands')


def nothing(block):
    return dict(block, feed=[])


def arriving(block):
    """The page opens without its last two stories; Refresh brings them."""
    return dict(block, host=dict(block['host'], refresh=True))


arriving.opening = lambda block: dict(block, feed=block['feed'][:-2])


def many(block):
    """Sixty stories from six sources, and three requests."""
    ask = next(i for i in block['feed'] if i['needs_you'])
    stories = [i for i in block['feed'] if not i['needs_you']]
    sections = list(dict.fromkeys(s['section'] for s in stories)) + ['A sixth source']
    return dict(block, feed=[dict(ask, key=f'ask-{n}') for n in range(3)]
                + [dict(stories[n % len(stories)], key=f'story-{n}', title=TITLES[n % len(TITLES)], section=sections[n * 5 % 6 if n % 3 else 0])
                   for n in range(60)])


HARD = (
    {'title': 'A headline that goes on for much longer than anyone planned, because the author wanted to say everything '
              'at once and nobody asked them to stop before the second line', 'text': 'Long. ' * 45},
    {'title': 'Donaudampfschifffahrtselektrizitätenhauptbetriebswerkbauunterbeamtengesellschaft', 'text': 'One word, unbroken.'},
    {'title': 'No text, no link, no author', 'section': 'The International Journal of Unusually Long Source Names', 'text': '', 'url': None, 'author': None, 'published': None, 'reason': ''},
    {'title': 'A picture that never arrives', 'image': 'https://i.ytimg.com/vi/none/0.jpg', 'stars': 1234567, 'comments': 98765, 'section': 'arXiv'},
    {'title': 'Tags stay text: <b>bold</b> & "quotes"', 'text': '<script>alert(1)</script>'},
    {'title': 'ブラウザの中で動く小さな検索エンジン', 'text': 'محرك بحث صغير داخل المتصفح', 'section': 'ニュース'},
)


def hard(block):
    """Long, missing, broken and unusual values."""
    first = next(i for i in block['feed'] if not i['needs_you'])
    asks = [dict(i, title=HARD[0]['title'], url='https://example.com/thread') for i in block['feed'] if i['needs_you']]
    return dict(block, feed=asks + [dict(first, key=f'hard-{n}', **values) for n, values in enumerate(HARD)])


SAMPLES = {'none': nothing, 'many': many, 'hard': hard, 'new': arriving}
VIEWS = (('usual', 1280, 'light'), ('usual', 1280, 'dark'), ('usual', 390, 'light'), ('many', 1280, 'light'), ('many', 390, 'dark'),
         ('hard', 1280, 'light'), ('hard', 390, 'light'), ('none', 1280, 'light'))


# The contrast of the runtime's own line against the page's colour, below 3 to 1.
FAINT = '''() => {
  const light = colour => { const [r, g, b] = colour.match(/[\\d.]+/g).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
    return .2126 * r + .7152 * g + .0722 * b; };
  const [a, b] = [getComputedStyle(document.querySelector('[data-part=empty]')).color, getComputedStyle(document.body).backgroundColor].map(light).sort((x, y) => y - x);
  return (a + .05) / (b + .05) < 3;
}'''


# Scrolls whatever holds the most hidden content to its middle.
ALONG = '''() => {
  const hidden = n => [n.scrollHeight - n.clientHeight, n.scrollWidth - n.clientWidth];
  const free = n => n === document.scrollingElement || /auto|scroll/.test(getComputedStyle(n).overflow);
  const best = [document.scrollingElement, ...document.querySelectorAll('[data-part=page], [data-part=page] *')].filter(free)
    .sort((a, b) => Math.max(...hidden(b)) - Math.max(...hidden(a)))[0];
  const [down, side] = hidden(best);
  if (Math.max(down, side) < 40) return false;
  best.scrollTo({ top: down > side ? down / 2 : 0, left: side >= down ? side / 2 : 0, behavior: 'instant' });
  return true;
}'''


def read(text):
    """What is wrong with a layout before anything runs."""
    plain = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    if interfaces.whole(plain):
        return ['The layout is a whole page. Leave out <html> and $data: the runtime brings the page and the stories.']
    problems = ['The layout ' + why for pattern, why in REFUSED if re.search(pattern, plain, re.I)]
    if 'Attention.interface(' not in plain:
        problems.append('The layout never calls Attention.interface(draw).')
    return problems


def check(ident, shots=None):
    layout = interfaces.layout_of(ident)
    if not layout:
        raise ValueError(f'{ident} is a page of its own, not a layout: the plugin tests it')
    problems, notes = read(layout.read_text()), []
    interfaces.template_text(layout)  # names a font or picture that is missing
    result = {'interface': ident, 'problems': problems, 'notes': notes, 'pictures': []}
    if problems:
        return result
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        notes.append('Not drawn: Playwright is not installed here. Look yourself with start.py preview builder --interface '
                     f'{ident}, and again with --stories none, many, hard and new.')
        return result
    folder = Path(shots).expanduser() if shots else Path(tempfile.mkdtemp(prefix='attention-interface-'))
    folder.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch()
        except Error:
            notes.append('Not drawn: Playwright has no browser. Run playwright install chromium.')
            return result
        try:
            draw(browser, layout, folder, result)
        finally:
            browser.close()
    return result


def draw(browser, layout, folder, result):
    import feed_server
    import presets
    with presets.sandbox():
        presets.preview(presets.bundled()['builder'])
        presets.show_layout('builder-feed', layout)
        server = feed_server.make_server('builder', 'builder-feed')
        server.feed.preview = 'The Builder'
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()
        try:
            found = Drawn(browser, server, result)
            for name, width, mode in VIEWS:
                found.look(name, width, mode, folder)
            found.act('like', 'Rating')
            found.act('done', 'Done on a request')
            for width in (1280, 390):
                found.opened(width, folder)
            found.news(folder)
        finally:
            server.shutdown()
            server.server_close()


class Drawn:
    def __init__(self, browser, server, result):
        self.browser, self.server, self.result = browser, server, result
        self.url = f'http://127.0.0.1:{server.server_address[1]}/'

    def problem(self, text):
        if text not in self.result['problems']:
            self.result['problems'].append(text)

    def open(self, name, width, mode='light'):
        self.server.feed.sample = SAMPLES.get(name)
        page = self.browser.new_page(viewport={'width': width, 'height': 800}, color_scheme=mode, reduced_motion='reduce')
        page.set_default_timeout(3000)
        page.route(lambda url: not url.startswith(self.url), lambda route: route.abort())  # the check stays on this machine
        where = f'{name} stories, {width} px'
        page.on('pageerror', lambda error: self.problem(f'{where}: {error}'))
        page.on('console', lambda line: self.problem(f'{where}: {line.text}') if 'Content Security Policy' in line.text else None)
        page.goto(self.url)
        for ok in page.locator('[data-part="notices"] button').all():  # the preview's own notice is not part of the look
            ok.click()
        return page

    def look(self, name, width, mode, folder):
        page = self.open(name, width, mode)
        where = f'{name} stories, {width} px'
        broken = page.locator('[data-part="broken"]')
        if broken.count():
            self.problem(f'{where}: {broken.first.inner_text()}')
        wide = page.evaluate('document.documentElement.scrollWidth')
        if wide > width:
            self.problem(f'{where}: the page is {wide} px wide, so it scrolls sideways')
        if name == 'none' and page.locator('[data-part="empty"]').count() and page.evaluate(FAINT):
            self.problem(f'{where}: "You’re all caught up" can hardly be read on this background. Give [data-part=empty] a colour, '
                         'or draw it yourself with {empty: true}')
        if name == 'usual' and width == 1280 and mode == 'light':
            text = page.evaluate('document.querySelector("[data-part=page]").textContent')
            gone = [i['title'] for i in self.server.feed.data()['feed'] if i['title'].rstrip('.…') not in text]
            if gone:
                self.result['notes'].append('Not on the page when it opens. Make sure a reader can reach: ' + '; '.join(gone))
        page.wait_for_timeout(250)
        self.picture(page, folder, f'{name}-{width}-{mode}')
        if name == 'many':  # further along, whether the page scrolls or something in it, down or sideways
            if page.evaluate(ALONG):
                page.wait_for_timeout(300)
                self.picture(page, folder, f'{name}-{width}-{mode}-further')
        page.close()

    def picture(self, page, folder, name):
        path = folder / f'{name}.png'
        page.screenshot(path=str(path))
        self.result['pictures'].append(str(path))

    def opened(self, width, folder):
        """The state a story is read in."""
        page = self.open('hard', width)
        opener = page.locator('[data-open]')
        if opener.count():
            opener.nth(min(1, opener.count() - 1)).click()
            page.wait_for_timeout(500)
            self.picture(page, folder, f'opened-{width}')
        page.close()

    def news(self, folder):
        """Refresh, then the new stories: the layout is drawn a second time."""
        page = self.open('new', 1280)
        try:
            page.locator('[data-part="refresh"]').click()
            page.locator('[data-part="new"]').click()
            page.wait_for_timeout(300)
            if page.locator('[data-part="broken"]').count():
                self.problem('new stories: ' + page.locator('[data-part="broken"]').inner_text())
            self.picture(page, folder, 'new-1280')
        except Exception:  # noqa: BLE001  a button that is covered, hidden or gone
            self.problem('Refresh and "2 new" could not be clicked. Leave the runtime\'s corner free, or place Attention.tools yourself')
        page.close()

    def act(self, action, said):
        """Find the control as a reader would: on the page, or after opening a story; then see that it is saved."""
        hook = f'[data-feedback="{action}"], button[data-state="{action}"]'
        page = self.open('usual', 1280)
        for n in range(-1, min(8, page.locator('[data-open]').count())):
            if n >= 0:
                page.reload()
                page.locator('[data-open]').nth(n).click()
                page.wait_for_timeout(100)
            shown = page.locator(hook).locator('visible=true')
            if shown.count():
                shown.first.click()
                try:
                    page.locator(f'[aria-pressed="true"]:is({hook})').first.wait_for(state='attached')
                except Exception:  # noqa: BLE001  the page never showed it as saved
                    self.problem(f'{said}: the click was not saved or not shown as saved')
                page.close()
                return
        page.close()
        self.problem(f'{said}: no control found. Bind an element to "{action}", and mark what opens a story with data-open.')
