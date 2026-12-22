"""Cross-source ranking: the feed's order when a contract sets `feed.mode` to `cross_source`.

ranking.py gathers the candidates and orders the feed as every reader gets it by default; this
module is the opt-in order. It compares a bounded pool across sources (kept items and public
survivors of a stream's cut; never hard exclusions or private rejects), scores relevance,
originality, information gain, publication-age freshness and engagement, collapses overlapping
coverage of one story while preferring primary evidence and keeping alternative links and newer
updates or contradictions, applies list and author diversity decay, and explains the leading
factors. No model call, no network, and nothing here reads labels, card states or clicks.
"""
from pathlib import Path
import re
import sys
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling helpers, also when loaded by path
import ranking  # noqa: E402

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
ORDINALS = {'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'}
ROLE_MARKERS = {'sues', 'sued', 'buys', 'beats', 'defeats', 'accuses', 'pays', 'to', 'from'}
SHORT_ACTIONS = {'votes', 'wins', 'resigns', 'retires', 'withdraws', 'reopens', 'closes', 'strikes'}
LOCATION_WORDS = {'at', 'beside', 'near', 'opposite', 'along', 'outside', 'inside'}
PASSIVE_PURCHASE = re.compile(
    r'^(.+?) (?:(?:is|was|has been) )?(?:acquired|bought) by (.+?)( (?:in|for|with|on|after)\b.*)?$', re.I)
DEFAULT_EVIDENCE_LABELS = ('Echo', 'Claim', 'First-hand')
# One amount written several ways: $400M, US$400 million, $400m, €1.5bn. Compared, never shown.
AMOUNT_RE = re.compile(r'(?:\b(us|a|c|hk|s)\$|\$|€|£)\s?(\d+(?:[.,]\d+)?)\s?(million|billion|thousand|mn|bn|m|b|k)?\b', re.I)
AMOUNT_UNITS = {'million': 'm', 'mn': 'm', 'm': 'm', 'billion': 'b', 'bn': 'b', 'b': 'b', 'thousand': 'k', 'k': 'k'}


def canonical_url(url):
    """Normalize an https URL for cross-source duplicate detection, preserving semantic query parameters."""
    if not isinstance(url, str) or not url.startswith(('https://', 'http://')):
        return None
    parts = urlsplit(url.strip())  # one page over http and https is one page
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
    authority = host if port in (None, 80, 443) else f'{host}:{port}'  # another port is another site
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


def _title_tokens(title):
    return {t for t in TOKEN_RE.findall(str(title or '').lower()) if t not in STOP_WORDS and not t.isdigit()}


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


def is_update_signal(record, primary):
    """Detect newer material updates, corrections or contradictory reports relative to `primary`.
    Mere echoes, reposts, same-URL shares and older items never qualify as developing-story updates."""
    if _is_repost(record):
        return False
    ug_r, ug_p = url_group(record), url_group(primary)
    if ug_r and ug_p and ug_r == ug_p:
        return False
    p_ts, r_ts = ranking.moment(primary), ranking.moment(record)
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
        novel_title = _title_tokens(_match_title(record)) - _title_tokens(_match_title(primary))
        if len(novel_title) >= 2 and (record.get('_orig', 0.5) >= 0.5 or is_primary_domain(record)):
            return True
    return False


def url_group(record):
    if record.get('url_group'):
        return record['url_group']
    return canonical_url(record.get('url'))


def publisher(record):
    """Who published the record: its site, or its list when it has no link."""
    if record.get('publisher'):
        return record['publisher']
    host = (urlsplit(record.get('url') or '').hostname or '').lower().removeprefix('www.')
    return host or 'list:' + record['list']


def _match_title(record):
    """Compare wording without changing what the reader sees. Preserve the parties and deal terms."""
    title = ' '.join(str(record.get('title') or '').split())
    purchase = PASSIVE_PURCHASE.match(title)
    if purchase:
        target, buyer, terms = purchase.groups()
        title = f'{buyer} buys {target}{terms or ""}'
    title = re.sub(r'\bacquires\b', 'buys', title, flags=re.I)
    title = AMOUNT_RE.sub(_amount, title)
    return re.sub(r'\b(council|senate|parliament|assembly|board) backs\b(?! up\b)', r'\1 approves', title, flags=re.I)


def _amount(match):
    prefix, number, unit = match.groups()
    currency = {'€': 'eur', '£': 'gbp'}.get(match.group(0)[0], (prefix or 'us').lower() + 'd')
    return f'{currency}{number.replace(",", ".")}{AMOUNT_UNITS.get((unit or "").lower(), "")}'


