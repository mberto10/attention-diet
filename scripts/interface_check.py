"""Checks an interface: reads its layout, then draws it in a browser with awkward feeds and tries its controls.

The browser part needs Playwright with Chromium. Without it the result says so, and `preview --stories` shows the
same feeds by hand. Fictional stories only; nothing of the reader's is read or written.
"""
from pathlib import Path
import re
import tempfile
import threading

from interface_samples import CONTRACTS, SAMPLES
import interfaces

# What a layout must not hold, and why. The page's own policy would block most of it, silently.
REFUSED = ((r'<script[^>]*\ssrc\s*=', 'loads a script. Write it in the layout: the page loads nothing from the network.'),
           (r'<link\b|@import', 'loads a stylesheet. Write the styles in the layout.'),
           (r'url\(\s*["\']?https?:', 'loads a picture or font from the network. Put the file beside the layout and name it url(./file.woff2).'),
           (r'\b(?:fetch|XMLHttpRequest|WebSocket|EventSource|sendBeacon)\b', 'makes requests of its own. Use rate, settle, seen, refresh or bind.'),
           (r'\beval\(|new Function\(', 'runs text as code, which the page does not allow.'))


# What is drawn: the usual stories, then every contract's feed wide and at phone width, then the awkward cases.
VIEWS = (('usual', 1280, 'light'), ('usual', 1280, 'dark'), ('usual', 390, 'light'),
         *((name, width, 'light' if width > 1000 else 'dark') for name in CONTRACTS for width in (1280, 390)),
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


# How a reader gets through it: stories and requests on the first screen, and how many screens there are.
EFFORT = '''() => {
  const seen = node => { const b = node.getBoundingClientRect(), w = Math.min(b.right, innerWidth) - Math.max(b.left, 0), h = Math.min(b.bottom, innerHeight) - Math.max(b.top, 0);
    return w > 0 && h > 0 && w * h >= b.width * b.height / 2; };
  const free = n => n === document.scrollingElement || /auto|scroll/.test(getComputedStyle(n).overflow);
  const screens = [document.scrollingElement, ...document.querySelectorAll('[data-part=page], [data-part=page] *')].filter(free)
    .map(n => Math.max(n.scrollHeight / Math.max(1, n.clientHeight), n.scrollWidth / Math.max(1, n.clientWidth)));
  return { first_screen: [...document.querySelectorAll('[data-part=story]')].filter(seen).length, screens: Math.round(Math.max(...screens) * 10) / 10 };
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
    text = layout.read_text()
    problems, notes = read(text), []
    if not re.search(r'\bfresh\b|["\']source["\']|\bstory\(', text):
        notes.append('Nothing marks a new story. Show item.fresh, for example as a small "New".')
    if not re.search(r'\breason\b|["\']why["\']', text):
        notes.append('Nothing says why a story is here: show item.reason, at least once it is open.')
    if not re.search(r'\balso\(|\balternatives\b', text):
        notes.append('The other reports of one event are not listed, so each comes as a story of its own. Put Attention.also(item) '
                     'where a story is open, and they fold under it.')
    interfaces.template_text(layout)  # names a font or picture that is missing
    result = {'interface': ident, 'problems': problems, 'notes': notes, 'effort': {}, 'pictures': []}
    if problems:
        return result
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        notes.append('Not drawn: Playwright is not installed here. Look yourself with start.py preview builder --interface '
                     f'{ident}, and again with --stories: ' + ', '.join(SAMPLES) + '.')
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
        page.mouse.move(-9, -9)  # a pointer left on a story would show it hovered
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
        if name in CONTRACTS:
            total = len(self.server.feed.data()['feed'])
            self.result['effort'][f'{name}, {width} px'] = {'items': total, **page.evaluate(EFFORT)}
            if page.evaluate(ALONG):  # further along, whether the page scrolls or something in it, down or sideways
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
                page.evaluate('() => { localStorage.clear(); sessionStorage.clear(); }')  # a layout may keep the reader's place
                page.reload()
                page.locator('[data-open]').nth(n).click()
                page.wait_for_timeout(100)
            shown = page.locator(hook).locator('visible=true')
            for _ in range(8):  # one story at a time: on to the next, as a request has no rating and a story no Done
                on = page.locator('[data-next]').locator('visible=true')
                if shown.count() or not on.count() or not on.first.is_enabled():
                    break
                on.first.click()
                page.wait_for_timeout(100)
            if shown.count():
                shown.first.click()
                try:
                    page.locator(f'[aria-pressed="true"]:is({hook})').first.wait_for(state='attached')
                except Exception:  # noqa: BLE001  the page never showed it as saved
                    self.problem(f'{said}: the click was not saved or not shown as saved')
                page.close()
                return
        page.close()
        self.problem(f'{said}: no control found. Bind an element to "{action}", and mark what opens a story with data-open and what goes on to the next with data-next.')
