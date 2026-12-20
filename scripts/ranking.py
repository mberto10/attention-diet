#!/usr/bin/env python3
"""The feed's order: the kept records of a run definition's last days as one ranked list.

  top   Print the first items of the feed as text, once by the score and once by the plain order
        "newest run first, lists taking turns", to compare the two.

It reads the run folders that already exist (~/.local/state/attention-diet/runs/*/state.json) and
counts only finished runs of the named definition that are not test runs. Sections come from the
installed view.

Two ranking modes are supported per contract (`feed.mode`):

- `legacy` (default): scores each kept record from relevance (1 when unscored), discovery freshness
  and within-list engagement, decaying repeated items of the same list found the same day.
- `cross_source` (opt-in): compares a bounded cross-source candidate pool (kept + public
  below-list-cut survivors; never hard exclusions or private rejects), handles unknown relevance
  explicitly, scores relevance, originality, information gain, publication-age freshness and
  engagement, collapses overlapping coverage across sources/dates while preferring primary evidence
  and preserving alternative links and newer material updates/contradictions, applies list and
  author diversity decay, and explains leading factors.

Records of a section with layout "box" are not ranked: they are pinned above the ranked posts,
newest first, for PIN_DAYS days whatever the window; the feed server takes out the ones that are
done, dismissed or snoozed. No model call, no network, and nothing here reads labels, card states
or clicks.
"""
import argparse
from collections import deque
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
from common import read_json, state_home  # noqa: E402
import contract as contract_api  # noqa: E402

DEFAULTS = {'mode': 'legacy', 'weights': {'relevance': 0.5, 'freshness': 0.3, 'engagement': 0.2},
            'freshness_hours': 72, 'repeat_decay': 0.85, 'days': 3}
CROSS_SOURCE_DEFAULTS = {
    'mode': 'cross_source',
    'weights': {
        'relevance': 0.35,
        'originality': 0.25,
        'information_gain': 0.20,
        'freshness': 0.15,
        'engagement': 0.05,
    },
    'freshness_hours': 72,
    'repeat_decay': 0.85,
    'author_decay': 0.85,
    'unknown_relevance': 0.5,
    'candidate_pool': 100,
    'max_items': None,
    'cluster_threshold': 0.55,
    'days': 3,
}
PIN_DAYS = 14  # how long an item of a box section stays pinned, whatever the window

STOP_WORDS = {
    'the', 'and', 'for', 'with', 'that', 'this', 'from', 'into', 'about', 'your', 'our', 'their',
    'are', 'was', 'were', 'been', 'being', 'have', 'has', 'had', 'will', 'would', 'could', 'should',
    'can', 'may', 'might', 'not', 'but', 'what', 'when', 'where', 'which', 'who', 'why', 'how',
    'all', 'any', 'both', 'each', 'more', 'most', 'other', 'some', 'such', 'than', 'too', 'very',
    'just', 'also', 'now', 'new', 'out', 'over', 'after', 'before', 'between', 'through', 'under',
    'its', 'they', 'them', 'you', 'his', 'her', 'she', 'him', 'via', 'here', 'there', 'today',
    'show', 'ask', 'tell', 'using', 'used', 'make', 'making', 'built', 'build', 'building', 'why',
}
UPDATE_CUES = (
    'update', 'updated', 'correction', 'corrected', 'retraction', 'retracted',
    'fixed', 'patched', 'reverted', 'postmortem', 'errata', 'follow-up', 'followup',
    'disputes', 'disputed', 'refutes', 'refuted', 'contradicts', 'contradiction',
    'denies', 'denied', 'rebuttal', 'debunked', 'debunks',
)
REPOST_PREFIXES = ('rt @', 'repost:', 'reposting ', 'via @', 'h/t @')
AGGREGATOR_HOSTS = ('news.ycombinator.com', 'reddit.com', 'lobste.rs', 'x.com', 'twitter.com', 't.co')
EXACT_TRACKING_PARAMS = {'fbclid', 'gclid', 'mc_cid', 'mc_eid', 'igshid'}
# Share markers that track on these hosts only; elsewhere `s` may be a search and `si` anything.
HOST_TRACKING_PARAMS = {'x.com': {'s', 't'}, 'twitter.com': {'s', 't'}, 'youtube.com': {'si'}, 'youtu.be': {'si'},
                        'open.spotify.com': {'si'}}
