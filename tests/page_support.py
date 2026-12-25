"""For the tests of the claude.ai page. As a module: a stand-in for Claude. As a script: page/host.py in a process of its
own, since it changes the plugin's modules for good; one call per line, `[name, args]` in and the result out."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
NOW = 1_800_000_000
DRAFT = {'name': 'Rust and bread', 'interests': [{'id': 'rust', 'focus': 'Rust compiler work'}, {'focus': 'Sourdough baking'}],
         'exclude': ['Shop offers'], 'threshold': 0.6,
         'streams': [{'id': 'web', 'label': 'From the web', 'intent': 'rust compiler reports', 'window_days': 7, 'max': 12},
                     {'id': 'blog', 'label': 'A blog', 'url': ['https://blog.example.com/feed.xml'], 'window_days': 7, 'max': 12}]}


def judged(prompt, fits=('rust', 'bread')):
    """Claude's numbers for one call: a story fits a question when both name the same word. No two report one event."""
    def number(name, item, question):
        if re.fullmatch(r'[st]\d+', name):
            return 0.05
        low = question.lower()
        about = any(word in low.replace('sourdough', 'bread') and word in json.dumps(item).lower() for word in fits)
        return 0.9 if about and 'shop offers' not in low else 0.05
    asked = r'^(\w+): (.*) Answer with'
    if '\nItems\n' in prompt:
        questions = re.findall(asked, prompt.split('\nItems\n')[0], re.M)
        lines = prompt.split('\nItems\n')[1].split('\n\nReply')[0].splitlines()
        blocks = [(json.loads(line), questions) for line in lines]
    else:
        parts = re.split(r'^(?=Item \{)', prompt.split('\n\nReply with')[0], flags=re.M)[1:]
        blocks = [(json.loads(part.splitlines()[0][5:]), re.findall(asked, part, re.M)) for part in parts]
    return [{'n': item['n'], **{name: number(name, item, question) for name, question in questions}} for item, questions in blocks]


def feed_xml(*titles, now=NOW):
    from email.utils import formatdate
    rows = ''.join(f'<item><title>{t}</title><link>https://blog.example.com/{re.sub("[^a-z0-9]+", "-", t.lower())}</link>'
                   f'<pubDate>{formatdate(now - 3600 * (n + 1), usegmt=True)}</pubDate><description>Words about {t}.</description></item>'
                   for n, t in enumerate(titles))
    return f'<rss version="2.0"><channel><title>A blog</title>{rows}</channel></rss>'.encode()


class Host:
    """page/host.py in another process, as the page has it or, with `computer`, as a computer has it."""

    def __init__(self, home, computer=False):
        env = {**os.environ, 'ATTENTION_PLUGIN': str(ROOT), 'ATTENTION_READER': str(home), 'PYTHONIOENCODING': 'utf-8'}
        for name in ('ATTENTION_DIET_HOME', 'ATTENTION_DIET_STATE', 'ATTENTION_COMPUTER'):
            env.pop(name, None)
        if computer:
            env['ATTENTION_COMPUTER'] = '1'
        self.process = subprocess.Popen([sys.executable, __file__], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env,
                                        text=True, encoding='utf-8')

    def close(self):
        self.process.stdin.close()
        self.process.wait(10)
        self.process.stdout.close()

    def __call__(self, name, *args):
        self.process.stdin.write(json.dumps([name, args]) + '\n')
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if not line:
            raise AssertionError(f'{name} ended the process')
        got = json.loads(line)
        if 'raised' in got:
            raise ValueError(got['raised'])
        return got['value']

    def step(self, name, args=None, now=NOW):
        return json.loads(self('step', name, json.dumps(args or {}), now, '2027-01-15'))

    def run(self, name, args=None, now=NOW, search=()):
        """A step until it needs nothing more, as page/app.js runs it; `search` is what Claude finds."""
        for _ in range(8):
            got = self.step(name, args, now)
            if 'error' in got:
                raise ValueError(got['error'])
            if 'done' in got:
                return got['done']
            for job in got['need']['search']:
                self.step('found', {'key': job['list'], 'rows': list(search), 'most': job['most']}, now)
            for job in got['need']['judge']:
                self.step('answered', {'jobs': job['jobs'], 'rows': judged(job['prompt'])}, now)
        raise AssertionError(f'{name} did not finish')


def main():
    sys.path.insert(0, str(ROOT / 'page'))
    import host
    import feed

    def serve(titles, now=NOW):
        feed.download = lambda url, opener=None: feed_xml(*titles, now=now)
    calls = {'serve': serve}
    for line in sys.stdin:
        name, args = json.loads(line)
        try:
            print(json.dumps({'value': (calls.get(name) or getattr(host, name))(*args)}), flush=True)
        except Exception as error:  # noqa: BLE001  told to the test
            print(json.dumps({'raised': f'{error}'}), flush=True)


if __name__ == '__main__':
    main()
