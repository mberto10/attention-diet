"""The key check setup stops on: a missing, a refused and a working key. No real key, no network."""
import io
import json
import os
import shlex
import subprocess
import sys
import urllib.error
from unittest.mock import patch

from helpers import Homes, classify, contract_api, decider
import keys
import presets
import start

SECRET = 'sk-or-v1-invented'


def answers(code):
    """An OpenRouter that turns every call away with this status, through the real request code."""
    class Opener:
        def open(self, request, timeout=None):
            raise urllib.error.HTTPError(request.full_url, code, 'no', {}, io.BytesIO(b'{"error": {"message": "User not found."}}'))
    return lambda url, key, body: classify.post_json(url, key, body, opener=Opener())


class KeyTests(Homes):
    def setUp(self):
        super().setUp()
        for target in (patch('classify.sleep'), patch('pipeline.refresh', side_effect=AssertionError)):
            target.start()
            self.addCleanup(target.stop)

    def adopt(self, http=None):
        real = keys.check
        with patch('sys.argv', ['start.py', 'adopt', 'builder', '--yes', '--no-serve']), \
                patch('keys.check', lambda _=None: real(http)):
            presets.main()

    def assert_nothing_installed(self):
        self.assertEqual([contract_api.path_for(kind, 'builder').exists() for kind in ('contract', 'view', 'run')], [False] * 3)

    def test_a_missing_key_stops_setup_with_the_way_forward(self):
        state = keys.check(http=self.fail)  # no key: no call
        self.assertEqual((state['status'], state['works']), ('missing', False))
        self.assertIn(keys.KEYS_PAGE, state['next'])
        self.assertEqual(state['add'], f'python3 {self.home}/add-key.py')
        self.assertIn(str(self.home), (self.home / 'add-key.py').read_text())  # another terminal knows nothing of this profile
        with self.assertRaisesRegex(ValueError, 'Nothing was set up'):
            self.adopt()
        self.assert_nothing_installed()

    def test_the_add_command_saves_where_the_check_looks(self):
        with patch.dict(os.environ, {'XDG_CONFIG_HOME': str(self.state)}):
            del os.environ['ATTENTION_DIET_HOME']
            self.assertIn(str(classify.key_file().parent), keys.command('add'))
            done = subprocess.run([sys.executable, *shlex.split(keys.command('add'))[1:]], input='', capture_output=True, text=True)
            self.assertIn('Run this in a terminal window of your own', done.stdout + done.stderr)
        with patch.dict(os.environ, {'HOME': str(self.state / 'me')}):
            del os.environ['ATTENTION_DIET_HOME']
            os.environ.pop('XDG_CONFIG_HOME', None)
            self.assertEqual(keys.command('add'), 'python3 ~/.config/attention-diet/add-key.py')

    def test_a_refused_key_stops_setup_and_is_never_printed(self):
        keys.save(SECRET)
        for code, status in ((401, 'refused'), (402, 'no_credit'), (403, 'refused'), (503, 'unreachable'), (400, 'failed')):
            with self.subTest(code=code):
                state = keys.check(answers(code))
                self.assertEqual((state['status'], state['works'], state['found_in']), (status, False, 'file'))
                self.assertNotIn(SECRET, json.dumps(state))
        with self.assertRaisesRegex(ValueError, 'does not accept this key.*Nothing was set up'):
            self.adopt(answers(401))
        self.assert_nothing_installed()

    def test_a_refused_key_from_the_environment_says_so(self):
        with patch.dict(os.environ, {'OPENROUTER_API_KEY': SECRET}):
            state = keys.check(answers(401))
        self.assertEqual(state['found_in'], 'environment')
        self.assertIn('environment variable', state['next'])

    def test_a_working_key_is_tested_with_one_made_up_item_and_setup_goes_on(self):
        keys.save(SECRET)
        http = decider({'Sourdough': 0.95})
        state = keys.check(http)
        self.assertEqual((state['works'], state['status'], state['charged_usd']), (True, 'working', 0.00002))
        self.assertEqual(len(http.sent), 1)
        self.assertEqual(http.sent[0]['state']['item'], {'title': 'Sourdough for beginners'})
        with patch('presets.pipeline.refresh', return_value={'notices': []}), patch('sys.stdout', io.StringIO()):
            self.adopt(http)
        self.assertTrue(contract_api.path_for('contract', 'builder').exists())

    def test_adding_a_key_keeps_the_other_lines_and_the_file_private(self):
        self.home.mkdir(parents=True)
        (self.home / '.env').write_text('EXA_API_KEY=exa\nexport OPENROUTER_API_KEY=old\n')
        with patch('sys.stdin') as stdin, patch('sys.stdout', io.StringIO()) as out:
            stdin.isatty.return_value = True
            self.assertTrue(keys.add(ask=lambda _: f' "{SECRET}" ', http=decider({'Sourdough': 0.9})))
        self.assertNotIn(SECRET, out.getvalue())
        self.assertEqual((self.home / '.env').read_text(), f'EXA_API_KEY=exa\nOPENROUTER_API_KEY={SECRET}\n')
        self.assertEqual((self.home / '.env').stat().st_mode & 0o777, 0o600)
        keys.save(f'OPENROUTER_API_KEY={SECRET}2')
        self.assertEqual(classify.api_key('OPENROUTER_API_KEY'), SECRET + '2')
        for wrong in ('', 'two words'):
            with self.assertRaisesRegex(ValueError, 'Nothing was saved'):
                keys.save(wrong)

    def test_a_key_is_never_taken_from_an_assistants_shell(self):
        with patch('sys.stdin') as stdin, patch('sys.argv', ['start.py', 'key', 'add']):
            stdin.isatty.return_value = False
            with self.assertRaises(SystemExit) as stopped:
                start.main()
        self.assertIn('terminal window of your own', str(stopped.exception))


if __name__ == '__main__':
    import unittest
    unittest.main()
