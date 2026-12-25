"""How a feed in a claude.ai page is saved, so that several devices can share it. No plugin and no browser in here:
the page (host.py) and the computer (scripts/page_check.py) read the same documents with the same code.

The database has no transactions: the last write of a document wins, and a device can be suspended between any two
writes. So nothing is ever overwritten. A file's text is stored in parts under an id of their own, and a save is one
more document, written last, which names the parts of every file and the saves it was made `after`. Saves that do not
know each other are both true: `read` merges them, the same way on every device. "Start over" begins a new generation;
saves of an older one no longer count.
"""
import json
import re
import secrets
import time

PART = 60000  # characters of one document; claude.ai allows 256 KiB
DAY = 86400  # how long what was replaced stays, for a device that saved without knowing
RULES = re.compile(r'/\.config/attention-diet/(contracts|views|runs|history)/')  # one change of the rules touches several of these
DIGITS = '0123456789abcdefghijklmnopqrstuvwxyz'


def new_id(now=None):
    n, out = int((time.time() if now is None else now) * 1000), ''
    while n:
        n, digit = divmod(n, 36)
        out = DIGITS[digit] + out
    return f'{out}-{secrets.token_hex(4)}'


def born(ident):
    return int(ident.split('-')[0], 36) / 1000


def part_id(path, v, i):
    name = re.sub(r'[^A-Za-z0-9_\-.~:@+]', '+', re.sub(r'^/home/reader/\.', '', path).replace('/', ':'))
    return f'{name}@{v}@{i}' if v else f'{name}@{i}'


def doc_id(row):
    return f'save@{row["id"]}' if row.get('kind') == 'save' else part_id(row['path'], row.get('v', ''), row['i'])


# ---- two versions of the files
def lines_of_both(first, second):
    """Lines are only ever added, so the lines of both count, each once."""
    there = first.splitlines()
    known = set(there)
    return ''.join(line + '\n' for line in there + [line for line in second.splitlines() if line not in known])


def keys_of_both(was, first, second):
    try:
        old, one, two = json.loads(was or '{}'), json.loads(first), json.loads(second)
    except ValueError:
        return first
    if not all(isinstance(side, dict) for side in (old, one, two)):
        return first
    out = {k: v for k, v in one.items() if k not in old or k in two}
    out.update({k: v for k, v in two.items() if k not in old or old[k] != v})
    return json.dumps(out, ensure_ascii=False, indent=2) + '\n'


def merge(was, first, second):
    """What two versions made of `was`. Two changes of the rules cannot be mixed, so those of `first` stay as a whole."""
    changed = [p for p in sorted({*was, *second}) if second.get(p) != was.get(p) and second.get(p) != first.get(p)]
    both = [p for p in changed if first.get(p) != was.get(p)]
    lost = any(RULES.search(p) for p in both)
    out = dict(first)
    for path in changed:
        if RULES.search(path) and lost:
            continue
        if path not in both or first.get(path) is None:
            out[path] = second.get(path)
        elif second.get(path) is not None:
            if path.endswith('.jsonl'):
                out[path] = lines_of_both(first[path], second[path])
            elif path.endswith('.json') and not path.endswith('/state.json'):
                out[path] = keys_of_both(was.get(path), first[path], second[path])
    return {p: text for p, text in out.items() if text is not None}


