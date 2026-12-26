"""The key that filtering needs: whether it is there and works, and a way to add it outside the chat.

  check   One tiny real call: a decision model is asked one question about a made-up sentence.
          Prints the status and what to do next, never the key. Exit status 1 unless it works.
  add     Asks for the key in your own terminal, without showing it, saves it readable by you only,
          and checks it. Refuses to run without a terminal, so a key never passes through a chat.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import re
import shlex
import sys

import classify
from common import home, require, write_private

MODEL = 'typesafe/jev-1.16'  # what the ready-made classifiers ask
QUESTION = [{'name': 'i1', 'kind': 'interest', 'ref': 'bread', 'type': 'binary',
             'instructions': 'Is the quoted item about bread?'}]
ITEM = {'identifier': 'key-check', 'title': 'Sourdough for beginners'}  # made up; nothing of the reader's is sent
KEYS_PAGE = 'https://openrouter.ai/keys'
CREDITS_PAGE = 'https://openrouter.ai/credits'


def command(action):
    """The command as the reader can paste it into a terminal of their own, which has none of this session's settings."""
    if action == 'add':
        return f'python3 {quoted(shortcut())}'
    own = str(home().absolute()) if home() != Path('~/.config/attention-diet').expanduser() else ''  # set here, unknown there
    program = Path(__file__).resolve().with_name('start.py')
    return (f'ATTENTION_DIET_HOME={shlex.quote(own)} ' if own else '') + f'python3 {shlex.quote(str(program))} key {action}'


def shortcut():
    """A small program in the config home that starts `key add` for this profile: a short line to paste, with no
    folder of the plugin's and no setting in it."""
    path = (home() / 'add-key.py').absolute()
    start = Path(__file__).resolve().with_name('start.py')
    write_private(path, f'"""Adds your OpenRouter key to Attention Diet. Asks for it without showing it."""\n'
                        f'import os, sys\nos.environ["ATTENTION_DIET_HOME"] = {str(path.parent)!r}\n'
                        f'os.execv(sys.executable, [sys.executable, {str(start)!r}, "key", "add"])\n')
    return path


def quoted(path):
    """The path as a shell takes it, with ~ for the reader's own folder."""
    try:
        short = '~/' + str(path.relative_to(Path.home().absolute()))
    except ValueError:
        return shlex.quote(str(path))
    return short if shlex.quote(short[2:]) == short[2:] else shlex.quote(str(path))


def status_of(error):
    """What a failed call says about the key, and what to do about it."""
    code = getattr(error, 'code', None)
    if code == 401:
        return 'refused', f'OpenRouter does not accept this key. Copy it again, or create a new one at {KEYS_PAGE}.'
    if code == 402:
        return 'no_credit', f'The key is fine, but the OpenRouter account has no credit. Add some at {CREDITS_PAGE}; the same key works then.'
    if code == 403:
        return 'refused', f'OpenRouter does not allow this key to make the call, for example because its spending limit is used up. Look at its limit at {KEYS_PAGE}.'
    if isinstance(error, (classify.Busy, OSError)):
        return 'unreachable', 'OpenRouter could not be reached or is busy. This says nothing about the key. Check the connection and try again in a minute.'
    return 'failed', 'OpenRouter took the key, but the decision model gave no usable answer. Try again in a minute.'


def why_unanswered(errors):
    """One plain sentence for the reader when a check could not judge its items, from what the calls answered."""
    codes = [int(m.group(1)) for m in (re.search(r' answered (\d{3})\b', error) for error in errors) if m]
    for code in (402, 401, 403):
        if code in codes:
            return status_of(classify.Refused('', code))[1]
    if any(f'{classify.KEY_ENV} is not set' in error for error in errors):
        return 'There is no OpenRouter key any more. Ask your agent to check the key of your feed.'
    if any('budget was spent' in error for error in errors):
        return 'This check reached its budget first. The next one asks about the rest.'
    return 'The decision model did not answer. The next check asks again.'


def check(http=None):
    """Whether filtering can work right now. The key itself is never part of the answer."""
    out = {'works': False, 'status': 'missing', 'key': classify.KEY_ENV, 'file': str(classify.key_file()), 'add': command('add')}
    if not classify.api_key(classify.KEY_ENV):
        return {**out, 'next': f'No key yet. Create one at {KEYS_PAGE}, then run the `add` command in a terminal window of your own.'}
    out['found_in'] = 'environment' if os.environ.get(classify.KEY_ENV) else 'file'
    try:
        answers, charged = classify.ask_again(MODEL, ITEM, QUESTION, http)
        require('i1' in answers, 'The model gave no answer')
    except Exception as error:  # noqa: BLE001  every failure becomes a status with a way forward
        out['status'], out['next'] = status_of(error)
        if out['status'] == 'refused' and out['found_in'] == 'environment':
            out['next'] += (f' It comes from the environment variable {classify.KEY_ENV}, which is used before the file:'
                            ' change or remove it there and start a new session.')
        return {**out, 'detail': str(error)[:300]}
    return {**out, 'works': True, 'status': 'working', 'charged_usd': charged / 1_000_000}


def require_working(http=None):
    """Stop, with the way forward, unless the key works."""
    state = check(http)
    if not state['works']:
        raise ValueError(f'{state["next"]} Nothing was set up. To add or replace the key, run in your own terminal: {state["add"]}')
    return state


def save(value):
    """Put the key into the key file and leave its other lines as they are."""
    value = value.strip().strip('\'"')
    if value.startswith(classify.KEY_ENV + '='):  # a whole line was pasted
        value = value.partition('=')[2].strip().strip('\'"')
    require(value and not any(ch.isspace() for ch in value), 'That is not a key: it is empty or has a space in it. Nothing was saved.')
    path = classify.key_file()
    lines = path.read_text().splitlines() if path.exists() else []
    others = [line for line in lines if line.strip().removeprefix('export ').partition('=')[0].strip() != classify.KEY_ENV]
    write_private(path, '\n'.join([*others, f'{classify.KEY_ENV}={value}']) + '\n')
    return path


def add(ask=getpass.getpass, http=None):
    require(sys.stdin.isatty(), 'Run this in a terminal window of your own, not through the assistant: the key must not pass through a chat.')
    print(f'Paste your OpenRouter key and press Enter. It stays hidden while you paste. Create one at {KEYS_PAGE}')
    print('Saved in', save(ask('OpenRouter key: ')))
    state = check(http)
    print('The key works. Go back to your chat and say "done".' if state['works'] else state['next'])
    return state['works']


def main():
    parser = argparse.ArgumentParser(description=__doc__, prog='start.py key', formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=['check', 'add'])
    args = parser.parse_args()
    if args.action == 'add':
        sys.exit(0 if add() else 1)
    state = check()
    print(json.dumps(state, indent=2))
    if not state['works']:
        sys.exit(1)