VERSION_RE = re.compile(r'\b(?:v\d+(?:\.\d+)*|\d+\.\d+(?:\.\d+)*|(?:rc|beta|alpha)\d+)\b', re.IGNORECASE)
NAMED_VERSION_RE = re.compile(r'\b([a-z][a-z0-9-]{2,18})[\s-]+(\d{1,3})\b', re.IGNORECASE)
QUARTER_RE = re.compile(r'\bq([1-4])\b', re.IGNORECASE)
YEAR_RE = re.compile(r'\b(19\d\d|20\d\d)\b')
TOKEN_RE = re.compile(r'[a-z0-9]{3,}')
FOLLOW_UP_LABEL_RE = re.compile(
    r'^(?:update|correction|retraction|postmortem|errata|follow-?up|clarification)\b[^:]{0,12}:', re.IGNORECASE)
NEGATIONS = {'not', 'no', 'never', 'without', 'cannot', 'nicht', 'kein', 'keine', 'nie', 'ohne'}
SMALL_WORDS = {'a', 'an', 'as', 'at', 'be', 'by', 'in', 'is', 'it', 'of', 'on', 'or', 'to', 's', 't'}
DEFAULT_EVIDENCE_LABELS = ('Echo', 'Claim', 'First-hand')


def run_states(run_id):
    """The finished, non-test run folders of one run definition, oldest first."""
    states = []
    for path in sorted((state_home() / 'runs').glob('*/state.json')):
        try:
            state = read_json(path)
        except (ValueError, OSError):
            continue
        finished = state.get('rendered') or state.get('refresh') == 'done'  # a scheduled run, or a completed Refresh
        if (state.get('run') or {}).get('id') == run_id and finished and not state.get('test'):
            states.append(dict(state, name=path.parent.name))
    return sorted(states, key=lambda s: (s['started'], s['name']))


def settings(contract, mode_override=None):
    """A contract's feed block over the defaults for its mode.
    When `mode_override` forces `cross_source` on a contract whose saved block was `legacy`,
    do not overlay legacy-only weights onto cross-source defaults."""
    block = (contract or {}).get('feed') or {}
    saved_mode = block.get('mode') or 'legacy'
    mode = mode_override or saved_mode
    base = CROSS_SOURCE_DEFAULTS if mode == 'cross_source' else DEFAULTS
    merged = {**base, **block, 'mode': mode}
    if mode == saved_mode:
        merged['weights'] = {**base['weights'], **block.get('weights', {})}
    else:
        merged['weights'] = dict(base['weights'])
    return merged


def section_for(view, list_key):
    """The view section that shows a list, named itself or by its thread (contract.thread.*), or None."""
    contract_id, thread, _ = list_key.split('.')
    for section in view['sections']:
        if section['from'] in (list_key, f'{contract_id}.{thread}.*'):
            return section
    return None


def _is_hard_excluded(record):
    if record.get('held') == 'Excluded':
        return True
    scores = record.get('scores') or {}
    return bool(scores.get('excluded_by'))


def _is_must_show(record):
    """Explicit sort-rule keeps (and explicitly tagged must_show records) survive caps and pools."""
    return bool(record.get('must_show')) or (bool(record.get('sorted')) and bool(record.get('kept')))


def _source_content(state, contracts, key):
    cid, thread_id, _ = key.split('.')
    c_doc = (contracts or {}).get(cid) or (state.get('contracts') or {}).get(cid) or {}
    thread = (c_doc.get('coverage_threads') or {}).get(thread_id) or {}
    source_id = thread.get('source')
    if not source_id:
        return None
    src = (state.get('sources') or {}).get(source_id)
    if src:
        return src.get('content')
    try:
        return contract_api.load('source', source_id).get('content')
    except (ValueError, OSError):
        return None


def kept(states, view, since, pinned_since, cross_contracts=(), contracts=None):
    """Each eligible record of the view's lists once: taken from the newest run, first found in the oldest.
    For contracts in `cross_contracts`, also gathers `public_posts` records held only by their per-list cut
    (`Below the cut of its list`) so lists compete fairly before the final cut; hard exclusions, private
    rejects, weak matches, low-evidence rejects and unanswered items never enter the pool."""
    cross_set = set(cross_contracts)
    found, records = {}, {}
    for state in states:
        for key, entry in state['lists'].items():
            section = section_for(view, key)
            if not section:
                continue
            box = section.get('layout') == 'box'
            cid = key.split('.')[0]
            in_window = state['started'] >= (pinned_since if box else since[cid])
            can_rescue = cid in cross_set and not box and _source_content(state, contracts, key) == 'public_posts'
            for record in entry['records']:
                if _is_hard_excluded(record):
                    if records.get(record['key'], {}).get('rescued'):
                        del records[record['key']]  # promoted from an earlier run, excluded by this newer one
                    continue
                is_kept = bool(record.get('kept'))
                rescued = (not is_kept) and can_rescue and record.get('held') == 'Below the cut of its list'
                if not (is_kept or rescued):
                    continue
                found.setdefault(record['key'], state['started'])
                if not in_window:
                    continue
                # Never let a later borderline (kept=False) record overwrite an already-kept record
                prev = records.get(record['key'])
                if prev and prev.get('kept') and not is_kept:
                    continue
                row = dict(
                    record, run=state['name'], line=(state.get('lines') or {}).get(record['key']),
                    section=section.get('label'), needs_you=box,
                    first_found=found[record['key']],
                    must_show=_is_must_show(record),
                )
                if rescued:
                    row['rescued'] = True
                    row['reason'] = f'Promoted into cross-source pool ({record.get("reason") or "below per-stream cut"})'
                records[record['key']] = row
    return list(records.values())


