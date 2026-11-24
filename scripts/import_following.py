#!/usr/bin/env python3
"""Store the accounts an X user follows, for lists that fetch `following_of` that user.

Reads the following list through treg (one billed call per page, about 50 accounts each) and writes
it to ~/.local/state/attention-diet/sources/x-treg/following-<handle>.json. Lists read it at every
run; run this again when you follow new accounts. Accounts another list of the same thread reads by
name are left out at run time, so no account is fetched twice.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import adapters  # noqa: E402
from common import require, write_json  # noqa: E402
import treg_source  # noqa: E402

CATALOG_ID = 'anyapi.twitter.following'  # about 50 accounts per page; tikhub's equivalent rejected some handles
MAX_PAGES = 40
HANDLE = re.compile(r'^[A-Za-z0-9_]{1,15}$')
NAME_FIELDS = ('username', 'screen_name', 'userName', 'legacy.screen_name', 'core.screen_name')


def _cursor(document):
    """The next-page cursor anywhere in the answer, or None."""
    if isinstance(document, dict):
        for key in ('nextCursor', 'next_cursor', 'cursor_bottom'):
            value = document.get(key)
            if isinstance(value, str) and value and value != '0':
                return value
        for value in document.values():
            found = _cursor(value)
            if found:
                return found
    return None


def following(handle, runner=None, max_pages=MAX_PAGES):
    """Every handle `handle` follows, in the order X lists them, and the total charge in micro-dollars."""
    require(bool(HANDLE.fullmatch(handle or '')), 'Give the X handle without @')
    binary = treg_source.treg_binary() if runner is None else 'treg'
    names, cursor, charged = [], None, 0
    for _ in range(max_pages):
        body = {'username': handle, **({'cursor': cursor} if cursor else {})}
        answer = (runner or treg_source.run_treg)(
            treg_source.call_argv(binary, {'catalog_id': CATALOG_ID, 'method': 'POST', 'body': body, 'query': {}}))
        charged += int((answer.get('_treg') or {}).get('charged_micro') or 0)
        payload = answer.get('result', answer)
        page = []
        for row in treg_source.rows(payload):
            name = next((treg_source._get(row, f) for f in NAME_FIELDS if treg_source._get(row, f)), None)
            if isinstance(name, str) and HANDLE.fullmatch(name.lstrip('@')):
                page.append(name.lstrip('@'))
        known = {x.lower() for x in names}
        fresh = [n for n in page if n.lower() not in known]
        names += fresh
        cursor = _cursor(payload)
        if not cursor or not fresh:  # an end, or a page that repeats what we have
            break
    return names, charged


def store(handle, accounts, charged):
    path = adapters.following_path(handle)
    write_json(path, {'handle': handle, 'accounts': accounts, 'charged_micro': charged,
                      'imported_at': datetime.now(timezone.utc).isoformat(timespec='seconds')})
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--handle', required=True, help='The X handle, without @')
    args = parser.parse_args()
    try:
        accounts, charged = following(args.handle)
        path = store(args.handle, accounts, charged)
        print(json.dumps({'path': str(path), 'accounts': len(accounts), 'charged_micro': charged}))
    except (ValueError, OSError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