class _Headline:
    """Comparison features computed once per candidate, kept only for this ranking pass."""
    def __init__(self, record):
        self.record = record
        self.url = url_group(record)
        self.discs = _discriminators(record)
        title = str(record.get('title') or '').strip()
        self.follow_up = bool(FOLLOW_UP_LABEL_RE.match(title))
        normalized = _match_title(record)
        self.tokens = _title_tokens(normalized)
        raw = normalized or str(record.get('text') or '')[:240]
        words = re.findall(r'\w+', re.sub(r"n['’]t\b", ' not', raw))
        self.sequence = [w.lower() for w in words]
        self.names = {w.lower() for w in words if w[0].isupper()}
        self.content = set(self.sequence) - ((STOP_WORDS | SMALL_WORDS) - NEGATIONS)
        self.ordinals = {w for w in self.content if w in ORDINALS or re.fullmatch(r'\d+(?:st|nd|rd|th)', w)}


def _reversed_roles(a, b):
    """Shared words crossing a directional verb or preposition in both directions swap the participants."""
    for marker in ROLE_MARKERS.intersection(a, b):
        i, j = a.index(marker), b.index(marker)
        left_a, right_a = set(a[:i]), set(a[i + 1:])
        left_b, right_b = set(b[:j]), set(b[j + 1:])
        # A word on both sides (e.g. "the") carries no directional information.
        if (left_a - right_a) & (right_b - left_b) and (left_b - right_b) & (right_a - left_a):
            return True
    return False


def _headlines_disagree(a, b, follow_up):
    """Guard against different events even when the titles have nearly identical vocabularies.
    A labelled follow-up may reword the story, but cannot substitute a different name."""
    wa, wb = a.content, b.content
    if bool(NEGATIONS & wa) != bool(NEGATIONS & wb):
        return not follow_up
    only_a, only_b = wa - wb, wb - wa
    if follow_up:
        labels = set(UPDATE_CUES) | {'retraction', 'clarification'}
        return bool((only_a - labels) & a.names and (only_b - labels) & b.names)
    return (bool(only_a and only_b) or a.ordinals != b.ordinals or
            _reversed_roles(a.sequence, b.sequence))


def _short_event(a, b):
    """An identical name and event verb can stand alone for a day. Generic headings cannot."""
    if not a.tokens or not b.tokens or len(a.sequence) != 2 or a.sequence != b.sequence:
        return False
    name, action = a.sequence
    if name not in a.names & b.names or action not in SHORT_ACTIONS:
        return False
    times = [ranking.moment(h.record) or h.record.get('first_found') for h in (a, b)]
    return None not in times and abs(times[0] - times[1]) <= 86400


def same_story(a, b, threshold):
    """Whether two records cover the same event. A wrong match hides a story and a missed one only shows
    it twice, so apart from a shared link this needs headlines that agree, not merely similar ones."""
    return _matches(_Headline(a), _Headline(b), threshold)