def figure(record):
    """The votes classify.upvotes reads, or None when the source reports none."""
    engagement_map = record.get('engagement') or {}
    value = engagement_map.get('likes')
    value = engagement_map.get('stars') if value is None else value
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def moment(record):
    published = record.get('published')
    if not published:
        return None
    try:
        parsed = datetime.fromisoformat(str(published).replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


def tie(record):
    """Newer first, undated last, then by key."""
    published = moment(record)
    return (published is None, -(published or 0), record['key'])


def engagement(records):
    """{key: 0..1} by each record's place among the records of its own list."""
    by_list, out = {}, {}
    for record in records:
        by_list.setdefault(record['list'], []).append(record)
    for group in by_list.values():
        figures = [f for f in map(figure, group) if f is not None]
        for record in group:
            mine = figure(record)
            if mine is None or len(figures) < 2:
                out[record['key']] = 0.5
            else:
                place = 1 + sum(f > mine for f in figures)
                out[record['key']] = (len(figures) - place + 1) / len(figures)
    return out


# ---- Cross-source scoring, clustering and explanation helpers ----

def canonical_url(url):
    """Normalize an https URL for cross-source duplicate detection, preserving semantic query parameters."""
    if not isinstance(url, str) or not url.startswith('https://'):
        return None
    parts = urlsplit(url.strip())
    host = (parts.hostname or '').lower().removeprefix('www.')
    if not host:
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    path = parts.path.rstrip('/') or '/'
    tracking = EXACT_TRACKING_PARAMS | HOST_TRACKING_PARAMS.get(host, set())
    kept_q = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=False)
              if not k.lower().startswith('utm_') and k.lower() not in tracking]
    authority = host if port in (None, 443) else f'{host}:{port}'  # another port is another site
    return urlunsplit(('https', authority, path, urlencode(sorted(kept_q)), ''))


def is_primary_domain(record):
    if 'primary_domain' in record:
        return bool(record['primary_domain'])
    host = (urlsplit(record.get('url') or '').hostname or '').lower().removeprefix('www.')
    body_len = len(str(record.get('text') or '').strip())
    return bool(host) and not any(host == h or host.endswith('.' + h) for h in AGGREGATOR_HOSTS) and body_len >= 120


def _tokens(record):
    raw = ' '.join(filter(None, [str(record.get('title') or ''), str(record.get('text') or '')[:240]])).lower()
    return {t for t in TOKEN_RE.findall(raw) if t not in STOP_WORDS and not t.isdigit()}


def _title_tokens(record):
    raw = str(record.get('title') or '').lower()
    return {t for t in TOKEN_RE.findall(raw) if t not in STOP_WORDS and not t.isdigit()}


def _discriminators(record):
    """Extract release versions, integer product versions (e.g. Claude 4 vs 5) and quarters (Q1 vs Q2)."""
    title = str(record.get('title') or '')
    discs = {}
    dotted = {m.lower().lstrip('v') for m in VERSION_RE.findall(title)}
    if dotted:
        discs['version'] = dotted
    quarters = {m.lower() for m in QUARTER_RE.findall(title)}
    if quarters:
        discs['quarter'] = quarters
    years = set(YEAR_RE.findall(title))
    if years:
        discs['year'] = years
    for name, num in NAMED_VERSION_RE.findall(title):
        key = name.lower()
        if key not in STOP_WORDS and key not in (
            'part', 'day', 'days', 'step', 'top', 'best', 'last', 'next', 'over', 'than',
            'update', 'episode', 'issue', 'chapter', 'section', 'week', 'weeks', 'month', 'months', 'year', 'years',
        ):
            discs.setdefault('named:' + key, set()).add(num)
    return discs


def _discriminators_conflict(a, b):
    da, db = _discriminators(a), _discriminators(b)
    for k in set(da) & set(db):
        if da[k] != db[k]:
            return True
    return False


