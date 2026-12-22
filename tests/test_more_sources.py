"""YouTube channels, arXiv, Hugging Face daily papers and Reddit through treg. No network."""
import io
import json
import unittest.mock
import urllib.error

from helpers import NOW, Homes, decider, example, pipeline
import adapters
import common
import hf_papers
import youtube_channels

ATOM = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>{title}</title>
<entry><id>{prefix}1</id><title>{title} one</title><link href="https://example.com/{prefix}1"/>
<published>2027-01-14T10:00:00Z</published><author><name>Ada</name></author><summary>About agents and tools.</summary></entry>
<entry><id>{prefix}old</id><title>{title} old</title><link href="https://example.com/{prefix}old"/>
<published>2026-12-01T10:00:00Z</published><author><name>Ada</name></author><summary>Old.</summary></entry>
</feed>"""
CHANNEL_PAGE = '<html><script>var x = {"externalId":"UCabcdefghijklmnopqrstuv"};</script></html>'


class Opener:
    """Answers by the first route whose key is in the URL; an Exception is raised instead."""

    def __init__(self, routes):
        self.routes, self.urls = routes, []

    def open(self, request, timeout):
        self.urls.append(request.full_url)
        for key, answer in self.routes.items():
            if key in request.full_url:
                if isinstance(answer, Exception):
                    raise answer
                return io.BytesIO(answer.encode() if isinstance(answer, str) else answer)
        raise urllib.error.HTTPError(request.full_url, 404, 'Not Found', {}, None)


class YoutubeTests(Homes):
    def test_handles_urls_and_ids_are_understood(self):
        self.assertEqual(youtube_channels.handle_of('@AI_Explained'), ('handle', 'ai_explained'))
        self.assertEqual(youtube_channels.handle_of('https://www.youtube.com/@TwoMinutePapers/videos'), ('handle', 'twominutepapers'))
        self.assertEqual(youtube_channels.handle_of('UCabcdefghijklmnopqrstuv'), ('id', 'UCabcdefghijklmnopqrstuv'))
        self.assertEqual(youtube_channels.handle_of('https://www.youtube.com/channel/UCabcdefghijklmnopqrstuv'),
                         ('id', 'UCabcdefghijklmnopqrstuv'))

    def test_a_handle_is_looked_up_once_and_a_bad_one_is_reported_while_the_others_count(self):
        opener = Opener({'/@good': CHANNEL_PAGE,
                         'channel_id=UCabcdefghijklmnopqrstuv': ATOM.format(title='Good channel', prefix='yt:video:')})
        spec = {'fetch': {'channels': ['@good', '@missing'], 'max': 10}}
        got = adapters.fetch(adapters.load('youtube'), spec, opener=opener, now=NOW)
        self.assertEqual([e['title'] for e in got['entries']], ['Good channel one'])  # the old video is outside 2 days
        self.assertEqual(got['entries'][0]['image'], 'https://i.ytimg.com/vi/1/hqdefault.jpg')
        self.assertEqual(len(got['coverage']['failed']), 1)
        self.assertIn('@missing: YouTube channel @missing not found (HTTP 404)', got['coverage']['failed'][0])
        adapters.fetch(adapters.load('youtube'), {'fetch': {'channels': ['@good'], 'max': 10}}, opener=opener, now=NOW)
        self.assertEqual(sum('/@good' in u for u in opener.urls), 1)  # remembered after the first lookup

    def test_a_list_whose_every_feed_fails_is_not_read(self):
        with self.assertRaisesRegex(ValueError, 'no feed of this stream could be read'):
            adapters.fetch(adapters.load('youtube'), {'fetch': {'channels': ['@missing']}}, opener=Opener({}), now=NOW)

    def test_failed_channels_become_notices_in_a_run(self):
        contract = example('contracts/morning_attention.json')
        contract['coverage_threads'] = {'video': {'source': 'youtube', 'lists': {'channels': {
            'fetch': {'channels': ['@good', '@missing']}, 'classify': 'agent-builders', 'keep': {'threshold': 0.5}}}}}
        self.install('contract', contract)
        opener = Opener({'/@good': CHANNEL_PAGE,
                         'channel_id=UCabcdefghijklmnopqrstuv': ATOM.format(title='Good channel', prefix='yt:video:')})
        state = pipeline.new_state(contract_ids=['morning_attention'], test=True, now=NOW)
        pipeline.collect(state, opener=opener, http=decider({'agents': 0.9}), now=NOW)
        self.assertEqual(sum(r['kept'] for r in state['lists']['morning_attention.video.channels']['records']), 1)
        self.assertTrue(any('@missing' in n for n in state['notices']))


class ArxivTests(Homes):
    def test_queries_fill_the_api_url_and_pause_between_calls(self):
        pauses = []
        adapters.sleep = pauses.append
        self.addCleanup(setattr, adapters, 'sleep', __import__('time').sleep)
        opener = Opener({'export.arxiv.org': ATOM.format(title='arXiv', prefix='http://arxiv.org/abs/2701.0000')})
        got = adapters.fetch(adapters.load('arxiv'), {'fetch': {'query': ['cat:cs.CL AND abs:agent', 'cat:cs.SE'], 'max': 7}},
                             opener=opener, now=NOW)
        self.assertIn('search_query=cat%3Acs.CL%20AND%20abs%3Aagent&sortBy=submittedDate&sortOrder=descending&max_results=7',
                      opener.urls[0])
        self.assertEqual(pauses, [3])
        self.assertEqual([e['title'] for e in got['entries']], ['arXiv one'])  # same paper twice counts once; old dropped
        self.assertEqual(got['entries'][0]['author'], 'Ada')


class HuggingFaceTests(Homes):
    @staticmethod
    def day(*papers):
        return json.dumps([{'title': t, 'publishedAt': '2027-01-14T00:00:00Z', 'numComments': 1,
                            'paper': {'id': pid, 'title': t, 'summary': f'Abstract of {t}.', 'upvotes': up,
                                      'authors': [{'name': 'Ada'}, {'name': 'Bo'}], 'submittedOnDailyAt': '2027-01-14T00:00:00Z'}}
                           for pid, t, up in papers])

    def test_each_day_is_read_papers_count_once_and_the_most_upvoted_come_first(self):
        opener = Opener({'date=2027-01-15': self.day(('2701.1', 'Agents', 40), ('2701.2', 'Vision', 5)),
                         'date=2027-01-14': self.day(('2701.1', 'Agents', 40), ('2701.3', 'Tools', 90), ('2701.4', 'Seen', 99)),
                         'date=2027-01-13': self.day()})  # 48 hours reach into a third day
        got = hf_papers.fetch(10, 48, 5, seen={'https://huggingface.co/papers/2701.4'}, opener=opener, now=NOW)
        self.assertEqual(len(opener.urls), 3)
        self.assertEqual([e['title'] for e in got['entries']], ['Tools', 'Agents'])  # Vision has too few upvotes
        tools = got['entries'][0]
        self.assertEqual((tools['url'], tools['author'], tools['text']),
                         ('https://huggingface.co/papers/2701.3', 'Ada et al.', 'Abstract of Tools.'))
        self.assertEqual(tools['engagement']['likes'], 90)
        self.assertIsNone(tools['image'])  # this fake answer has no thumbnail

    def test_a_paper_brings_its_preview_image(self):
        row = {'thumbnail': 'https://cdn-thumbnails.huggingface.co/social-thumbnails/papers/2701.3.png',
               'paper': {'id': '2701.3', 'title': 'Tools', 'summary': 'x', 'upvotes': 1}}
        self.assertEqual(hf_papers.entry(row)['image'], row['thumbnail'])
        self.assertIsNone(hf_papers.entry(dict(row, thumbnail='http://insecure.example/a.png'))['image'])

    def test_the_adapter_routes_huggingface_to_python(self):
        source = adapters.load('huggingface-papers')
        self.assertEqual(adapters.reads_by(source), 'python')
        got = adapters.fetch(source, {'fetch': {'daily': 0, 'max': 3}}, opener=Opener({'daily_papers': self.day(('1', 'A', 1))}),
                             now=NOW)
        self.assertEqual(got['entries'][0]['via'], 'huggingface')


class RedditTests(Homes):
    def test_subreddits_read_top_of_day_with_title_and_post_text(self):
        post = {'id': 'abc', 'subreddit': 'LocalLLaMA', 'title': 'New open model', 'selftext': 'Weights are out.',
                'author': 'seraschka', 'permalink': '/r/LocalLLaMA/comments/abc/new_open_model/', 'ups': 900,
                'num_comments': 70, 'created_utc': NOW - 3600, 'url': 'https://i.redd.it/x.jpeg'}
        calls = []

        def run(argv):
            calls.append(argv)
            return {'result': {'success': True, 'posts': [post]}, '_treg': {'charged_micro': 1880}}

        got = adapters.fetch(adapters.load('reddit-treg'), {'fetch': {'subreddits': ['r/LocalLLaMA'], 'max': 5}}, runner=run, now=NOW)
        argv = calls[0]
        self.assertIn('subreddit=LocalLLaMA', argv)
        self.assertIn('timeframe=day', argv)
        self.assertIn('sort=top', argv)
        one = got['entries'][0]
        self.assertEqual(one['url'], 'https://www.reddit.com/r/LocalLLaMA/comments/abc/new_open_model')
        self.assertEqual((one['title'], one['text']), ('New open model', 'New open model — Weights are out.'))
        self.assertEqual(one['engagement']['likes'], 900)
        self.assertEqual(one['image'], 'https://i.redd.it/x.jpeg')  # an image post brings its picture
        self.assertEqual(got['charged_micro'], 1880)

    def test_a_week_long_window_asks_for_top_of_week(self):
        calls = []

        def run(argv):
            calls.append(argv)
            return {'result': {'posts': []}, '_treg': {'charged_micro': 0}}

        adapters.fetch(adapters.load('reddit-treg'), {'fetch': {'subreddits': 'ClaudeAI', 'window_days': 7}}, runner=run, now=NOW)
        self.assertIn('timeframe=week', calls[0])

    def test_contract_view_describes_a_numeric_fetch_value(self):
        import contract_view
        contract = example('contracts/morning_attention.json')
        contract['coverage_threads'] = {'papers': {'source': 'huggingface-papers', 'lists': {'daily': {
            'fetch': {'daily': 20, 'max': 5}, 'classify': 'agent-builders', 'keep': {'top': 3}}}}}
        self.assertIn('daily: 20 (up to 5)', contract_view.describe(pipeline.contract_api.check('contract', contract)))


class Flaky(Opener):
    """Fails each route's first calls with the errors given, then answers."""

    def __init__(self, routes, errors):
        super().__init__(routes)
        self.errors = list(errors)

    def open(self, request, timeout):
        if self.errors:
            self.urls.append(request.full_url)
            raise self.errors.pop(0)
        return super().open(request, timeout)


