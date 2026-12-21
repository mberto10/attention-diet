"""Cross-source personal-value ranking, story clustering, Why factors and benchmark candidate arm (MB90-4134, MB90-4153)."""
import copy
from datetime import datetime, timezone
import unittest

from helpers import NOW, ROOT, Homes, common, contract_api, views
import benchmark
import contract_view
import cross_source
import history  # noqa: E402
import ranking
import interfaces

HOUR = 3600
VIEW = {
    'id': 'feed',
    'title': 'Feed',
    'template': 'custom',
    'template_path': 'plugin:feed',
    'target': 'server',
    'sections': [
        {'from': 'c.mail.inbox', 'label': 'Needs you', 'layout': 'box'},
        {'from': 'c.blogs.posts', 'label': 'Blogs'},
        {'from': 'c.social.feed', 'label': 'Social'},
        {'from': 'c.news.web', 'label': 'Web'},
    ],
}
CS_CONTRACT = {
    'id': 'c',
    'revision': 1,
    'feed': {'mode': 'cross_source', 'days': 5},
    'coverage_threads': {
        'mail': {'source': 'gmail', 'lists': {'inbox': {'keep': 'every_post'}}},
        'blogs': {'source': 'feed', 'lists': {'posts': {'classify': 'main', 'keep': {'top': 3}}}},
        'social': {'source': 'feed', 'lists': {'feed': {'classify': 'main', 'keep': {'top': 3}}}},
        'news': {'source': 'feed', 'lists': {'web': {'keep': 'every_post'}}},
    },
}


def iso_ago(hours):
    return datetime.fromtimestamp(NOW - hours * HOUR, timezone.utc).isoformat()


def rec(key, list_key, title, *, text='', url=None, author=None, relevance=0.8, evidence=None,
        likes=None, published_ago=2, kept=True, held=None, excluded_by=None, sorted_rule=None, reason='Matches topic'):
    scores = None
    if relevance is not None or evidence is not None or excluded_by:
        scores = {}
        if relevance is not None:
            scores['relevance'] = relevance
        if evidence is not None:
            scores['evidence'] = evidence
        if excluded_by:
            scores['excluded_by'] = list(excluded_by)
    return {
        'key': key, 'list': list_key, 'title': title, 'text': text or title,
        'url': url, 'author': author,
        'published': iso_ago(published_ago) if published_ago is not None else None,
        'kept': kept, 'held': held, 'sorted': sorted_rule, 'reason': reason,
        'scores': scores,
        'engagement': {'likes': likes} if likes is not None else None,
        'service': 'feed',
    }