def _is_repost(record):
    title = str(record.get('title') or '').strip().lower()
    text = str(record.get('text') or '').strip().lower()
    if any(title.startswith(p) or text.startswith(p) for p in REPOST_PREFIXES):
        return True
    scores = record.get('scores') or {}
    ev = scores.get('evidence')
    if ev is not None:
        ev_max = scores.get('evidence_max') or 2
        if ev_max > 0 and (float(ev) / float(ev_max)) <= 0.15:
            return True
    return False


def _originality(record):
    """0..1 originality score + optional human-readable label."""
    scores = record.get('scores') or {}
    ev = scores.get('evidence')
    if ev is not None:
        ev_max = scores.get('evidence_max') or 2
        norm = max(0.0, min(1.0, float(ev) / float(ev_max))) if ev_max > 0 else 0.5
        label = scores.get('evidence_label')
        if not label and ev_max == 2:
            idx = max(0, min(2, round(ev)))
            label = DEFAULT_EVIDENCE_LABELS[idx]
        return round(norm, 3), label
    if _is_repost(record):
        return 0.2, 'Echo/repost'
    if is_primary_domain(record):
        return 0.65, None
    return 0.5, None


def _is_update_signal(record, primary):
    """Detect newer material updates, corrections or contradictory reports relative to `primary`.
    Mere echoes, reposts, same-URL shares and older items never qualify as developing-story updates."""
    if _is_repost(record):
        return False
    ug_r, ug_p = _url_group(record), _url_group(primary)
    if ug_r and ug_p and ug_r == ug_p:
        return False
    p_ts, r_ts = moment(primary), moment(record)
    if p_ts is not None and r_ts is not None and r_ts <= p_ts:
        return False  # an older or simultaneous item is not a later update
    r_blob = (str(record.get('title') or '') + ' ' + str(record.get('text') or '')[:240]).lower()
    p_blob = (str(primary.get('title') or '') + ' ' + str(primary.get('text') or '')[:240]).lower()
    r_words = set(re.findall(r'[a-z-]+', r_blob))
    p_words = set(re.findall(r'[a-z-]+', p_blob))
    new_cues = (r_words & set(UPDATE_CUES)) - (p_words & set(UPDATE_CUES))
    if new_cues:
        return True
    for phrase in ('fails to reproduce', 'could not reproduce'):
        if phrase in r_blob and phrase not in p_blob:
            return True
    if p_ts is not None and r_ts is not None and (r_ts - p_ts) > 12 * 3600:
        novel_title = _title_tokens(record) - _title_tokens(primary)
        if len(novel_title) >= 2 and (record.get('_orig', 0.5) >= 0.5 or is_primary_domain(record)):
            return True
    return False


def _url_group(record):
    if record.get('url_group'):
        return record['url_group']
    return canonical_url(record.get('url'))


def publisher(record):
    """Who published the record: its site, or its list when it has no link."""
    if record.get('publisher'):
        return record['publisher']
    host = (urlsplit(record.get('url') or '').hostname or '').lower().removeprefix('www.')
    return host or 'list:' + record['list']


def _headline_words(record):
    """{word: whether it is written as a name} of the title, or of the opening text without one."""
    raw = str(record.get('title') or '').strip() or str(record.get('text') or '')[:240]
    raw = re.sub(r"n['’]t\b", ' not', raw)
    words = {}
    for word in re.findall(r'\w+', raw):
        low = word.lower()
        if low in NEGATIONS or low not in STOP_WORDS | SMALL_WORDS:
            words[low] = words.get(low, False) or word[0].isupper()
    return words


def _headlines_disagree(a, b, follow_up):
    """Whether each headline says something the other does not: "passes" against "rejects", one company
    against another. A headline that only adds words to the other does not disagree, unless it negates it.
    A labelled follow-up ("Correction: ...") may reword the story, but not swap one name for another."""
    wa, wb = _headline_words(a), _headline_words(b)
    if bool(NEGATIONS & set(wa)) != bool(NEGATIONS & set(wb)):
        return not follow_up
    only_a, only_b = set(wa) - set(wb), set(wb) - set(wa)
    if follow_up:
        labels = set(UPDATE_CUES) | {'retraction', 'clarification'}
        return any(wa[w] for w in only_a - labels) and any(wb[w] for w in only_b - labels)
    return bool(only_a and only_b)