class RetryTests(Homes):
    def setUp(self):
        super().setUp()
        self.pauses = []
        common.sleep = self.pauses.append
        self.addCleanup(setattr, common, 'sleep', __import__('time').sleep)

    @staticmethod
    def busy(code=503):
        return urllib.error.HTTPError('https://example.com/', code, 'Busy', {}, io.BytesIO(b''))

    def test_a_feed_that_is_busy_once_is_read_on_the_second_try(self):
        opener = Flaky({'example.com/feed': ATOM.format(title='Blog', prefix='https://example.com/p/')}, [self.busy()])
        got = adapters.fetch(adapters.load('feed'), {'fetch': {'url': 'https://example.com/feed', 'max': 5}}, opener=opener, now=NOW)
        self.assertTrue(got['entries'])
        self.assertEqual((len(opener.urls), self.pauses), (2, [3]))

    def test_a_missing_feed_is_not_asked_twice_and_a_busy_one_only_once_more(self):
        for errors, calls in (([self.busy(404)], 1), ([self.busy(), self.busy()], 2), ([TimeoutError('timed out')] * 2, 2)):
            opener = Flaky({}, errors)
            with self.assertRaises((ValueError, OSError)):
                adapters.fetch(adapters.load('feed'), {'fetch': {'url': 'https://example.com/feed'}}, opener=opener, now=NOW)
            self.assertEqual(len(opener.urls), calls)

    def test_a_paid_search_is_asked_again_when_refused_but_not_after_a_timeout(self):
        import exa_source
        with unittest.mock.patch.dict('os.environ', {'EXA_API_KEY': 'k'}):
            refused = Flaky({'exa.ai': json.dumps({'results': []})}, [self.busy(429)])
            exa_source.post({'query': 'q'}, refused)
            self.assertEqual(len(refused.urls), 2)
            silent = Flaky({'exa.ai': json.dumps({'results': []})}, [TimeoutError('timed out')])
            with self.assertRaises(TimeoutError):
                exa_source.post({'query': 'q'}, silent)
            self.assertEqual(len(silent.urls), 1)
            cut = Flaky({'exa.ai': json.dumps({'results': []})}, [ConnectionResetError('reset while reading')])
            with self.assertRaises(ConnectionResetError):
                exa_source.post({'query': 'q'}, cut)  # it may have run
            self.assertEqual(len(cut.urls), 1)