class CrossSourceRankingTests(Homes):
    def add_run(self, hours_ago, records, run='morning', contract=None):
        started = NOW - hours_ago * HOUR
        lists = {}
        for r in records:
            lists.setdefault(r['list'], {'records': []})['records'].append(r)
        name = f'{int(started)}-{len(list((self.state / "runs").glob("*")))}-{run}'
        common.write_json(self.state / 'runs' / name / 'state.json', {
            'run': {'id': run}, 'test': False, 'started': started, 'rendered': True,
            'lists': lists, 'lines': {}, 'contracts': {'c': contract or CS_CONTRACT},
            'sources': {
                'feed': {'content': 'public_posts'},
                'gmail': {'content': 'private_communication'},
            },
        })
        return name

    def test_candidate_pool_rescues_borderline_respects_exclusions_pins_and_must_shows(self):
        self.add_run(1, [
            rec('pin-1', 'c.mail.inbox', 'Please approve budget', relevance=None, reason='Every post from this list'),
            rec('borderline-gem', 'c.blogs.posts', 'Deep benchmark of SQLite WAL concurrency',
                text='Full measurements and reproducible scripts across 8 workloads.',
                relevance=0.93, evidence=2.0, kept=False, held='Below the cut of its list'),
            rec('weak-survivor', 'c.social.feed', 'Quick link share',
                text='Check this out', relevance=0.55, evidence=0.0, likes=5000, kept=True),
            rec('hard-excluded', 'c.blogs.posts', 'Crypto giveaway mega thread',
                relevance=0.99, evidence=2.0, kept=False, held='Excluded', excluded_by=['giveaways']),
            rec('must-show-rule', 'c.news.web', 'Board memo from regulator',
                relevance=None, kept=True, sorted_rule='regulator', reason='Kept by rule regulator'),
        ])
        contract = {**CS_CONTRACT, 'feed': {**CS_CONTRACT['feed'], 'max_items': 2}}
        out = ranking.order('morning', VIEW, NOW, {'c': contract})
        self.assertEqual([r['key'] for r in out['pinned']], ['pin-1'])
        ranked_keys = [r['key'] for r in out['ranked']]
        self.assertNotIn('hard-excluded', ranked_keys)
        self.assertIn('borderline-gem', ranked_keys)
        self.assertIn('must-show-rule', ranked_keys)
        self.assertEqual(ranked_keys[0], 'borderline-gem')  # original first-hand gem beats viral echo
        # Rescued item gets an honest promotion reason (not "Below the best N")
        self.assertIn('Promoted into cross-source pool', out['ranked'][0]['reason'])

    def test_private_borderline_is_never_rescued_and_kept_is_not_overwritten_by_borderline(self):
        priv_contract = {
            **CS_CONTRACT,
            'coverage_threads': {
                **CS_CONTRACT['coverage_threads'],
                'notes': {'source': 'gmail', 'lists': {'updates': {'classify': 'main', 'keep': {'top': 1}}}},
            },
        }
        view = {**VIEW, 'sections': [*VIEW['sections'], {'from': 'c.notes.updates', 'label': 'Private Notes'}]}
        self.add_run(2, [
            rec('kept-first', 'c.blogs.posts', 'Kept on first run', relevance=0.9, evidence=2.0, kept=True),
            rec('private-miss', 'c.notes.updates', 'Private borderline email', relevance=0.95, kept=False, held='Below the cut of its list'),
        ])
        self.add_run(1, [
            rec('kept-first', 'c.blogs.posts', 'Kept on first run', relevance=0.9, evidence=2.0, kept=False, held='Below the cut of its list'),
        ])
        out = ranking.order('morning', view, NOW, {'c': priv_contract})
        keys = [r['key'] for r in out['ranked']]
        self.assertNotIn('private-miss', keys)
        self.assertIn('kept-first', keys)
        self.assertTrue(next(r for r in out['ranked'] if r['key'] == 'kept-first')['kept'])

    def test_unknown_relevance_is_explicit_and_publication_age_differs_from_discovery(self):
        self.add_run(1, [
            rec('unscored-fresh', 'c.news.web', 'Unscored fresh release post with details',
                text='Detailed engineering breakdown written directly by the maintainer team with benchmarks and lessons.',
                relevance=None, published_ago=1, reason='Every post from this list'),
            rec('scored-fresh', 'c.blogs.posts', 'High relevance fresh primary measurement',
                text='First-hand latency measurements and reproduction repo for storage engine.',
                relevance=0.92, evidence=2.0, published_ago=1),
            rec('stale-repost', 'c.social.feed', 'RT @someone: Ten day old post rediscovered today',
                text='RT @someone old news resurfacing now', relevance=0.85, evidence=0.0, likes=2000, published_ago=240),
        ])
        out = ranking.order('morning', VIEW, NOW, {'c': CS_CONTRACT})
        by_key = {r['key']: r for r in out['ranked']}

        # Unknown relevance uses explicit 0.5 prior, NOT 1.0
        self.assertFalse(by_key['unscored-fresh']['relevance_known'])
        self.assertEqual(by_key['unscored-fresh']['parts']['relevance'], 0.5)
        self.assertTrue(any('relevance unknown' in f for f in by_key['unscored-fresh']['why_factors']))

        # Stale article discovered 1h ago gets 0.0 publication freshness, not discovery freshness
        self.assertEqual(by_key['stale-repost']['age']['basis'], 'published')
        self.assertGreater(by_key['stale-repost']['age']['published_hours'], 200)
        self.assertLess(by_key['stale-repost']['age']['discovery_hours'], 2)
        self.assertEqual(by_key['stale-repost']['parts']['freshness'], 0.0)

        # Fresh first-hand beats unscored and stale viral repost
        self.assertEqual(out['ranked'][0]['key'], 'scored-fresh')
        self.assertEqual(out['ranked'][-1]['key'], 'stale-repost')

    def test_another_port_or_a_search_is_another_page(self):
        same = cross_source.canonical_url
        self.assertNotEqual(same('https://example.com:8443/post'), same('https://example.com/post'))
        self.assertEqual(same('https://example.com:443/post'), same('https://www.example.com/post/'))
        self.assertNotEqual(same('https://example.com/find?s=agents'), same('https://example.com/find?s=memory'))
        self.assertEqual(same('https://x.com/a/status/1?s=20&t=abc'), same('https://x.com/a/status/1'))

    def test_cross_source_clustering_prefers_primary_preserves_updates_and_separates_versions(self):
        # Day 1: original primary post + popular repost across sources
        self.add_run(36, [
            rec('primary', 'c.blogs.posts', 'Acme ships local SQLite full-text search engine',
                text='We built a fast local SQLite search index with full benchmarks and open source code.',
                url='https://acme.example.org/blog/sqlite-search', author='Ada',
                relevance=0.88, evidence=2.0, likes=12, published_ago=36),
            rec('viral-echo', 'c.social.feed', 'Acme ships local SQLite full-text search engine',
                text='RT @someone huge launch! Check out Acme SQLite search engine.',
                url='https://acme.example.org/blog/sqlite-search?utm_source=social', author='HypeBot',
                relevance=0.88, evidence=0.0, likes=4500, published_ago=35),
        ])
        # Day 2: later material correction + distinct release version (v2.2 vs v2.1)
        self.add_run(2, [
            rec('correction', 'c.news.web', 'Correction: Acme local SQLite full-text search engine benchmark updated',
                text='Correction: the earlier SQLite benchmark omitted warm-cache timings; revised numbers attached.',
                url='https://news.example.org/acme-sqlite-correction', author='Editor',
                relevance=0.86, evidence=1.0, published_ago=2),
            rec('rel-21', 'c.blogs.posts', 'PyLib v2.1 release notes and migration guide',
                text='PyLib v2.1 adds async connection pooling.',
                url='https://pylib.example.org/releases/2.1', author='Maintainer',
                relevance=0.8, evidence=2.0, published_ago=10),
            rec('rel-22', 'c.blogs.posts', 'PyLib v2.2 release notes and migration guide',
                text='PyLib v2.2 fixes TLS handshake regression.',
                url='https://pylib.example.org/releases/2.2', author='Maintainer',
                relevance=0.8, evidence=2.0, published_ago=2),
        ])
        out = ranking.order('morning', VIEW, NOW, {'c': CS_CONTRACT})
        keys = [r['key'] for r in out['ranked']]
        # Primary story won over viral-echo and collapsed correction into one account with update + alternate link
        self.assertIn('primary', keys)
        self.assertNotIn('viral-echo', keys)
        self.assertNotIn('correction', keys)
        # Distinct versions stay separate!
        self.assertIn('rel-21', keys)
        self.assertIn('rel-22', keys)

        story = next(r for r in out['ranked'] if r['key'] == 'primary')
        self.assertEqual(story['cluster_size'], 3)
        self.assertTrue(story['updates'])
        self.assertIn('Correction', story['updates'][0]['title'])
        self.assertTrue(any(alt['url'] == 'https://news.example.org/acme-sqlite-correction' for alt in story['alternatives']))
        self.assertTrue(any('collapsed 2 related reports (+1 update)' in f for f in story['why_factors']))

        # Distinct versions, integer model editions, quarters and semantic query params stay separate!
        self.assertFalse(cross_source.same_story(
            rec('m1', 'c.blogs.posts', 'Claude 4 benchmarks and pricing breakdown'),
            rec('m2', 'c.blogs.posts', 'Claude 5 benchmarks and pricing breakdown'),
            0.55,
        ))
        self.assertFalse(cross_source.same_story(
            rec('q1', 'c.blogs.posts', 'Q1 2026 cloud revenue report'),
            rec('q2', 'c.blogs.posts', 'Q2 2026 cloud revenue report'),
            0.55,
        ))
        self.assertFalse(cross_source.same_story(
            rec('s1', 'c.blogs.posts', 'OpenAI releases new model'),
            rec('s2', 'c.blogs.posts', 'OpenAI releases audio model benchmark for voice agent developers'),
            0.55,
        ))
        self.assertNotEqual(
            cross_source.canonical_url('https://example.org/release?ref=v1'),
            cross_source.canonical_url('https://example.org/release?ref=v2'),
        )

        # Contradictory evidence is detected immediately (<12h) and older posts are NEVER flagged as updates;
        # a newer correction refreshes the cluster's freshness!
        primary_story = rec('p0', 'c.blogs.posts', 'Acme 10x faster database engine claims', published_ago=70)
        contradiction = rec('p1', 'c.news.web', 'Independent test disputes Acme 10x faster database engine claims',
                            published_ago=2, url=None)  # URL-less update
        older_post = rec('p_old', 'c.blogs.posts', 'Fixed bug in earlier Acme 10x faster database engine claims',
                         published_ago=90)
        self.assertTrue(cross_source.is_update_signal(contradiction, primary_story))
        self.assertFalse(cross_source.is_update_signal(older_post, primary_story))
        fresh_check = ranking.rank(VIEW, [
            dict(primary_story, section='Blogs', needs_you=False, first_found=NOW - 70 * HOUR),
            dict(contradiction, section='Web', needs_you=False, first_found=NOW - 2 * HOUR),
        ], NOW, {'c': CS_CONTRACT})['ranked']
        self.assertEqual(len(fresh_check), 1)
        self.assertEqual(fresh_check[0]['age']['basis'], 'updated')
        self.assertGreater(fresh_check[0]['parts']['freshness'], 0.9)

        # Feed block exposes why_factors, updates and alternatives cleanly
        block = views.feed_block(VIEW, out, {}, {'labels': 'server'}, datetime.fromtimestamp(NOW, timezone.utc))
        card = next(item for item in block['feed'] if item['key'] == 'primary')
        self.assertIn('why_factors', card)
        self.assertIn('alternatives', card)
        self.assertIn('updates', card)

        # Feed template safely guards URL-less updates and benchmark template labels cross_source
        feed_html = interfaces.template_text(ROOT / 'interfaces/feed/template.html')
        self.assertIn('u.url && String(u.url).indexOf("https://") === 0', feed_html)
        bench_html = (ROOT / 'interfaces/benchmark/template.html').read_text()
        self.assertIn("cross_source:'Cross-source'", bench_html)
        self.assertIn('r.cross_source_vs', bench_html)

    def test_repeated_authors_across_lists_and_days_are_decayed(self):
        self.add_run(24, [
            rec('a1', 'c.blogs.posts', 'Compiler pass design for local WASM modules',
                text='Detailed compiler pass notes for WASM.', author='Prolific Author', relevance=0.9, evidence=2.0, published_ago=24),
        ])
        self.add_run(1, [
            rec('a2', 'c.social.feed', 'Memory layout tricks for GPU kernels',
                text='Detailed memory layout benchmarks for GPU kernels.', author='Prolific Author', relevance=0.9, evidence=2.0, published_ago=1),
            rec('other', 'c.news.web', 'Distributed consensus failure study in production',
                text='Full postmortem of consensus bug with traces.', author='Different Author', relevance=0.9, evidence=2.0, published_ago=1),
        ])
        out = ranking.order('morning', VIEW, NOW, {'c': CS_CONTRACT})
        by_key = {r['key']: r for r in out['ranked']}
        # Second post by Prolific Author gets author_decay even across different lists and days
        author_posts = [r for r in out['ranked'] if r['author'] == 'Prolific Author']
        self.assertEqual(len(author_posts), 2)
        self.assertLess(author_posts[1]['diversity_multiplier'], 0.9)
        self.assertGreater(by_key['other']['score'], author_posts[1]['score'])

    def test_benchmark_supports_cross_source_candidate_arm_on_fixture(self):
        fixture = common.read_json(ROOT / 'evals/feed/fixture.json')
        bundle = benchmark.freeze(fixture['states'], fixture['view'], days=3, holdout=1, candidate='cross_source')
        self.assertEqual(bundle['methods'], ['ranked', 'newest', 'rotation', 'cross_source'])
        for split in ('review', 'holdout'):
            for case in bundle[split]:
                self.assertIn('cross_source', case['orders'])
                # Exact replay fidelity for BOTH baseline ranked AND cross_source!
                self.assertEqual(benchmark.replay(case), case['orders']['ranked'], case['day'])
                self.assertEqual(benchmark.replay(case, mode='cross_source'), case['orders']['cross_source'], case['day'])
                # Miss controls remain populated
                self.assertEqual(len(case['held']), 2)
        case = bundle['review'][0]
        # Story-group missed_essentials: collapsing an essential duplicate into its primary is not penalized
        ids = benchmark.review_ids(case)
        top_cs = case['orders']['cross_source'][:10]
        first, other = ids[0], ids[1]
        votes = {k: {'key': k, 'grade': 'worth', 'discovery': False, 'same_as': None} for k in ids}
        in_cs = next(k for k in ids if k in top_cs)
        out_cs = next((k for k in ids if k not in top_cs and ids.index(k) > ids.index(in_cs)), None)
        if out_cs:
            votes[in_cs] = {'key': in_cs, 'grade': 'essential', 'discovery': False, 'same_as': None}
            votes[out_cs] = {'key': out_cs, 'grade': 'essential', 'discovery': False, 'same_as': in_cs}
            day_rep = benchmark.day_report(case, votes)
            self.assertEqual(day_rep['methods']['cross_source']['missed_essentials'], 0)
        rep = benchmark.report(bundle, 'review', {case['day']: votes})
        self.assertIn('cross_source_vs', rep)
        self.assertIn('ranked', rep['cross_source_vs'])

    def test_mere_echoes_never_trigger_updates_or_reset_age_and_update_numbers_merge(self):
        # 1) Postmortem/fix story with a same-URL RT echo must NOT reset age or leak tracking URL
        postmortem = rec(
            'pm1', 'c.blogs.posts', 'Postmortem: Acme database outage fixed',
            text='Full timeline of how the Acme database outage happened and was fixed.',
            url='https://acme.example.org/postmortem', relevance=0.9, evidence=2.0, published_ago=60,
        )
        rt_same = rec(
            'pm_rt', 'c.social.feed', 'RT @someone Postmortem: Acme database outage fixed',
            text='RT @someone wild read on the Acme database outage fixed today by ops team.',
            url='https://acme.example.org/postmortem?utm_source=x', relevance=0.7, evidence=0.0, published_ago=1,
        )
        self.assertFalse(cross_source.is_update_signal(rt_same, postmortem))
        res1 = ranking.rank(VIEW, [
            dict(postmortem, section='Blogs', needs_you=False, first_found=NOW - 60 * HOUR),
            dict(rt_same, section='Social', needs_you=False, first_found=NOW - 1 * HOUR),
        ], NOW, {'c': CS_CONTRACT})['ranked']
        self.assertEqual(len(res1), 1)
        self.assertNotIn('updates', res1[0])
        self.assertEqual(res1[0]['age']['basis'], 'published')
        self.assertGreater(res1[0]['age']['effective_hours'], 55.0)
        self.assertEqual(res1[0]['alternatives'], [])

        # 2) >12h later repost with generic commentary must NOT trigger update or reset age
        orig = rec(
            's1', 'c.blogs.posts', 'Acme ships local SQLite full-text search engine',
            text='Architecture details and benchmarks for our local SQLite full-text search engine.',
            url='https://acme.example.org/sqlite-fts', relevance=0.9, evidence=2.0, published_ago=60,
        )
        rt_blur = rec(
            's1_rt', 'c.social.feed', 'RT @hypebot Acme ships local SQLite full-text search engine',
            text='RT @hypebot absolutely incredible engineering work everyone should bookmark immediately.',
            url='https://social.example.org/post/999', relevance=0.6, evidence=0.0, published_ago=1,
        )
        self.assertFalse(cross_source.is_update_signal(rt_blur, orig))
        res2 = ranking.rank(VIEW, [
            dict(orig, section='Blogs', needs_you=False, first_found=NOW - 60 * HOUR),
            dict(rt_blur, section='Social', needs_you=False, first_found=NOW - 1 * HOUR),
        ], NOW, {'c': CS_CONTRACT})['ranked']
        self.assertEqual(len(res2), 1)
        self.assertNotIn('updates', res2[0])
        self.assertGreater(res2[0]['age']['effective_hours'], 55.0)

        # 3) Developing story "Update 1:" vs "Update 2:" collapses cleanly without version false split
        u1 = rec(
            'u1', 'c.blogs.posts', 'Update 1: Acme cloud storage outage ongoing',
            text='Investigating elevated error rates across European storage nodes.',
            url='https://status.acme.example.org/outage-1', relevance=0.9, evidence=2.0, published_ago=20,
        )
        u2 = rec(
            'u2', 'c.news.web', 'Update 2: Acme cloud storage outage resolved',
            text='Root cause patched and service fully restored across European storage nodes.',
            url='https://status.acme.example.org/outage-2', relevance=0.85, evidence=1.8, published_ago=1,
        )
        self.assertTrue(cross_source.same_story(u1, u2, 0.55))

    def test_benchmark_replay_matches_rescued_cluster_update_and_native_cross_source_contract(self):
        # Case A: candidate='cross_source' where a rescued borderline item collapses as a newer update
        legacy_contract = copy.deepcopy(CS_CONTRACT)
        legacy_contract['feed'] = {'days': 5}
        legacy_contract['coverage_threads']['blogs']['lists']['posts']['keep'] = {'top': 1, 'min': 0.5}
        self.add_run(1, [
            rec('p_old', 'c.blogs.posts', 'Acme 10x faster database engine claims',
                text='Benchmarks claim 10x faster queries on Acme database engine.',
                url='https://acme.example.org/db', relevance=0.9, evidence=2.0, published_ago=70),
            rec('p_other', 'c.news.web', 'Open-source GPU compiler supports Vulkan raytracing',
                text='Independent compiler release notes and test suite.',
                url='https://gpu.example.org/vulkan', relevance=0.85, evidence=2.0, published_ago=2),
            rec('p_rescue_upd', 'c.blogs.posts', 'Independent test disputes Acme 10x faster database engine claims',
                text='Independent reproduction fails to reproduce the 10x claim on real workloads.',
                url='https://lab.example.org/repro', relevance=0.8, evidence=1.5, published_ago=1,
                kept=False, held='Below the cut of its list'),
        ], contract=legacy_contract)
        states = history.run_states('morning')
        snap = benchmark.snapshot(states, VIEW, candidate='cross_source')
        self.assertEqual(benchmark.replay(snap), snap['orders']['ranked'])
        self.assertEqual(benchmark.replay(snap, mode='cross_source'), snap['orders']['cross_source'])
        # Rescued item collapsed into p_old and refreshed it above p_other
        self.assertEqual(snap['orders']['cross_source'][0], benchmark.digest('p_old'))

        # Case B: contract ALREADY using feed.mode='cross_source' with an unscored every_post item
        cs_states = copy.deepcopy(states)
        cs_states[-1]['contracts']['c'] = copy.deepcopy(CS_CONTRACT)
        cs_states[-1]['lists']['c.social.feed'] = {
            'records': [
                rec('unscored_ep', 'c.social.feed', 'Brief release note without classifier score',
                    text='Short announcement.', url='https://example.org/note',
                    relevance=None, evidence=None, published_ago=1, kept=True),
            ]
        }
        snap_native = benchmark.snapshot(cs_states, VIEW, candidate=None)
        self.assertEqual(benchmark.replay(snap_native), snap_native['orders']['ranked'])

        # Case C: title-less updates (e.g. X posts) never leak raw keys or crash replay, and
        # undated item rescued in Run 1 then kept in Run 2 replays identically across both arms.
        self.add_run(60, [
            rec('undated_rescued', 'c.blogs.posts', 'Undated benchmark of WASM compiler memory safety',
                text='Full measurements for WASM compiler memory safety.',
                url='https://wasm.example.org/safety', relevance=0.88, evidence=2.0, published_ago=None,
                kept=False, held='Below the cut of its list'),
        ], run='multi', contract=legacy_contract)
        self.add_run(1, [
            rec('undated_rescued', 'c.blogs.posts', 'Undated benchmark of WASM compiler memory safety',
                text='Full measurements for WASM compiler memory safety.',
                url='https://wasm.example.org/safety', relevance=0.88, evidence=2.0, published_ago=None, kept=True),
            rec('fresh_rival', 'c.news.web', 'Fresh release of distributed SQLite router',
                text='Production notes for distributed SQLite routing.',
                url='https://router.example.org/release', relevance=0.86, evidence=2.0, published_ago=None, kept=True),
            rec('secret_primary_id', 'c.blogs.posts', 'Acme 10x faster database engine claims',
                text='Acme claims 10x faster database engine queries in synthetic benchmark.',
                url='https://acme.example.org/claims', relevance=0.9, evidence=2.0, published_ago=40, kept=True),
            rec('secret_tweet_id_1', 'c.social.feed', '',
                text='Correction: independent test disputes Acme 10x faster database engine claims on real queries.',
                url='https://social.example.org/status/1', relevance=0.8, evidence=1.2, published_ago=None, kept=True),
            rec('secret_tweet_id_2', 'c.news.web', 'Follow-up disputes Acme 10x faster database engine claims',
                text='Second lab fails to reproduce Acme 10x faster database engine claims.',
                url='https://lab2.example.org/repro', relevance=0.8, evidence=1.2, published_ago=None, kept=True),
        ], run='multi', contract=legacy_contract)
        m_states = history.run_states('multi')
        m_snap = benchmark.snapshot(m_states, VIEW, candidate='cross_source')
        self.assertEqual(benchmark.replay(m_snap), m_snap['orders']['ranked'])
        self.assertEqual(benchmark.replay(m_snap, mode='cross_source'), m_snap['orders']['cross_source'])
        # Ensure raw keys never leak into benchmark cards or live cluster updates
        for c in m_snap['cards'].values():
            self.assertNotIn('secret_tweet_id_1', c['text'])
            self.assertNotIn('secret_tweet_id_1', c['title'])
        # Distinct 4-digit years do not collapse
        y25 = rec('y25', 'c.blogs.posts', 'Annual SQLite conference 2025 engineering notes', published_ago=10)
        y26 = rec('y26', 'c.blogs.posts', 'Annual SQLite conference 2026 engineering notes', published_ago=1)
        self.assertFalse(cross_source.same_story(y25, y26, 0.55))

    def test_similar_headlines_about_different_things_stay_separate(self):
        def same(a, b, url_a='https://one.example.org/a', url_b='https://two.example.net/b', **kw):
            return cross_source.same_story(rec('a', 'c.blogs.posts', a, url=url_a), rec('b', 'c.news.web', b, url=url_b, **kw), 0.55)

        for a, b in (
            ('Senate passes the AI safety bill', 'Senate rejects the AI safety bill'),
            ('Anthropic raises funding round led by Google', 'Mistral raises funding round led by Google'),
            ('Anthropic raises funding round led by Google', 'Correction: Mistral raises funding round led by Google'),
            ('Acme will acquire the Globex storage business', 'Acme will not acquire the Globex storage business'),
            ("Acme does acquire the Globex storage business", "Acme doesn't acquire the Globex storage business"),
            ('EU bans facial recognition systems', 'US bans facial recognition systems'),
            ('Acme login service outage fixed', 'Acme billing service outage fixed'),
        ):
            self.assertFalse(same(a, b), (a, b))
        # The same headline elsewhere, or one that only adds to it, is still one story
        self.assertTrue(same('Senate passes the AI safety bill', 'Senate passes the AI safety bill'))
        self.assertTrue(same('Senate passes the AI safety bill', 'Senate passes the AI safety bill after long debate'))
        # One amount written two ways, and one page over http and https
        self.assertTrue(same('Sharon AI secures up to $400M in GPU-backed debt from Brookfield',
                             'Sharon AI secures up to US$400 million in GPU-backed debt from Brookfield and says it has '
                             'deployed its 8,000-GPU Nvidia B300 cluster'))
        self.assertFalse(same('Acme raises $400M from Globex investors', 'Acme raises $40M from Globex investors'))
        self.assertTrue(same('Acme notes', 'Other words', 'http://www.one.example.org/a', 'https://one.example.org/a'))
        # Two links of one publisher are two items, even with one title; a shared link is one
        title = 'New comment on your pull request'
        self.assertFalse(same(title, title, 'https://git.example.org/1', 'https://git.example.org/2'))
        self.assertTrue(same(title, title, 'https://git.example.org/1', 'https://git.example.org/1?utm_source=x'))

    def test_event_pairs_match_in_both_source_orders(self):
        for case, expected, left, right in common.read_json(ROOT / 'evals/feed/events.json'):
            a = rec('a', 'c.blogs.posts', left)
            b = rec('b', 'c.news.web', right)
            with self.subTest(case=case):
                self.assertEqual(cross_source.same_story(a, b, 0.55), expected)
                self.assertEqual(cross_source.same_story(b, a, 0.55), expected)

    def test_direction_and_number_matter_even_with_identical_context(self):
        for left, right in (
            ('north sues south over trademark rights', 'south sues north over trademark rights'),
            ('Flights from Dublin to Oslo resume', 'Flights from Oslo to Dublin resume'),
            ('Rome starts direct trains to Paris', 'Paris starts direct trains to Rome'),
            ('Aster buys Birch for cash', 'Aster acquired by Birch in cash deal'),
            ('Aster buys Birch for cash', 'Birch acquired by Aster in stock deal'),
            ('York opens a riverside hotel', 'York opens a third riverside hotel'),
            ('York opens a riverside hotel', 'York opens a 2nd riverside hotel'),
            ('York council approves rail extension', 'York council opposes rail extension'),
            ('York council approves rail extension', 'York council does not back rail extension'),
        ):
            with self.subTest(left=left, right=right):
                a = rec('a', 'c.blogs.posts', left, text='Local news from the regional desk')
                b = rec('b', 'c.news.web', right, text=a['text'])
                self.assertFalse(cross_source.same_story(a, b, 0.35))

    def test_matching_paraphrases_keep_primary_and_alternative(self):
        for left, right in (
            ('The town sues the county over taxes', 'The town sues the county over taxes'),
            ('North Star acquires Blue River for cash', 'Blue River was bought by North Star in cash deal'),
            ('Leeds council backs rail extension', 'Leeds council approves rail extension'),
            ('Bath opens museum', 'Bath opens museum near the central station'),
            ('Sheffield votes', 'Sheffield votes!'),
        ):
            with self.subTest(left=left, right=right):
                rows = [dict(rec(str(i), 'c.news.web', title, url=f'https://s{i}.example.org/news', evidence=2-i),
                             section='Web', needs_you=False, first_found=NOW - HOUR)
                        for i, title in enumerate((left, right))]
                result = ranking.rank(VIEW, rows[::-1], NOW, {'c': CS_CONTRACT})['ranked']
                self.assertEqual([r['key'] for r in result], ['0'])
                self.assertEqual(result[0]['title'], left)
                self.assertEqual([r['title'] for r in result[0]['alternatives']], [right])

    def test_later_paraphrase_does_not_refresh_the_story(self):
        primary = rec('p', 'c.blogs.posts', 'Aspen buys Elm for cash', evidence=2, published_ago=20)
        echo = rec('e', 'c.news.web', 'Elm acquired by Aspen in cash deal', evidence=1, published_ago=2)
        rows = [dict(r, section='Web', needs_you=False, first_found=NOW - HOUR) for r in (primary, echo)]
        story, = ranking.rank(VIEW, rows, NOW, {'c': CS_CONTRACT})['ranked']
        self.assertEqual(story['age']['effective_hours'], 20)
        self.assertFalse(story['alternatives'][0]['update'])
        self.assertTrue(cross_source.is_update_signal(dict(echo, text='Correction: the price was misstated.'), primary))

    def test_short_titles_require_specific_matching_evidence(self):
        for left, right in (
            ('Weekly roundup', 'Weekly roundup'),
            ('Breaking news', 'Breaking news'),
            ('Durham votes', 'Durham votes again'),
            ('Bath opens museum', 'Bath opens museum and closes library'),
            ('Bath opens museum', 'Bath opens museum next year'),
            ('Bath opens museum', 'Bath opens second museum near central station'),
        ):
            with self.subTest(left=left, right=right):
                a = rec('a', 'c.blogs.posts', left)
                b = rec('b', 'c.news.web', right)
                self.assertFalse(cross_source.same_story(a, b, 0.55))
        a = rec('a', 'c.blogs.posts', 'Durham votes')
        b = rec('b', 'c.news.web', 'Durham votes')
        for other in (dict(b, published=iso_ago(50)), dict(b, must_show=True), dict(b, list=a['list'])):
            self.assertFalse(cross_source.same_story(a, other, 0.55))
        short = dict(a, title='Bath opens museum')
        detailed = dict(b, title='Bath opens museum near the central station')
        self.assertFalse(cross_source.same_story(short, detailed, 1.0))

    def test_items_that_must_show_each_keep_their_place(self):
        rows = [dict(rec(f'm{i}', 'c.news.web', 'Production deploy failed again tonight', url=f'https://s{i}.example.org/x'),
                     section='Web', needs_you=False, first_found=NOW - HOUR, must_show=True) for i in range(8)]
        out = ranking.rank(VIEW, rows, NOW, {'c': CS_CONTRACT})['ranked']
        self.assertEqual({r['key'] for r in out}, {r['key'] for r in rows})

    def test_contract_validation_and_views_url_sanitization(self):
        bad_legacy = common.read_json(ROOT / 'examples/contracts/github_releases.json')
        bad_legacy['feed'] = {'author_decay': 0.8}
        with self.assertRaises(ValueError):
            contract_api.check('contract', bad_legacy)

        # views.feed_block strips non-https URLs from alternatives and updates
        rec_with_bad_urls = dict(
            rec('x1', 'c.blogs.posts', 'Safe item', published_ago=1),
            run='r1', section='Blogs', needs_you=False, first_found=NOW,
            alternatives=[{'title': 'Bad', 'url': 'javascript:alert(1)', 'section': 'Web', 'author': None, 'published': None, 'update': False}],
            updates=[{'title': 'Bad upd', 'url': 'http://insecure.example.org', 'published': None, 'section': 'Web'}],
        )
        block = views.feed_block(VIEW, {'pinned': [], 'ranked': [rec_with_bad_urls]}, {}, {'labels': 'server'}, datetime.fromtimestamp(NOW, timezone.utc))
        self.assertIsNone(block['feed'][0]['alternatives'][0]['url'])
        self.assertIsNone(block['feed'][0]['updates'][0]['url'])

    def test_contract_view_describes_cross_source_weights_and_rubric(self):
        doc = common.read_json(ROOT / 'examples/contracts/github_releases.json')
        contract_api.check('contract', doc)
        text = contract_view.describe(doc)
        self.assertIn('Cross-source mode', text)
        self.assertIn('originality', text)
        self.assertIn('information_gain', text)
        self.assertIn('Breaking or security', text)


if __name__ == '__main__':
    unittest.main()
