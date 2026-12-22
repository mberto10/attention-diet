"""Shared test setup: private config and state homes, script imports, fake transports. No network."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).parents[1]
# A developer's own profile must not reach the tests: not their keys, and not their connectors.json,
# which would replace the tool names the tests expect. Tests that write use a home of their own (Homes).
for _key in ('OPENROUTER_API_KEY', 'TYPESAFE_API_KEY'):
    os.environ.pop(_key, None)
_profile = tempfile.TemporaryDirectory(prefix='attention-diet-tests-')
for _name, _folder in (('ATTENTION_DIET_HOME', 'config'), ('ATTENTION_DIET_STATE', 'state')):
    os.environ[_name] = str(Path(_profile.name) / _folder)
sys.path.insert(0, str(ROOT / 'scripts'))

import adapters  # noqa: E402,F401
import classify  # noqa: E402,F401
import common  # noqa: E402,F401
import contract as contract_api  # noqa: E402,F401
import pipeline  # noqa: E402,F401
import views  # noqa: E402,F401

NOW = 1_800_000_000  # 2027-01-15T08:00:00Z


def example(name):
    return json.loads((ROOT / 'examples' / name).read_text())


def post(handle, n, hours_ago=1, text=None):
    return {'id_str': f'{handle}{n}', 'full_text': text or f'{handle} post {n}', 'created_at': NOW - hours_ago * 3600,
            'url': f'https://x.com/{handle}/status/{len(handle)}{n}{abs(hash(handle)) % 1000}'}


def treg_runner(answers_by_query):
    """A fake treg CLI: answers by username or q, records every call."""
    calls = []

    def run(argv):
        body = json.loads(argv[argv.index('--data') + 1])
        key = body.get('username') or body.get('q')
        calls.append(key)
        for prefix, rows in answers_by_query.items():
            if key.startswith(prefix):
                return {'result': {'output': rows}, '_treg': {'charged_micro': 500}}
        return {'result': {'output': []}, '_treg': {'charged_micro': 500}}

    run.calls = calls
    return run


def decider(scores, excluded=(), model=None):
    """A fake decisions endpoint: interest answers from scores[text keyword], exclusions for listed keywords."""
    sent = []

    def http(url, key_env, body):
        sent.append(body)
        text = (body['state']['item'].get('text') or '') + ' ' + (body['state']['item'].get('title') or '')
        value = next((v for k, v in scores.items() if k in text), 0.05)
        hit = any(k in text for k in excluded)
        answers = {name: {'type': 'noul', 'noul': (value if name.startswith('i') else (0.9 if hit else 0.0))}
                   for name in body['questions'] if name != 'ev'}
        if 'ev' in body['questions']:
            answers['ev'] = {'type': 'score', 'score': 1.5}
        served = model or body['model'].split(':')[0] + '-20261111'  # a real endpoint answers with a dated id
        return {'model': served, 'answers': answers, 'usage': {'cost': 0.00002}}

    http.sent = sent
    return http


class Homes(unittest.TestCase):
    """Each test gets its own config and state home."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.home, self.state = base / 'config', base / 'state'
        self._env = {k: os.environ.get(k) for k in ('ATTENTION_DIET_HOME', 'ATTENTION_DIET_STATE')}
        os.environ['ATTENTION_DIET_HOME'] = str(self.home)
        os.environ['ATTENTION_DIET_STATE'] = str(self.state)

    def tearDown(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def install(self, kind, document):
        document = copy.deepcopy(document)
        if kind == 'contract':
            document['memory'] = {**document['memory'], 'directory': str(self.state / 'memory' / document['id'])}
        common.write_json(contract_api.path_for(kind, document['id']), document)
        return document
