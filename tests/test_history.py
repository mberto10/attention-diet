"""Run history: one reader of the run folders, parsed once per version, and an archive nothing runs on its own."""
import unittest

from helpers import NOW, Homes, common
import history


class HistoryTests(Homes):
    def folder(self, name, started, **more):
        state = {'dir': str(history.runs_dir() / name), 'run': {'id': 'daily'}, 'view': {'id': 'feed'}, 'started': started,
                 'test': False, 'rendered': True, 'lists': {}, **more}
        history.save(state)
        return state

    def test_finished_runs_of_one_definition_oldest_first_and_read_again_only_when_changed(self):
        self.folder('b', NOW)
        self.folder('a', NOW - 60)
        self.folder('other', NOW, run={'id': 'weekly'})
        self.folder('trial', NOW, test=True)
        self.folder('open', NOW, rendered=False)
        first = history.run_states('daily')
        self.assertEqual([s['name'] for s in first], ['a', 'b'])
        self.assertIs(history.run_states('daily')[0]['lists'], first[0]['lists'])  # parsed once
        self.folder('a', NOW - 60, lists={'x': {'records': []}})
        self.assertEqual(list(history.run_states('daily')[0]['lists']), ['x'])  # the file changed
        (history.runs_dir() / 'broken').mkdir()
        (history.runs_dir() / 'broken' / history.FILE).write_text('{')
        self.assertEqual(len(history.run_states('daily')), 2)

    def test_archive_moves_old_folders_aside_and_deletes_nothing(self):
        self.folder('old', NOW - 100 * 86400)
        self.folder('new', NOW - 86400)
        with self.assertRaisesRegex(ValueError, 'at least 30'):
            history.archive(7, now=NOW)
        self.assertEqual(history.listed('daily')['runs'][0]['folders'], 2)
        result = history.archive(90, now=NOW)
        self.assertEqual(result['folders'], ['old'])
        self.assertEqual([s['name'] for s in history.run_states('daily')], ['new'])
        self.assertEqual(common.read_json(history.archive_dir() / 'old' / history.FILE)['started'], NOW - 100 * 86400)


if __name__ == '__main__':
    unittest.main()