def _matches(a, b, threshold):
    if a.url and a.url == b.url:
        return True
    if a.record.get('must_show') or b.record.get('must_show'):
        return False  # an item the reader asked to always see keeps its own place
    if any(a.discs[k] != b.discs[k] for k in a.discs.keys() & b.discs.keys()):
        return False
    follow_up = a.follow_up or b.follow_up
    if (not follow_up and publisher(a.record) == publisher(b.record)
            and not (_is_repost(a.record) or _is_repost(b.record))):
        return False  # one publisher's two links are two items, such as notifications or weekly issues
    if _headlines_disagree(a, b, follow_up):
        return False
    ta, tb = a.tokens, b.tokens
    if not ta or not tb:
        ta, tb = _tokens(a.record), _tokens(b.record)
    shared = ta & tb
    if len(shared) < 3:
        return len(shared) == 2 and _short_event(a, b)
    if len(shared) == 3 and not follow_up:
        short, long = sorted((a.sequence, b.sequence), key=len)
        if long[:len(short)] == short and len(long) > len(short):
            extra = long[len(short):]
            if {'and', 'but', 'then'} & set(extra) or extra[0] in {'next', 'last', 'again'}:
                return False
            if extra[0] in LOCATION_WORDS and len(extra) > 1:
                # Count a trailing location as one additional detail even for a multi-word place.
                return len(shared) / (len(shared) + 1) >= threshold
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
    alternative links and newer material updates/contradictions. `threshold` is a number, or a function of a record
    where contracts differ; then two records merge only when both contracts agree."""
    limit = threshold if callable(threshold) else lambda record: threshold
    clusters = []
    # Deterministic order: highest originality & relevance first so cluster[0] is the strongest anchor
    for record in sorted(records, key=lambda r: (-(r['_orig']), -(r['_rel']), ranking.tie(r))):
        placed = False
        headline = _Headline(record)
        for anchor, cluster in clusters:
            if _matches(headline, anchor, max(limit(record), limit(anchor.record))):
                cluster.append(record)
                placed = True
                break
        if not placed:
            clusters.append((headline, [record]))

    merged = []
    for _, cluster in clusters:
        if len(cluster) == 1:
            merged.append(cluster[0])
            continue

        def primary_key(r):
            pub = ranking.moment(r)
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
        seen_groups = {url_group(primary)} - {None}
        latest_update_ts = None
        for other in cluster_sorted[1:]:
            is_upd = is_update_signal(other, primary)
            if other.get('must_show'):
                primary['must_show'] = True
            url = other.get('url') if isinstance(other.get('url'), str) and other.get('url', '').startswith('https://') else None
            ug = url_group(other)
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
                o_ts = ranking.moment(other)
                if o_ts is not None and (latest_update_ts is None or o_ts > latest_update_ts):
                    latest_update_ts = o_ts
        # Sort updates first, then newest publication descending, then key
        alternatives.sort(key=lambda a: (not a['update'], a['published'] is None, -(ranking.moment(a) or 0), a['key']))
        primary['alternatives'] = alternatives[:5]
        if updates:
            updates.sort(key=lambda u: (u['published'] is None, -(ranking.moment(u) or 0), u['title']))
            primary['updates'] = updates[:3]
            if latest_update_ts is not None:
                primary['_latest_update_ts'] = latest_update_ts
        primary['cluster_size'] = len(cluster)
        merged.append(primary)
    return merged


def author_key(record):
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


def rank(posts, now, own):
    """Cross-source personal-value ranking with bounded candidate pool, clustering, MMR information gain and diversity."""
    if not posts:
        return []
    places = ranking.engagement(posts)
    prepared = []
    for raw in posts:
        record = dict(raw)
        mine = own[record['list'].split('.')[0]]
        raw_rel = (record.get('scores') or {}).get('relevance')
        rel_known = raw_rel is not None
        rel = float(raw_rel) if rel_known else float(mine['unknown_relevance'])
        orig, orig_label = _originality(record)
        pub_ts = ranking.moment(record)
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
    # Each contract's limits hold for its own records only.
    for cid, mine in own.items():
        theirs = [r for r in prepared if r['list'].split('.')[0] == cid]
        if len(theirs) > mine['candidate_pool']:
            must = [r for r in theirs if r.get('must_show')]
            rest = sorted((r for r in theirs if not r.get('must_show')), key=lambda r: (-r['_prelim'], ranking.tie(r)))
            out = {id(r) for r in rest[max(0, mine['candidate_pool'] - len(must)):]}
            prepared = [r for r in prepared if id(r) not in out]

    # Collapse overlapping coverage across sources and dates
    remaining = cluster_stories(prepared, threshold=lambda r: own[r['list'].split('.')[0]]['cluster_threshold'])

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
            a_key = author_key(rec)
            a_seen = author_counts.get(a_key, 0) if a_key else 0
            mult = (mine['repeat_decay'] ** l_seen) * (mine['author_decay'] ** a_seen)
            final_score = round(raw_score * mult, 4)

            cand_key = (-final_score, ranking.tie(rec))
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
        a_key = author_key(chosen)
        if a_key:
            author_counts[a_key] = author_counts.get(a_key, 0) + 1
        for internal in ('_rel', '_rel_known', '_orig', '_base_parts', '_tokens', '_prelim'):
            chosen.pop(internal, None)
        selected.append(chosen)

    # Apply optional max_items final cut while preserving explicit must-shows
    dropped = set()
    for cid, mine in own.items():
        cap, theirs = mine.get('max_items'), [r for r in selected if r['list'].split('.')[0] == cid]
        if cap is not None and len(theirs) > cap:
            must = sum(1 for r in theirs if r.get('must_show'))
            rest = [r for r in theirs if not r.get('must_show')]
            dropped |= {id(r) for r in rest[max(0, cap - must):]}
    return [r for r in selected if id(r) not in dropped]