# ---- the documents
class Shelf:
    """The documents this device has read or written, and the feed they hold."""

    def __init__(self):
        self.docs, self.gen, self.heads, self.files = {}, 0, [], {}
        self.whole, self.open, self.known, self.done = {}, {}, {}, {}

    def saves(self):
        return {row['id']: row for row in self.docs.values() if row.get('kind') == 'save'}

    def text(self, path, entry):
        parts = [self.docs.get(part_id(path, entry['v'], i)) for i in range(entry['count'])]
        return None if None in parts else ''.join(p['text'] for p in parts)

    def before(self, ident, saves):
        """Every save that `ident` was made after."""
        if ident in self.known:
            return self.known[ident]
        out, left = set(), [ident]
        while left:
            for parent in (saves.get(left.pop()) or {'after': ()})['after']:
                if parent not in out:
                    out.add(parent)
                    left.append(parent)
        self.known[ident] = out
        return out

    def newest(self, idents, saves):
        """Those of `idents` that none of the others was made after, oldest first."""
        known = set().union(*(self.before(i, saves) for i in idents))
        return sorted(set(idents) - known)

    def joined(self, idents, saves):
        """The files of several saves as one. Where they part, what they have in common is the base, itself joined."""
        if not idents:
            return {}
        if tuple(idents) in self.done:
            return self.done[tuple(idents)]
        files, seen = self.whole[idents[0]], {idents[0]} | self.before(idents[0], saves)
        for ident in idents[1:]:
            here = {ident} | self.before(ident, saves)
            base = self.joined(self.newest([i for i in here & seen if i in self.whole], saves), saves)
            files = merge(base, files, self.whole[ident])
            seen |= here
        self.done[tuple(idents)] = files
        return files

    def load(self, rows):
        """Take these documents as all there are."""
        self.docs = {doc_id(row): row for row in rows if row.get('kind') == 'save' or 'path' in row and 'text' in row}
        saves, self.known, self.done, self.open = self.saves(), {}, {}, {}
        first = {row['path']: {'v': '', 'count': row['count']} for row in self.docs.values() if row.get('i') == 0 and not row.get('v')}
        if first:  # a feed from before there were saves
            saves[''] = {'id': '', 'gen': 0, 'after': [], 'files': first}
        self.gen = max((s['gen'] for s in saves.values()), default=0)
        saves = {i: s for i, s in saves.items() if s['gen'] == self.gen}
        self.whole = {}
        for ident, save in saves.items():
            files = {path: self.text(path, entry) for path, entry in save['files'].items()}
            if None not in files.values():
                self.whole[ident] = files
        if saves and not self.whole:
            raise ValueError('Your saved feed is not complete. Reload the page to try again, or start over.')
        self.heads = self.newest(list(self.whole), saves)
        self.files = self.joined(self.heads, saves)

    def named(self, idents):
        saves = self.saves()
        return {part_id(path, e['v'], i) for ident in idents if ident in saves for path, e in saves[ident]['files'].items() for i in range(e['count'])}

    def save(self, files, now=None, over=False):
        """The documents that save `files`, in the order to write them, or none if nothing changed. `written` follows."""
        if files == self.files and not over:
            return []
        for tried, rows in self.open.values():
            if tried == files and rows[-1]['gen'] == self.gen + over:
                return list(rows)  # it did not get through: the same documents again
        ident, saves, index, out = new_id(now), self.saves(), {}, []
        # Every earlier save is named, not only the last: those between may be gone by the time this is read.
        after = sorted({p for head in self.heads for p in {head} | self.before(head, saves) if p in saves or not p})
        entries = [saves[head]['files'] for head in self.heads if head in saves]
        if self.heads == ['']:
            entries = [{row['path']: {'v': '', 'count': row['count']} for row in self.docs.values() if row.get('i') == 0}]
        for path, text in files.items():
            there = next((e[path] for e in entries if path in e and self.text(path, e[path]) == text), None)
            if there:
                index[path] = there
                continue
            texts = [text[at:at + PART] for at in range(0, len(text), PART)] or ['']
            index[path] = {'v': ident, 'count': len(texts)}
            out += [{'path': path, 'v': ident, 'i': i, 'count': len(texts), 'text': part} for i, part in enumerate(texts)]
        out.append({'kind': 'save', 'id': ident, 'gen': self.gen + over, 'after': after, 'files': index})
        self.open = {ident: (dict(files), tuple(out))}
        return out

    def written(self, ident):
        """The documents of this save are all stored: it is the newest this device knows."""
        files, rows = self.open.pop(ident)
        self.docs.update({doc_id(row): row for row in rows})
        self.gen, self.heads, self.files = rows[-1]['gen'], [ident], files
        self.whole[ident] = files

    def garbage(self, now=None, all_old=False):
        """The ids of documents nothing needs. What was replaced stays a day; with `all_old`, only the newest saves stay."""
        now, saves = time.time() if now is None else now, self.saves()
        replaced = {}
        for ident, save in saves.items():
            for parent in save['after']:
                replaced[parent] = min(replaced.get(parent, now), born(ident))
        keep = {ident for ident, save in saves.items() if ident in self.heads or not all_old and
                now - (replaced.get(ident, now) if ident in self.whole and save['gen'] == self.gen else born(ident)) < DAY}
        named, oldest = self.named(keep), min(map(born, saves), default=now)
        out = [f'save@{ident}' for ident in saves if ident not in keep]
        for ident, row in self.docs.items():
            if saves and row.get('kind') != 'save' and ident not in named and (all_old or now - (born(row['v']) if row.get('v') else oldest) >= DAY):
                out.append(ident)
        return out