def _same_story(a, b, threshold):
    """Whether two records cover the same event. A wrong match hides a story and a missed one only shows
    it twice, so apart from a shared link this needs headlines that agree, not merely similar ones."""
    ug_a, ug_b = _url_group(a), _url_group(b)
    if ug_a and ug_b and ug_a == ug_b:
        return True
    if a.get('must_show') or b.get('must_show'):
        return False  # an item the reader asked to always see keeps its own place
    if _discriminators_conflict(a, b):
        return False
    follow_up = any(FOLLOW_UP_LABEL_RE.match(str(r.get('title') or '').strip()) for r in (a, b))
    if publisher(a) == publisher(b) and not follow_up and not (_is_repost(a) or _is_repost(b)):
        return False  # one publisher's two links are two items, such as notifications or weekly issues
    if _headlines_disagree(a, b, follow_up):
        return False
    ta, tb = _title_tokens(a), _title_tokens(b)
    if not ta or not tb:
        ta, tb = _tokens(a), _tokens(b)
    shared = ta & tb
    if len(shared) < 3:
        return False
    union = ta | tb
    jaccard = len(shared) / len(union)
    if jaccard >= threshold:
        return True
    # Only allow overlap-coefficient collapse for longer headlines (>= 4 shared content words) respecting threshold
    overlap = len(shared) / min(len(ta), len(tb))
    return len(shared) >= 4 and overlap >= max(threshold, 0.78)


def cluster_stories(records, threshold=0.55):
    """Collapse overlapping coverage across sources and dates (matched against each cluster's primary
    representative to prevent transitive chaining), preferring primary evidence and preserving useful
    alternative links and newer material updates/contradictions."""
    clusters = []
    # Deterministic order: highest originality & relevance first so cluster[0] is the strongest anchor
    for record in sorted(records, key=lambda r: (-(r['_orig']), -(r['_rel']), tie(r))):
        placed = False
        for cluster in clusters:
            if _same_story(record, cluster[0], threshold):
                cluster.append(record)
                placed = True
                break
        if not placed:
            clusters.append([record])

    merged = []
    for cluster in clusters:
        if len(cluster) == 1:
            merged.append(cluster[0])
            continue

        def primary_key(r):
            pub = moment(r)
            return (
                r['_orig'],
                1 if r['_rel_known'] else 0,
                r['_rel'],
                0 if _is_repost(r) else 1,
                -(pub if pub is not None else float('inf')),
                r['key'],
            )
        cluster_sorted = sorted(cluster, key=primary_key, reverse=True)
        primary = dict(cluster_sorted[0])
        alternatives = []
        updates = []
        seen_groups = {_url_group(primary)} - {None}
        latest_update_ts = None
        for other in cluster_sorted[1:]:
            is_upd = _is_update_signal(other, primary)
            if other.get('must_show'):
                primary['must_show'] = True
            url = other.get('url') if isinstance(other.get('url'), str) and other.get('url', '').startswith('https://') else None
            ug = _url_group(other)
            if ug and ug in seen_groups and not is_upd:
                continue
            if ug:
                seen_groups.add(ug)
            raw_title = str(other.get('title') or other.get('line') or '').strip()
            if not raw_title:
                raw_title = ' '.join(str(other.get('text') or '').split())[:120]
            alt_title = raw_title or 'Follow-up'
            alt = {
                'key': other['key'],
                'title': alt_title,
                'url': url,
                'section': other.get('section'),
                'author': other.get('author'),
                'published': other.get('published'),
                'list': other['list'],
                'update': is_upd,
            }
            alternatives.append(alt)
            if is_upd:
                updates.append({'title': alt['title'], 'url': url, 'published': alt['published'], 'section': alt['section']})
                o_ts = moment(other)
                if o_ts is not None and (latest_update_ts is None or o_ts > latest_update_ts):
                    latest_update_ts = o_ts
        # Sort updates first, then newest publication descending, then key
        alternatives.sort(key=lambda a: (not a['update'], a['published'] is None, -(moment(a) or 0), a['key']))
        primary['alternatives'] = alternatives[:5]
        if updates:
            updates.sort(key=lambda u: (u['published'] is None, -(moment(u) or 0), u['title']))
            primary['updates'] = updates[:3]
            if latest_update_ts is not None:
                primary['_latest_update_ts'] = latest_update_ts
        primary['cluster_size'] = len(cluster)
        merged.append(primary)
    return merged


def _author_key(record):
    if record.get('author_id'):
        return str(record['author_id'])
    author = (record.get('author') or '').strip().lower()
    return author if author and author not in ('sample story', 'unnamed feed') else None


