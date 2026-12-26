"""Saving a claude.ai page's feed: several devices, writes that arrive in any order, and saves cut short. No network."""
import json
import random
import sys
import unittest

from helpers import NOW, ROOT

sys.path.append(str(ROOT / 'page'))
import shelf  # noqa: E402

HOME = '/home/reader/'
RULES, OLD = HOME + '.config/attention-diet/contracts/mine.json', HOME + '.config/attention-diet/history/contracts/mine/{}.json'
STATE = HOME + '.local/state/attention-diet/'
LABELS, READ = STATE + 'mine/traces/labels.jsonl', STATE + 'feed/refreshed/mine.json'
START = {RULES: json.dumps({'revision': 0, 'changes': []}), LABELS: '', READ: '{}', STATE + 'big.txt': 'x' * 130000}


def stored(database):
    kept = shelf.Shelf()
    kept.load(list(database.values()))
    return kept


def old_format(files):
    rows = [{'path': path, 'i': i, 'count': max(1, -(-len(text) // shelf.PART)), 'text': text[i * shelf.PART:(i + 1) * shelf.PART]}
            for path, text in files.items() for i in range(max(1, -(-len(text) // shelf.PART)))]
    return {shelf.doc_id(row): row for row in rows}


class Device:
    """What page/app.js does with a Shelf, one database call at a time."""

    def __init__(self, name, world):
        self.name, self.world, self.count = name, world, 0
        self.shelf = stored(world.database)
        self.files, self.queue, self.synced = dict(self.shelf.files), [], world.now

    def act(self, kind):
        self.count += 1
        name = f'{self.name}{self.count}'
        if kind == 'rate':
            self.files[LABELS] += name + '\n'
        elif kind == 'read':
            self.files[READ] = json.dumps({**json.loads(self.files[READ]), name: 1})
            self.files[f'{STATE}runs/{name}/state.json'] = name
        else:
            rules = json.loads(self.files[RULES])
            self.files[OLD.format(rules['revision'])] = self.files[RULES]
            self.files[RULES] = json.dumps({'revision': rules['revision'] + 1, 'changes': rules['changes'] + [name]})

    def sync(self):
        was = self.shelf.files
        self.shelf.load(list(self.world.database.values()))
        self.files, self.synced, self.queue = shelf.merge(was, self.shelf.files, self.files), self.world.now, []

    def step(self):
        """The next write of a save under way, or the start of one."""
        if not self.queue:
            if self.world.now - self.synced > 3600:
                self.sync()
            self.queue, self.began = self.shelf.save(self.files, self.world.now), self.world.now
            return
        if len(self.queue) == 1 and self.world.now - self.began > 3600:  # it was asleep
            self.sync()
            return
        row = self.queue.pop(0)
        self.world.database[shelf.doc_id(row)] = row
        if row.get('kind') == 'save':
            self.shelf.written(row['id'])
            self.world.saved(row, self.shelf.files)

    def finish(self):
        while self.queue or self.files != self.shelf.files:
            self.step()


class World:
    def __init__(self, test, seed, editors='abc'):
        """`editors` are the devices whose rules are changed. With only one of them, none of its changes may be lost."""
        self.test, self.random, self.now, self.editors = test, random.Random(seed), NOW, editors
        self.rules = []
        self.database = old_format(START) if seed % 3 == 0 else {shelf.doc_id(row): row for row in shelf.Shelf().save(START, self.now)}
        self.lines, self.keys = set(), set()
        self.devices = [Device(name, self) for name in 'abc']

    def saved(self, row, files):
        self.lines |= set(files[LABELS].split())
        self.keys |= set(json.loads(files[READ]))
        self.rules = max(self.rules, json.loads(files[RULES])['changes'], key=len)

    def check(self):
        """Whatever was just written or left out, a new device finds every saved rating and check, and rules that fit together."""
        files = stored(self.database).files
        self.test.assertEqual(sorted(files[LABELS].split()), sorted(self.lines))
        self.test.assertEqual(set(json.loads(files[READ])), self.keys)
        self.test.assertEqual({path.split('/')[-2] for path in files if path.endswith('/state.json')}, self.keys)
        self.test.assertEqual(files[STATE + 'big.txt'], START[STATE + 'big.txt'])
        rules = json.loads(files[RULES])
        if len(self.editors) == 1:
            self.test.assertEqual(rules['changes'], self.rules)
        for revision in range(rules['revision']):
            self.test.assertEqual(json.loads(files[OLD.format(revision)])['changes'], rules['changes'][:revision])

    def run(self, steps):
        for _ in range(steps):
            self.now += self.random.choice((0.01, 0.2, 3, 700, 5000, 40000))
            device, what = self.random.choice(self.devices), self.random.random()
            if what < 0.25:
                device.act(self.random.choice(('rate', 'rate', 'read', 'rules' if device.name in self.editors else 'read')))
            elif what < 0.85:
                device.step()
            elif what < 0.93:
                device.queue = []  # closed halfway, or a write that failed
                device.sync()
            else:
                device.queue = []
                device.sync()
                for ident in device.shelf.garbage(self.now):
                    if self.random.random() < 0.8:  # one that could not be deleted
                        del self.database[ident]
            self.check()
        for device in self.devices:
            device.finish()
        for device in self.devices:
            device.sync()
        self.check()
        self.test.assertEqual([d.files for d in self.devices], [self.devices[0].files] * 3)
        self.test.assertEqual(set(self.devices[0].files[LABELS].split()) - self.lines, set())


class Saving(unittest.TestCase):
    def test_no_order_of_writes_loses_what_was_saved(self):
        for seed in range(150):
            with self.subTest(seed=seed):
                World(self, seed, 'abc' if seed % 2 else 'b').run(60)

    def test_a_save_without_its_last_document_does_not_count(self):
        kept = shelf.Shelf()
        rows = kept.save(START)
        self.assertEqual([row.get('kind') for row in rows][-1], 'save')
        database = {shelf.doc_id(row): row for row in rows}
        kept.written(rows[-1]['id'])
        for row in kept.save({**kept.files, LABELS: 'one\n', STATE + 'big.txt': 'y' * 130000})[:-1]:
            database[shelf.doc_id(row)] = row
            self.assertEqual(stored(database).files, START)

    def test_a_save_whose_parts_are_gone_is_passed_over(self):
        kept = shelf.Shelf()
        database = {shelf.doc_id(row): row for row in kept.save(START)}
        kept.written(next(row['id'] for row in database.values() if row.get('kind') == 'save'))
        for row in kept.save({**START, LABELS: 'one\n'})[1:]:
            database[shelf.doc_id(row)] = row
        self.assertEqual(stored(database).files, START)

    def test_unchanged_files_are_not_written_again(self):
        kept = shelf.Shelf()
        kept.written(kept.save(START)[-1]['id'])
        self.assertEqual(kept.save(dict(START)), [])
        self.assertEqual([row.get('path') for row in kept.save({**START, LABELS: 'one\n'})], [LABELS, None])

    def test_a_feed_from_before_there_were_saves(self):
        database = old_format(START)
        self.assertIn('config:attention-diet:contracts:mine.json@0', database)
        one, two = stored(database), stored(database)
        self.assertEqual(one.files, START)
        for kept, name in ((one, 'one'), (two, 'two')):
            rows = kept.save({**START, LABELS: name + '\n', **({RULES: '{"revision": 1}'} if name == 'two' else {})}, NOW)
            database.update({shelf.doc_id(row): row for row in rows})
        files = stored(database).files
        self.assertEqual((sorted(files[LABELS].split()), files[RULES]), (['one', 'two'], '{"revision": 1}'))
        for ident in stored(database).garbage(NOW + 2 * shelf.DAY):
            del database[ident]
        self.assertEqual(stored(database).files, files)

    def test_a_change_long_after_the_old_format_stays(self):
        database, now = old_format(START), NOW
        def put(kept, files):
            rows = kept.save(files, now)
            database.update({shelf.doc_id(row): row for row in rows})
            kept.written(rows[-1]['id'])
        kept = stored(database)
        put(kept, {**START, LABELS: 'one\n'})
        put(kept, {**START, LABELS: 'one\ntwo\n'})  # the rules are still where the old format left them
        for revision in range(1, 5):  # later visits: tidy up, then change the rules
            now += 1.5 * shelf.DAY
            kept = stored(database)
            for ident in kept.garbage(now):
                del database[ident]
            put(kept, {**kept.files, RULES: json.dumps({'revision': revision})})
            self.assertEqual(json.loads(stored(database).files[RULES]), {'revision': revision})
        self.assertLess(len(stored(database).saves()), 5)

    def test_a_save_tried_again_writes_the_same_documents(self):
        kept = shelf.Shelf()
        self.assertEqual(kept.save(START, NOW), kept.save(dict(START), NOW + 60))
        self.assertNotEqual(kept.save(START, NOW), kept.save({**START, LABELS: 'one\n'}, NOW + 60))

    def test_starting_over_leaves_nothing(self):
        kept = shelf.Shelf()
        database = {shelf.doc_id(row): row for row in kept.save(START)}
        kept.written(next(row['id'] for row in database.values() if row.get('kind') == 'save'))
        late = stored(database)
        rows = kept.save({}, over=True)
        database.update({shelf.doc_id(row): row for row in rows})
        kept.written(rows[-1]['id'])
        for ident in kept.garbage(all_old=True):
            del database[ident]
        self.assertEqual(len(database), 1)
        for row in late.save({**START, LABELS: 'late\n'}):
            database[shelf.doc_id(row)] = row
        self.assertEqual((stored(database).files, stored(database).gen), ({}, 1))


if __name__ == '__main__':
    unittest.main()
