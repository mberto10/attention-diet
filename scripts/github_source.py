"""Read GitHub repositories through the signed-in gh CLI: repository search, then each candidate's README.

Two fetch kinds:
  new_repos  repositories created inside the window; the value adds search qualifiers
             ("stars:>50", "language:python topic:agents"), or "" for none.
  query      repository search with the qualifiers as written.

Both sort by stars. A call that fails for a transient reason (a dropped connection, a timeout, a
server error) is tried again after a pause, `access.retry` times (default 1); 4xx answers are not.

For every unseen candidate, up to the list's max, the README is read and its opening (badges, images
and markup stripped) joins the description as the item's text, so a classifier judges what the
repository says about itself. Read-only: only GET requests through gh.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import require  # noqa: E402
import item_identity as identity  # noqa: E402

TIMEOUT_SECONDS = 30
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
README_CHARS = 700
RETRY_DELAY_SECONDS = 3
sleep = time.sleep  # replaced in tests
TEXT_LIMIT = 1000


def gh_binary():
    found = shutil.which('gh')
    require(found, 'The GitHub CLI (gh) is not installed; install it and sign in with gh auth login')
    return found


def run_gh(argv):
    """Run gh without a shell; return its stdout as text."""
    try:
        done = subprocess.run(argv, capture_output=True, timeout=TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError(f'gh call failed: no answer within {TIMEOUT_SECONDS} seconds') from None
    require(len(done.stdout) <= MAX_OUTPUT_BYTES, 'gh answer exceeds 8 MB; not read')
    if done.returncode != 0:
        message = (done.stderr or done.stdout).decode('utf-8', 'replace').strip().splitlines()
        raise ValueError('gh call failed: ' + (message[-1] if message else f'exit {done.returncode}'))
    return done.stdout.decode('utf-8', 'replace')


def transient(error):
    """A dropped connection, a timeout or a server error; not a 4xx such as a missing README or a rate limit."""
    return not re.search(r'HTTP 4[0-9][0-9]', str(error))


def call(run, argv, retries):
    """One gh call, tried again after a short pause when it failed for a transient reason."""
    for attempt in range(retries + 1):
        try:
            return run(argv)
        except ValueError as error:
            if attempt == retries or not transient(error):
                raise
            sleep(RETRY_DELAY_SECONDS * (attempt + 1))


def search_argv(binary, q, per_page):
    return [binary, 'api', '-X', 'GET', 'search/repositories', '-f', f'q={q}', '-f', 'sort=stars',
            '-f', 'order=desc', '-f', f'per_page={per_page}']


def readme_argv(binary, full_name):
    return [binary, 'api', '-H', 'Accept: application/vnd.github.raw', f'repos/{full_name}/readme']


def plain(markdown):
    """The readable opening of a README: no HTML, images, badges, link targets, code fences or markup."""
    text = re.sub(r'```.*?```', ' ', markdown, flags=re.S)
    text = re.sub(r'<!--.*?-->', ' ', text, flags=re.S)
    text = re.sub(r'<[^>]+>', ' ', text)
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)', ' ', text)
    text = re.sub(r'\[!\[[^\]]*\]\([^)]*\)\]\([^)]*\)', ' ', text)
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)
    text = re.sub(r'^\s*\[[^\]]+\]:\s*\S+.*$', ' ', text, flags=re.M)
    text = re.sub(r'[#>*_`|]+', ' ', text)
    text = re.sub(r'^\s*[-=]{3,}\s*$', ' ', text, flags=re.M)
    return ' '.join(text.split())


def queries(kind, value, since):
    values = [value] if isinstance(value, str) else list(value or [''])
    if kind == 'new_repos':
        return [' '.join(part for part in (f'created:>={since:%Y-%m-%d}', v.strip()) if part) for v in values]
    return [v.strip() for v in values]


def entry(repo, readme):
    url = repo.get('html_url')
    if not (isinstance(url, str) and url.startswith('https://github.com/')):
        return None
    description = ' '.join(str(repo.get('description') or '').split())
    opening = plain(readme or '')[:README_CHARS]
    text = ' — '.join(part for part in (description, opening) if part)
    topics = repo.get('topics') or []
    return {'identifier': identity.canonical_identifier(url), 'url': url, 'title': repo.get('full_name'),
            'author': (repo.get('owner') or {}).get('login'), 'published': repo.get('created_at'),
            'text': text[:TEXT_LIMIT] + ('…' if len(text) > TEXT_LIMIT else ''),
            'image': f'https://opengraph.githubassets.com/1/{repo["full_name"]}' if repo.get('full_name') else None,
            'engagement': {'stars': repo.get('stargazers_count'), 'language': repo.get('language'),
                           'topics': topics[:10] or None}}


def fetch(kind, value, window_hours, max_items, seen=(), runner=None, now=None, retries=1):
    """Search, drop what was shown, read the READMEs of the best unseen candidates."""
    binary = gh_binary() if runner is None else 'gh'
    run = runner or run_gh
    now = datetime.now(timezone.utc) if now is None else datetime.fromtimestamp(now, timezone.utc)
    since = now - timedelta(hours=window_hours)
    coverage = {'calls': 0, 'identified': 0, 'outside_window': 0, 'unidentified': 0, 'more_available': False}
    keys, picked = set(seen), []
    for q in queries(kind, value, since):
        answer = json.loads(call(run, search_argv(binary, q, min(100, max_items * 2)), retries))
        coverage['calls'] += 1
        items = answer.get('items') or []
        coverage['more_available'] |= (answer.get('total_count') or 0) > len(items)
        for repo in items:
            if repo.get('archived') or repo.get('fork'):
                continue
            key = identity.count_key(repo['html_url']) if repo.get('html_url') else None
            if not key:
                coverage['unidentified'] += 1
            elif key not in keys:
                keys.add(key)
                picked.append(repo)
    picked.sort(key=lambda r: -(r.get('stargazers_count') or 0))
    coverage['more_available'] |= len(picked) > max_items
    entries = []
    for repo in picked[:max_items]:
        try:
            readme = call(run, readme_argv(binary, repo['full_name']), retries)
        except ValueError:
            readme = ''  # no README: the description alone
        coverage['calls'] += 1
        one = entry(repo, readme)
        if one is None:
            coverage['unidentified'] += 1
            continue
        coverage['identified'] += 1
        entries.append(one)
    return {'entries': entries, 'charged_micro': 0, 'coverage': coverage}