def _why_factors(record, mine):
    """Build concise, inspectable leading factors for the feed's Why panel."""
    parts = record['parts']
    weights = mine['weights']
    w_sum = sum(weights.get(k, 0) for k in parts) or 1.0
    contributions = []
    for k, val in parts.items():
        w = weights.get(k, 0)
        if w <= 0:
            continue
        contributions.append((w * val / w_sum, k, val))
    contributions.sort(key=lambda x: (-x[0], x[1]))
    factors = []
    for _, k, val in contributions[:3]:
        if k == 'relevance':
            if record.get('relevance_known', True):
                factors.append(f'relevance {val:.2f}')
            else:
                factors.append(f'relevance unknown (neutral {val:.2f})')
        elif k == 'originality':
            lbl = record.get('originality_label')
            factors.append(f'originality {val:.2f}' + (f' ({lbl})' if lbl else ''))
        elif k == 'information_gain':
            factors.append(f'information gain {val:.2f}')
        elif k == 'freshness':
            age = record.get('age') or {}
            if age.get('basis') == 'updated':
                factors.append(f'updated {age["effective_hours"]:.0f}h ago')
            elif age.get('published_hours') is not None:
                factors.append(f'published {age["published_hours"]:.0f}h ago')
            else:
                factors.append(f'found {age.get("discovery_hours", 0):.0f}h ago (undated)')
        elif k == 'engagement':
            factors.append(f'stream engagement {val:.2f}')
    if not record.get('relevance_known', True) and not any('relevance unknown' in f for f in factors):
        factors.append(f'relevance unknown (neutral {parts["relevance"]:.2f})')
    if record.get('cluster_size', 1) > 1:
        extra = record['cluster_size'] - 1
        upd = len(record.get('updates') or ())
        note = f'collapsed {extra} related report' + ('s' if extra != 1 else '')
        if upd:
            note += f' (+{upd} update' + ('s' if upd != 1 else '') + ')'
        factors.append(note)
    if record.get('diversity_multiplier', 1.0) < 0.999:
        factors.append(f'diversity ×{record["diversity_multiplier"]:.2f}')
    return factors


def _rank_cross_source(posts, now, own):
    """Cross-source personal-value ranking with bounded candidate pool, clustering, MMR information gain and diversity."""
    if not posts:
        return []
    places = engagement(posts)
    prepared = []
    for raw in posts:
        record = dict(raw)
        mine = own[record['list'].split('.')[0]]
        raw_rel = (record.get('scores') or {}).get('relevance')
        rel_known = raw_rel is not None
        rel = float(raw_rel) if rel_known else float(mine['unknown_relevance'])
        orig, orig_label = _originality(record)
        pub_ts = moment(record)
        pub_hours = max(0.0, now - pub_ts) / 3600 if pub_ts is not None else None
        disc_hours = max(0.0, now - record['first_found']) / 3600
        age_hours = pub_hours if pub_hours is not None else disc_hours
        fresh = max(0.0, 1.0 - age_hours / mine['freshness_hours'])
        eng = places[record['key']]
        record['_rel'] = rel
        record['_rel_known'] = rel_known
        record['_orig'] = orig
        record['relevance_known'] = rel_known
        if orig_label:
            record['originality_label'] = orig_label
        record['age'] = {
            'published_hours': round(pub_hours, 1) if pub_hours is not None else None,
            'discovery_hours': round(disc_hours, 1),
            'effective_hours': round(age_hours, 1),
            'basis': 'published' if pub_hours is not None else 'discovered',
        }
        record['_base_parts'] = {'relevance': rel, 'originality': orig, 'freshness': fresh, 'engagement': eng}
        record['_tokens'] = _tokens(record)
        w = mine['weights']
        prelim_w = w['relevance'] + w['originality'] + w['freshness'] + w['engagement'] or 1.0
        record['_prelim'] = (w['relevance'] * rel + w['originality'] * orig +
                             w['freshness'] * fresh + w['engagement'] * eng) / prelim_w
        prepared.append(record)

    # Bound cross-source candidate pool while NEVER dropping explicit must-show obligations
    pool_limit = min(m['candidate_pool'] for m in own.values())
    if len(prepared) > pool_limit:
        must = sorted((r for r in prepared if r.get('must_show')), key=lambda r: (-r['_prelim'], tie(r)))
        rest = sorted((r for r in prepared if not r.get('must_show')), key=lambda r: (-r['_prelim'], tie(r)))
        prepared = must + rest[:max(0, pool_limit - len(must))]

    # Collapse overlapping coverage across sources and dates
    threshold = min(m['cluster_threshold'] for m in own.values())
    remaining = cluster_stories(prepared, threshold=threshold)

    # Refresh freshness for developing stories that received a newer material update/correction
    for rec in remaining:
        upd_ts = rec.pop('_latest_update_ts', None)
        if upd_ts is not None:
            mine = own[rec['list'].split('.')[0]]
            upd_hours = max(0.0, now - upd_ts) / 3600
            if upd_hours < rec['age']['effective_hours']:
                rec['_base_parts'] = dict(rec['_base_parts'], freshness=max(0.0, 1.0 - upd_hours / mine['freshness_hours']))
                rec['age'] = dict(rec['age'], effective_hours=round(upd_hours, 1), basis='updated')

    # Greedy selection: MMR-style nearest-neighbor novelty for information gain + list/author diversity decay
    selected = []
    selected_token_sets = []
    list_counts = {}
    author_counts = {}
    while remaining:
        best_idx = 0
        best_key = None
        best_snapshot = None
        for idx, rec in enumerate(remaining):
            mine = own[rec['list'].split('.')[0]]
            toks = rec['_tokens']
            if toks and selected_token_sets:
                max_sim = max(len(toks & prev) / len(toks) for prev in selected_token_sets)
                novelty = max(0.25, 1.0 - max_sim)
            else:
                novelty = 1.0 if toks else 0.5
            text_len = len(str(rec.get('title') or '').strip()) + len(str(rec.get('text') or '').strip())
            scores = rec.get('scores') or {}
            has_ev = scores.get('evidence')
            ev_max = scores.get('evidence_max') or 2.0
            ev_norm = (float(has_ev) / float(ev_max)) if (has_ev is not None and ev_max > 0) else 0.0
            substance = 1.0 if (text_len >= 80 or (has_ev is not None and ev_norm >= 0.5)) else 0.5
            update_boost = 0.1 if rec.get('updates') else 0.0
            info_gain = round(min(1.0, 0.75 * novelty + 0.25 * substance + update_boost), 3)

            parts = {**rec['_base_parts'], 'information_gain': info_gain}
            w = mine['weights']
            w_sum = sum(w[k] for k in parts) or 1.0
            raw_score = sum(w[k] * parts[k] for k in parts) / w_sum

            l_seen = list_counts.get(rec['list'], 0)
            a_key = _author_key(rec)
            a_seen = author_counts.get(a_key, 0) if a_key else 0
            mult = (mine['repeat_decay'] ** l_seen) * (mine['author_decay'] ** a_seen)
            final_score = round(raw_score * mult, 4)

            cand_key = (-final_score, tie(rec))
            if best_key is None or cand_key < best_key:
                best_idx = idx
                best_key = cand_key
                best_snapshot = (parts, final_score, mult)

        chosen = remaining.pop(best_idx)
        parts, final_score, mult = best_snapshot
        mine = own[chosen['list'].split('.')[0]]
        chosen['parts'] = {k: round(v, 3) for k, v in parts.items()}
        chosen['score'] = final_score
        chosen['diversity_multiplier'] = round(mult, 4)
        chosen['why_factors'] = _why_factors(chosen, mine)
        if chosen['_tokens']:
            selected_token_sets.append(chosen['_tokens'])
        list_counts[chosen['list']] = list_counts.get(chosen['list'], 0) + 1
        a_key = _author_key(chosen)
        if a_key:
            author_counts[a_key] = author_counts.get(a_key, 0) + 1
        for internal in ('_rel', '_rel_known', '_orig', '_base_parts', '_tokens', '_prelim'):
            chosen.pop(internal, None)
        selected.append(chosen)

    # Apply optional max_items final cut while preserving explicit must-shows
    limits = [m['max_items'] for m in own.values() if m.get('max_items') is not None]
    if limits:
        cap = min(limits)
        if len(selected) > cap:
            top_slice = selected[:cap]
            top_keys = {r['key'] for r in top_slice}
            extras = [r for r in selected[cap:] if r.get('must_show') and r['key'] not in top_keys]
            if extras:
                keep_non_must = [r for r in top_slice if not r.get('must_show')]
                drop_n = min(len(extras), len(keep_non_must))
                drop_keys = {r['key'] for r in keep_non_must[-drop_n:]} if drop_n else set()
                selected = [r for r in top_slice if r['key'] not in drop_keys] + extras
            else:
                selected = top_slice
    return selected


def rank(view, records, now, contracts=None):
    """{'pinned': [...], 'ranked': [...]} of records that carry section, needs_you and first_found.
    `contracts` maps a contract id to its contract; each record is scored with its own contract's feed block."""
    own = {c: settings((contracts or {}).get(c)) for c in {r['list'].split('.')[0] for r in records}}
    pinned = sorted((r for r in records if r['needs_you']), key=lambda r: (-r['first_found'], tie(r)))
    posts = [r for r in records if not r['needs_you']]
    if any(m.get('mode') == 'cross_source' for m in own.values()):
        cross_own = {c: settings((contracts or {}).get(c), mode_override='cross_source') for c in own}
        return {'pinned': pinned, 'ranked': _rank_cross_source(posts, now, cross_own)}

    places = engagement(posts)
    for record in posts:
        mine = own[record['list'].split('.')[0]]
        age_hours = max(0.0, now - record['first_found']) / 3600
        parts = {'relevance': (record.get('scores') or {}).get('relevance', 1.0),
                 'freshness': max(0.0, 1 - age_hours / mine['freshness_hours']),
                 'engagement': places[record['key']]}
        record['parts'] = {k: round(v, 3) for k, v in parts.items()}
        record['score'] = sum(mine['weights'][k] * parts[k] for k in parts)
    repeats = {}
    for record in sorted(posts, key=lambda r: (-r['score'], tie(r))):
        day = datetime.fromtimestamp(record['first_found'], timezone.utc).date()
        seen = repeats.get((record['list'], day), 0)
        repeats[(record['list'], day)] = seen + 1
        record['score'] = round(record['score'] * own[record['list'].split('.')[0]]['repeat_decay'] ** seen, 4)
    return {'pinned': pinned, 'ranked': sorted(posts, key=lambda r: (-r['score'], tie(r)))}


def eligible(run_id, view, now, contracts=None, states=None):
    """Gather the pre-ranking eligible records (pinned + rankable candidates) for `view` at `now`."""
    cfg = {s['from'].split('.')[0]: settings((contracts or {}).get(s['from'].split('.')[0])) for s in view['sections']}
    days = {c: m['days'] for c, m in cfg.items()}
    cross_contracts = {c for c, m in cfg.items() if m.get('mode') == 'cross_source'}
    if states is None:
        states = run_states(run_id)
    records = kept(states, view, {c: now - d * 86400 for c, d in days.items()}, now - PIN_DAYS * 86400,
                   cross_contracts=cross_contracts, contracts=contracts)
    return records, states


def order(run_id, view, now, contracts=None, states=None):
    """The feed at `now`: rank() over the eligible records of the run definition's window, plus
    'last_checked', the start of the newest run. Each item is its record plus run, line, section,
    needs_you, first_found and, when ranked, score and parts."""
    records, states = eligible(run_id, view, now, contracts, states=states)
    return {**rank(view, records, now, contracts), 'last_checked': states[-1]['started'] if states else None}


def one_run(view, records, run, now, contracts=None):
    """One run's kept records in the feed's order, for a page that shows a single run (an Artifact)."""
    mine = []
    for record in records:
        if _is_hard_excluded(record):
            continue
        section = section_for(view, record['list'])
        if section:
            mine.append(dict(record, run=run, section=section.get('label'), needs_you=section.get('layout') == 'box',
                             first_found=now, must_show=_is_must_show(record)))
    return {**rank(view, mine, now, contracts), 'last_checked': now}


def plain(posts, view):
    """Newest run first. Rotate actual lists in view order, keeping their internal order."""
    sections = {section['from']: i for i, section in enumerate(view['sections'])}

    def position(name):
        section = section_for(view, name)
        return (sections[section['from']], name)

    lists = sorted({r['list'] for r in posts}, key=position)
    out = []
    for run in sorted({r['run'] for r in posts}, reverse=True):
        queues = [deque(r for r in posts if r['run'] == run and r['list'] == name) for name in lists]
        while any(queues):
            out.extend(queue.popleft() for queue in queues if queue)
    return out


def row(n, record, now):
    age = max(0, now - record['first_found']) / 3600
    title = record.get('line') or record.get('title') or (record.get('text') or '')[:120]
    extra = f'  [{", ".join(record["why_factors"])}]' if record.get('why_factors') else ''
    return f'{n:>2}. {record["score"]:.3f}  {(record.get("section") or "")[:16]:<16}  {age:>3.0f}h  {title}{extra}'


def top(run_id, view_id=None, count=20, now=None):
    now = time.time() if now is None else now
    run = contract_api.load('run', run_id)
    view = contract_api.load('view', view_id or run['view'])
    feed = order(run_id, view, now, {c: contract_api.load('contract', c) for c in run['contracts']})
    out = [f'{len(feed["ranked"])} posts in the window, {len(feed["pinned"])} pinned on top (not ranked).', '',
           'By the score:']
    out += [row(n, r, now) for n, r in enumerate(feed['ranked'][:count], 1)]
    out += ['', 'Newest run first, lists taking turns:']
    out += [row(n, r, now) for n, r in enumerate(plain(feed['ranked'], view)[:count], 1)]
    return '\n'.join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('command', choices=['top'])
    parser.add_argument('--run', required=True, help='an installed run id')
    parser.add_argument('--view', help='an installed view id; its sections name the feed\'s lists (default: the run\'s view)')
    parser.add_argument('--count', type=int, default=20, help='how many items of each order to print')
    args = parser.parse_args()
    try:
        print(top(args.run, args.view, args.count))
    except (ValueError, OSError, KeyError, TypeError) as error:
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
